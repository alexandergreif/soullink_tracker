"""Lokale Browserprüfung der Live-Zentrale mit drei isolierten Chrome-Kontexten.

Ab lua-restart mit Python 3.12 und installiertem Chrome ausführen:
    python -m pip install playwright
    python app/tests/browser_check.py

Das Testprogramm erzeugt seine eigene kurzlebige SQLite-Datei und bindet nur
127.0.0.1. Die heruntergeladenen Spielerpakete liefern die Einmalkopplungen.
Ab /api/events stammen die Spieldaten aus der Simulation, nicht aus DeSmuME.
Es werden weder Browserverläufe noch Cookies, Zugangsdaten oder ROMs kopiert.
"""

from contextlib import contextmanager
import json
from pathlib import Path
import secrets
import socket
import sys
import tempfile
import threading
import time
from zipfile import ZipFile

import httpx
from playwright.sync_api import Page, expect, sync_playwright
import uvicorn

PROJECT = Path(__file__).resolve().parents[2]
REPORT = PROJECT / "nachweise"
sys.path.insert(0, str(PROJECT))
TRAINERS = ("Glutpfote", "Mooslicht", "Wellenflug")
RUN_NAME = "Johto · Abendrunde"
PASSWORDS = {name: secrets.token_urlsafe(24) for name in TRAINERS}


@contextmanager
def local_server(tmp: Path):
    from app.src.main import create_app

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
        base = f"http://127.0.0.1:{port}"
        app = create_app(tmp / "browser.sqlite3", base_url=base)
        setup = app.state.auth.bootstrap()
        assert setup, "Die Testdatenbank muss leer sein."
        server = uvicorn.Server(uvicorn.Config(
            app, host="127.0.0.1", port=port, log_level="warning", access_log=False,
        ))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 15
            while not server.started:
                if not thread.is_alive() or time.monotonic() >= deadline:
                    raise RuntimeError("Lokaler Testserver konnte nicht starten.")
                time.sleep(0.03)
            yield base, setup
        finally:
            server.should_exit = True
            thread.join(timeout=10)
            assert not thread.is_alive(), "Testserver läuft noch."


def action(page: Page, name: str):
    return page.locator(f'[data-action="{name}"]')


def wait_idle(page: Page):
    expect(page.locator("#app")).not_to_have_attribute("aria-busy", "true")


def capture(page: Page, name: str, width: int, height: int = 900):
    wait_idle(page)
    page.set_viewport_size({"width": width, "height": height})
    page.mouse.move(width-2, 1)
    expect(page.locator("[data-invite], input[type=password], [name=code]")).to_have_count(0)
    assert "#" not in page.url, "Kein Einmalcode in der Adresszeile erlaubt."
    layout = page.evaluate("""() => {
        window.scrollTo(0,0);
        const body = document.documentElement;
        return [body.clientWidth, body.scrollWidth, body.scrollHeight];
    }""")
    assert layout[1] <= layout[0] + 1, f"{name}: horizontaler Überlauf {layout}"
    full = not page.locator("dialog[open]").count()
    page.screenshot(path=REPORT / f"{name}.png", full_page=full, animations="disabled")
    print(f"OK {name}.png | {layout[0]} x {layout[2] if full else height} | kein horizontaler Überlauf",
          flush=True)


def used_link(page: Page, url: str):
    """Ein verwendeter Link muss zur normalen Anmeldung führen."""
    page.goto(url)
    form = page.locator('[data-form="join"]')
    password = secrets.token_urlsafe(24)
    form.locator("[name=password]").fill(password)
    form.locator("[name=repeat]").fill(password)
    with page.expect_response(lambda r: r.url.endswith("/api/join")) as retry:
        form.locator("button[type=submit]").click()
    assert retry.value.status == 403
    expect(page.locator('[data-form="login"]')).to_be_visible()
    expect(page.locator('[data-feedback]')).to_contain_text("bereits verwendet")
    expect(page.locator('[name=password]')).to_have_value("")
    assert "#" not in page.url


def activate(page: Page, url: str, username: str, onboard: bool, login_url: str = ""):
    password = PASSWORDS[username]
    page.goto(url)
    operation = "setup" if onboard else "join"
    form = page.locator(f'[data-form="{operation}"]')
    if onboard:
        form.locator("[name=username]").fill(username)
    form.locator("[name=password]").fill(password)
    form.locator("[name=repeat]").fill(password)
    form.locator("button[type=submit]").click()
    expect(page.locator(".host-label")).to_contain_text(username)
    assert "#" not in page.url
    # Explicitly exercise account login too, independently of activation.
    action(page, "logout").click()
    expect(page.locator('[data-form="login"]')).to_be_visible()
    wait_idle(page)
    if login_url:
        used_link(page, url)
        page.goto(login_url)
        expect(page.locator('[data-form="login"]')).to_be_visible()
        assert "#" not in page.url
    sign_in(page, username)


def sign_in(page, username):
    login = page.locator('[data-form="login"]')
    login.locator("[name=username]").fill(username)
    login.locator("[name=password]").fill(PASSWORDS[username])
    login.locator("button[type=submit]").click()
    expect(page.locator(".host-label")).to_contain_text(username)
    wait_idle(page)


def lobby(pages: list[Page], base: str, setup: str):
    host = pages[0]
    activate(host, f"{base}/#setup={setup}", TRAINERS[0], True)
    action(host, "accounts").click()
    # Verify both copy targets without writing into the desktop's clipboard.
    host.evaluate("""() => {
        Object.defineProperty(navigator, 'clipboard', {value: {
            writeText: async value => {
                window.copyResult = value === location.origin ? 'login' :
                    value === document.querySelector('[data-invite]')?.value ? 'private' : 'unexpected';
            }
        }});
    }""")
    for guest, username in zip(pages[1:], TRAINERS[1:]):
        form = host.locator('[data-form="account"]')
        form.locator("[name=username]").fill(username)
        form.locator("button[type=submit]").click()
        expect(host.locator(".invite strong")).to_contain_text(username)
        expect(host.locator(".invite strong")).to_contain_text("Konto aktivieren")
        wait_idle(host)
        url = host.locator("[data-invite]").input_value()
        assert url.startswith(f"{base}/#join=")
        login_url = host.locator("[data-login-url]").input_value()
        assert login_url == base
        action(host, "copy").click()
        assert host.evaluate("window.copyResult") == "private"
        action(host, "copy-login").click()
        assert host.evaluate("window.copyResult") == "login"
        if username == TRAINERS[2]:
            action(host, "hide-invite").click()
        activate(guest, url, username, False, login_url)
        expect(guest.locator("h1")).to_have_text("Noch kein Run")
        expect(host.locator(".account").filter(has_text=username).locator(".tag")).to_have_text("Aktiv")
        expect(host.locator("[data-invite]")).to_have_count(0)
    print("OK Einrichtung, zwei Konten per Einmallink und drei getrennte Anmeldungen", flush=True)
    print("OK getrennte Kopierziele, abgewiesene Zweitverwendung, Anmeldung ohne Link und automatisches Ausblenden", flush=True)

    host.locator("[data-new-run]").click()
    form = host.locator('[data-form="create"]')
    form.locator("[name=name]").fill(RUN_NAME)
    form.locator("[name=slots]").select_option("3")
    form.locator("[name=game]").select_option("SoulSilver")
    form.locator("button[type=submit]").click()
    expect(action(host, "start")).to_be_disabled()
    for n, (guest, username) in enumerate(zip(pages[1:], TRAINERS[1:]), 2):
        form = host.locator('[data-form="player"]')
        form.locator("[name=account_id]").select_option(label=username)
        expect(form.locator("[name=name]")).to_have_value(username)
        form.locator("button[type=submit]").click()
        expect(host.locator(".roster li")).to_have_count(n)
        expect(guest.locator("h1")).to_have_text(RUN_NAME)
        expect(action(guest, "start")).to_have_count(0)
        expect(guest.locator('[data-control="ready"]:enabled')).to_have_count(1)
        expect(action(host, "start")).to_be_disabled()
        guest.locator('[data-control="ready"]:enabled').check()
        wait_idle(guest)
        expect(host.locator(".roster li").filter(has_text=username).locator("input")).to_be_checked()
    expect(action(host, "start")).to_be_enabled()
    capture(host, "lobby-1366", 1366, 768)
    capture(pages[1], "lobby-390", 390, 844)
    action(host, "start").click()
    for page in pages:
        expect(page.locator(".player")).to_have_count(3)
    print("OK Lobby, Rollentrennung, Bereitschaft und gemeinsamer Start", flush=True)


def pair_devices(pages: list[Page], client: httpx.Client, tmp: Path):
    devices = []
    for i, page in enumerate(pages):
        page.locator('.nav [data-action="lobby"]').click()
        expect(action(page, "package")).to_have_count(1)
        with page.expect_download() as downloading:
            action(page, "package").click()
        archive = tmp / f"player-{i}.zip"
        downloading.value.save_as(archive)
        with ZipFile(archive) as package:
            contents = {Path(p).name: p for p in package.namelist()}
            assert {"profile.json", "START.txt", "hgss_encounter_tracker.lua"} <= contents.keys()
            native = client.get("/api/meta").json()["native_client"]
            if native:
                assert "SoulLink.exe" in contents and "tracker.py" not in contents
                assert package.read(contents["SoulLink.exe"])[:2] == b"MZ"
            else:
                assert {"start_spieler.bat", "tracker.py"} <= contents.keys()
            profile = json.loads(package.read(contents["profile.json"]))
        assert profile["base_url"].rstrip("/") == str(client.base_url).rstrip("/")
        response = client.post("/api/pair", json={"name": f"Test-PC {i+1}", "code": profile["code"]})
        response.raise_for_status()
        device = response.json()
        assert device["run_id"] == profile["run_id"] and device["player_id"] == profile["player_id"]
        devices.append(device)
        wait_idle(page)
        page.locator('.nav [data-action="dashboard"]').click()
        expect(page.locator(".player")).to_have_count(3)
    assert len({d["run_id"] for d in devices}) == 1
    assert len({d["player_id"] for d in devices}) == 3
    assert len({d["account_id"] for d in devices}) == 3
    print("OK drei echte ZIP-Downloads und getrennte Gerätekopplungen", flush=True)
    return devices


class Simulation:
    """Send in-game observations via the actual paired HTTP endpoint."""

    def __init__(self, client, devices):
        self.client = client
        self.devices = devices
        self.clock = time.time_ns() // 1_000_000 - 8_000
        self.sequence = 0

    def send(self, index, kind, **fields):
        device = self.devices[index]
        self.sequence += 1
        self.clock += 100
        event = {
            "run_id": device["run_id"], "player_id": device["player_id"],
            "kind": kind, "at_ms": self.clock, "event_id": f"browser-{self.sequence:04}",
            **fields,
        }
        if kind == "heartbeat":
            del event["event_id"]
            event["at_ms"] = time.time_ns() // 1_000_000
        headers = {"Authorization": "Bearer " + device["token"], "X-Clock-Offset-Ms": "0"}
        reply = self.client.post("/api/events", headers=headers, json=event)
        assert reply.status_code == 200 and reply.json()["ok"], f"{kind} lieferte HTTP {reply.status_code}"

    def heartbeat(self, place="r31"):
        for i in range(3):
            self.send(i, "heartbeat", state="battle" if i == 0 else "ready",
                      place_id=place, message="DeSmuME-Simulation")

    def start(self, index, battle, species, *, starter=False, place="r31"):
        self.send(index, "starter" if starter else "start", species_id=species,
                  level=5 if starter else 12, method="starter" if starter else "land",
                  place_id="newbark" if starter else place, battle_id=f"test-{battle}",
                  pokemon_id=f"{battle:08X}")

    def result(self, index, battle, status):
        self.send(index, "result", status=status, battle_id=f"test-{battle}", pokemon_id=f"{battle:08X}")


def preview(form):
    form.locator("button[type=submit]").click()
    expect(form.locator("[data-review]")).to_be_visible()
    expect(form.locator("[data-review]")).to_contain_text("Folgen der Änderung")
    expect(form.locator("button[type=submit]")).to_have_text("Änderung speichern")


def exercise_live(pages: list[Page], sim: Simulation):
    host, moss, wave = pages
    for i, species in enumerate((155, 158, 152)):
        sim.start(i, 100+i, species, starter=True)
    expect(moss.locator(".player.good")).to_have_count(3)

    sim.start(0, 200, 25)   # Pikachu claims the family.
    sim.start(1, 201, 172)  # Pichu is a duplicate.
    sim.start(2, 202, 134)
    sim.result(2, 202, "caught")
    sim.heartbeat()
    for page in pages:
        expect(page.locator(".directive")).to_have_text([
            "Jetzt fangen", "Duplikat · Weitersuchen", "Gefangen · Auf das Team warten",
        ])
        expect(page.locator(".player.warn .attempts")).to_contain_text("2 übrig")
        expect(page.locator(".player.good .attempts")).to_contain_text("Versuch 1 · verbindlich")
        expect(page.locator(".player.neutral .reason")).to_contain_text("Glutpfote und Mooslicht")
        expect(page.locator(".players")).not_to_contain_text("0 übrig")
        expect(page.locator('[data-control="place"]')).to_have_value("r31")
    for page, width in [(host, 1440), (host, 1024), (moss, 390), (wave, 360)]:
        sim.heartbeat()
        capture(page, f"live-{width}", width, 900 if width > 500 else 844)
    host.set_viewport_size({"width": 1440, "height": 900})

    # Hit test the SVG path and verify fishing and surfing are separate categories.
    svg = host.locator(".map-panel svg.region-map")
    svg.scroll_into_view_if_needed()
    point = svg.evaluate("""svg => {
        const p = new DOMPoint(128, 100).matrixTransform(svg.getScreenCTM());
        return {x:p.x, y:p.y};
    }""")
    host.mouse.click(point["x"], point["y"])
    expect(host.locator('[data-control="place"]')).to_have_value("r29")
    for method in ["fish", "surf", "land"]:
        control = host.locator(f'[data-action="method"][data-method="{method}"]')
        control.click()
        expect(control).to_have_attribute("aria-pressed", "true")
    host.locator('[data-control="follow"]').check()
    expect(host.locator('[data-control="place"]')).to_have_value("r31")

    sim.result(1, 201, "run")
    sim.start(1, 203, 54)
    sim.result(1, 203, "caught")
    sim.result(0, 200, "caught")
    for page in pages:
        expect(page.locator(".directive")).to_have_text(["Link aktiv · Einsetzbar"] * 3)
    action(host, "links").click()
    expect(host.locator(".link-item .tag.good")).to_have_count(2)
    capture(host, "links-1440", 1440)
    host.locator("[data-search=lockSearch]").fill("Pichu")
    expect(host.locator(".family")).to_have_count(1)
    expect(host.locator(".family")).to_contain_text("Pikachu")
    print("OK Starter, Duplikat, Restversuche, SVG-Karte, Folgefunktion und zwei vollständige Links", flush=True)

    # Live updates must not discard a partially completed form.
    action(host, "admin").click()
    name = host.locator("[data-form=settings] [name=name]")
    name.fill("Ungespeicherte Eingabe")
    sim.send(2, "faint", pokemon_id=f"{202:08X}", species_id=134, level=12)
    expect(moss.locator(".directive")).to_have_text(["Link tot · Nicht einsetzen"] * 3)
    expect(host.locator(".ops-stats")).to_contain_text("1 / 2 Links nutzbar")
    expect(name).to_have_value("Ungespeicherte Eingabe")
    name.fill(RUN_NAME)
    sim.heartbeat()
    expect(host.locator(".trainer-row")).to_have_count(3)
    expect(host.locator(".ops-stats")).to_contain_text("3 / 3 verbunden")
    expect(host.locator(".trainer-row").first).to_contain_text("Test-PC 1")
    capture(host, "administration-1366", 1366)
    capture(host, "administration-390", 390, 844)
    host.set_viewport_size({"width": 1366, "height": 900})
    action(host, "history").first.click()
    host.locator("[data-search=recordSearch]").fill("Aquana")
    record = host.locator(".record")
    expect(record).to_have_count(1)
    expect(record).to_contain_text("0 KP")
    record.locator('[data-action="edit-encounter"]').click()
    form = host.locator("dialog[open] [data-form=encounter]")
    expect(form.locator("[name=fainted]")).to_be_checked()
    form.locator("[name=fainted]").uncheck()
    form.locator("[name=reason]").fill("Testkorrektur der KP-Meldung")
    capture(host, "korrektur-1366", 1366, 980)
    url = str(sim.client.base_url.join(f"/api/runs/{sim.devices[0]['run_id']}"))
    original = host.request.get(url).json()
    preview(form)
    capture(host, "vorschau-1366", 1366, 900)
    capture(host, "vorschau-390", 390, 844)
    assert host.request.get(url).json()["revision"] == original["revision"]
    expect(moss.locator(".directive")).to_have_text(["Link tot · Nicht einsetzen"] * 3)
    # A concurrent change invalidates this exact preview. Form values must survive.
    assert host.request.patch(url, data={"name": "Parallele Änderung"}).ok
    form.locator("button[type=submit]").click()
    expect(form.locator(".dialog-error")).not_to_be_empty()
    expect(form.locator("[name=reason]")).to_have_value("Testkorrektur der KP-Meldung")
    assert host.request.get(url).json()["links"][1]["state"] == "dead"
    assert host.request.patch(url, data={"name": RUN_NAME}).ok
    preview(form)
    form.locator("button[type=submit]").click()
    expect(form).not_to_be_visible()
    expect(moss.locator(".directive")).to_have_text(["Link aktiv · Einsetzbar"] * 3)
    host.locator("[data-search=recordSearch]").fill("")
    capture(host, "verlauf-1366", 1366)
    moss.reload()
    expect(moss.locator(".directive")).to_have_text(["Link aktiv · Einsetzbar"] * 3)
    action(moss, "history").first.click()
    expect(moss.locator(".record")).to_have_count(7)
    expect(action(moss, "edit-encounter")).to_have_count(0)
    print("OK Link-Tod, Formulareingabe, Hostkorrektur, Gastaktualisierung und Neuladen", flush=True)

    # Catch the repeatable base Eevee twice, then attempt the already claimed Aquana.
    for i, species in enumerate((133, 133, 129)):
        sim.start(i, 300+i, species, place="r32")
        sim.result(i, 300+i, "caught")
    sim.heartbeat("r32")
    expect(wave.locator(".player").filter(has_text="Evoli")).to_have_count(2)
    expect(wave.locator(".directive")).to_have_text(["Link aktiv · Einsetzbar"] * 3)
    sim.send(0, "evolution", pokemon_id=f"{300:08X}", species_id=134, level=13)
    expect(wave.locator(".directive")).to_have_text(["Entwicklung prüfen · Nicht einsetzen"] * 3)
    host.locator('[data-search="recordSearch"]').fill("Evoli")
    expect(host.locator(".record")).to_have_count(2)
    host.locator(".record").filter(has_text="Glutpfote").locator('[data-action="edit-encounter"]').click()
    form = host.locator("dialog[open] [data-form=encounter]")
    form.locator("[name=evolution_id]").select_option("135")
    expect(form.locator("[name=evolved]")).to_be_enabled()
    form.locator("[name=reason]").fill("Testkorrektur der Evoli-Entwicklung")
    preview(form)
    form.locator('[data-action="back-edit"]').click()
    expect(form.locator("[name=evolution_id]")).to_have_value("135")
    preview(form)
    form.locator("button[type=submit]").click()
    expect(form).not_to_be_visible()
    expect(wave.locator(".player").filter(has_text="Blitza")).to_have_count(1)
    expect(wave.locator(".directive")).to_have_text(["Link aktiv · Einsetzbar"] * 3)
    action(host, "links").click()
    expect(host.locator(".link-item .tag.good")).to_have_count(3)
    host.locator("[data-search=lockSearch]").fill("")
    for species, expected in (("Blitza", 1), ("Aquana", 1), ("Evoli", 0)):
        expect(host.locator(".family strong").filter(has_text=species)).to_have_count(expected)
    capture(host, "evoli-1366", 1366)
    print("OK zwei Evoli im Run, Aquana-Konflikt und Korrektur zu Blitza", flush=True)

    action(wave, "accounts").first.click()
    expect(wave.locator(".account")).to_have_count(1)
    expect(action(wave, "revoke")).to_have_count(1)
    wave.once("dialog", lambda dialog: dialog.accept())
    action(wave, "revoke").click()
    expect(wave.locator("[data-feedback]")).to_contain_text("widerrufen")
    expect(action(wave, "revoke")).to_have_count(0)
    print("OK Widerruf eines eigenen Geräts im Browser", flush=True)


def confirm_action(page, target):
    page.once("dialog", lambda dialog: dialog.accept())
    target.click()
    wait_idle(page)


def exercise_admin(pages, sim):
    host, moss, wave = pages
    url = str(sim.client.base_url.join(f"/api/runs/{sim.devices[0]['run_id']}"))
    access = str(sim.client.base_url.join("/api/access-log"))
    account = str(sim.client.base_url.join(f"/api/accounts/{sim.devices[1]['account_id']}"))
    action(host, "admin").first.click()
    action(moss, "admin").first.click()
    expect(moss.locator("h1")).to_have_text("Spielregeln")
    expect(moss.locator(".operations")).to_have_count(0)
    expect(moss.locator("[data-form=settings] input:enabled")).to_have_count(0)
    expect(moss.locator("[data-form=settings] button[type=submit]")).to_have_count(0)
    assert moss.request.get(access).status == 403
    assert moss.request.patch(account, data={"suspended": True}).status == 403
    assert moss.request.patch(url, data={"name": "Unzulässige Änderung"}).status == 403
    before = host.request.get(url).json()
    entry = before["encounters"][0]["id"]
    assert moss.request.post(f"{url}/encounters/{entry}/preview", data={"void": True}).status == 403
    assert moss.request.patch(f"{url}/encounters/{entry}", data={"void": True}).status == 403
    assert host.request.get(url).json()["revision"] == before["revision"]
    print("OK Gast sieht Regeln, kann weder Vorschau noch Adminfunktionen ausführen", flush=True)

    # Disable correction controls and combine water in a populated run. Undo both.
    settings = host.locator("[data-form=settings]")
    settings.locator("[name=corrections]").uncheck()
    settings.locator("[name=surf_separate]").uncheck()
    confirm_action(host, settings.locator("button[type=submit]"))
    expect(host.locator(".operations")).to_contain_text("Korrekturen sind ausgeschaltet")
    expect(action(host, "add-encounter")).to_have_count(0)
    expect(moss.locator("[name=surf_separate]")).not_to_be_checked()
    assert host.request.patch(f"{url}/encounters/{entry}", data={"void": True}).status == 409
    settings.locator("[name=corrections]").check()
    settings.locator("[name=surf_separate]").check()
    confirm_action(host, settings.locator("button[type=submit]"))
    expect(action(host, "add-encounter")).to_have_count(1)
    expect(moss.locator("[name=surf_separate]")).to_be_checked()

    # Add and then void a manual record without losing the audit trail.
    action(host, "add-encounter").click()
    form = host.locator("dialog[open] [data-form=encounter]")
    form.locator("[name=method]").select_option("fish")
    form.locator("[name=place_id]").select_option("cherry")
    form.locator("[name=species_id]").select_option("10")
    form.locator("[name=status]").select_option("caught")
    preview(form)
    count = len(before["encounters"])
    assert len(host.request.get(url).json()["encounters"]) == count
    form.locator("button[type=submit]").click()
    expect(form).not_to_be_visible()
    action(host, "history").first.click()
    host.locator("[data-search=recordSearch]").fill("Raupy")
    expect(host.locator(".record")).to_have_count(1)
    host.locator('.record [data-action="edit-encounter"]').click()
    form.locator("[name=void]").check()
    form.locator("[name=reason]").fill("Teststorno des Nachtrags")
    preview(form)
    form.locator("button[type=submit]").click()
    expect(form).not_to_be_visible()
    expect(host.locator(".record")).to_contain_text("Storniert")
    expect(host.locator(".journal .feed")).to_contain_text("Teststorno des Nachtrags")
    state = host.request.get(url).json()
    assert len(state["encounters"]) == count + 1 and len(state["links"]) == 3
    assert not any(lock["species_id"] == 10 for lock in state["locks"])
    print("OK Korrektursperre, gemeinsames Wasser, Nachtrag, Vorschau, Storno und Chronik", flush=True)

    action(host, "admin").first.click()
    sim.send(1, "heartbeat", state="error", place_id="r32", message="Spielversion prüfen")
    expect(host.locator(".ops-alerts")).to_contain_text("Spielversion prüfen")
    row = host.locator(".trainer-row").filter(has_text="Mooslicht")
    row.locator('[data-action="view-account"]').click()
    expect(host.locator(".selected-account strong")).to_have_text("Mooslicht")
    expect(host.locator(".access-log .feed")).to_contain_text("Gerät")
    moss_card = host.locator(".account").filter(has_text="Mooslicht")
    own = host.locator(".account").filter(has_text="Glutpfote")
    expect(own.locator('[data-action="suspend"], [data-action="reinvite"]')).to_have_count(0)
    expect(moss_card).to_contain_text("Test-PC 2")
    expect(action(wave, "suspend")).to_have_count(0)
    expect(wave.locator(".access-log")).to_have_count(0)
    capture(host, "konten-1366", 1366)
    capture(host, "konten-390", 390, 844)
    host.set_viewport_size({"width": 1366, "height": 900})

    confirm_action(host, moss_card.locator('[data-action="reinvite"]'))
    expect(host.locator("[data-invite]")).to_have_count(1)
    confirm_action(host, moss_card.locator('[data-action="cancel-invite"]'))
    expect(host.locator("[data-invite]")).to_have_count(0)
    expect(moss_card.locator('[data-action="cancel-invite"]')).to_have_count(0)
    expect(host.locator(".access-log")).to_contain_text("Einmallink für Mooslicht widerrufen")
    confirm_action(host, moss_card.locator('[data-action="logout-all"]'))
    expect(moss.locator("[data-form=login]")).to_be_visible()
    sim.send(1, "heartbeat", state="ready", message="Simulierter Client verbunden")
    sign_in(moss, "Mooslicht")
    confirm_action(host, moss_card.locator('[data-action="suspend"]'))
    expect(moss_card.locator(".account-top .tag")).to_have_text("Gesperrt")
    expect(moss.locator("[data-form=login]")).to_be_visible()
    expect(moss_card.locator(".device")).to_have_count(0)
    reply = sim.client.post("/api/device/runs", json={}, headers={
        "Authorization": "Bearer " + sim.devices[1]["token"],
    })
    assert reply.status_code in (401, 403)
    confirm_action(host, moss_card.locator('[data-action="suspend"]'))
    expect(moss_card.locator(".account-top .tag")).to_have_text("Aktiv")
    sign_in(moss, "Mooslicht")
    expect(moss.locator(".player")).to_have_count(3)
    expect(host.locator(".access-log")).to_contain_text("Mooslicht wieder freigegeben")
    print("OK Statusfehler, Konto-Sprung, Linkwiderruf, Sitzungsende, Sperren, Freigabe und Protokoll", flush=True)


def check_limit(host: Page, request):
    with host.expect_response(lambda r: r.status == 429 and "/api/accounts" in r.url) as reply:
        request()
    wait_idle(host)
    detail = reply.value.json()["detail"]
    assert "Minuten" in detail
    expect(host.locator("[data-feedback].error")).to_have_text(detail)
    expect(host.locator("[data-feedback].error")).to_be_in_viewport()


def exercise_invites(pages: list[Page]):
    host, guest = pages[:2]
    username = TRAINERS[1]
    card = host.locator(".account").filter(has_text=username)
    renew = card.locator('[data-action="reinvite"]')
    # Initial activation + revoked reset + this reset = three in the same window.
    confirm_action(host, renew)
    expect(host.locator(".invite strong")).to_contain_text("Passwort zurücksetzen")
    url = host.locator("[data-invite]").input_value()
    check_limit(host, lambda: confirm_action(host, renew))
    assert host.locator("[data-invite]").input_value() == url
    assert "#" not in host.locator("[data-login-url]").input_value()
    action(guest, "logout").click()
    expect(guest.locator('[data-form="login"]')).to_be_visible()
    wait_idle(guest)
    PASSWORDS[username] = secrets.token_urlsafe(24)
    activate(guest, url, username, False, host.locator("[data-login-url]").input_value())
    expect(host.locator("[data-invite]")).to_have_count(0)
    expect(guest.locator(".player")).to_have_count(3)

    # The first two accounts were created during the lobby flow.
    form = host.locator('[data-form="account"]')
    for i in range(3, 7):
        account_name = f"Testplatz{i}"
        form.locator("[name=username]").fill(account_name)
        form.locator("button[type=submit]").click()
        expect(host.locator(".invite strong")).to_contain_text(account_name)
        wait_idle(host)
        action(host, "hide-invite").click()
    form.locator("[name=username]").fill("Testplatz7")
    check_limit(host, lambda: form.locator("button[type=submit]").click())
    expect(form.locator("[name=username]")).to_have_value("Testplatz7")
    expect(host.locator(".account")).to_have_count(7)
    expect(host.locator("[data-invite]")).to_have_count(0)
    print("OK sichtbare HTTP-429-Hinweise für Link- und Kontolimit, vorheriger Link weiter nutzbar, Passwortwechsel und erneute Anmeldung", flush=True)


def main():
    REPORT.mkdir(exist_ok=True)
    expect.set_options(timeout=18_000)
    errors = []
    with tempfile.TemporaryDirectory(prefix="soul-link-browser-") as work:
        tmp = Path(work)
        with local_server(tmp) as (base, setup), sync_playwright() as pw:
            browser = pw.chromium.launch(channel="chrome", headless=True)
            try:
                pages = []
                for i in range(3):
                    context = browser.new_context(
                        accept_downloads=True, locale="de-DE", timezone_id="Europe/Berlin",
                        color_scheme="light", viewport={"width": 1366, "height": 850},
                    )
                    page = context.new_page()
                    page.set_default_timeout(18_000)
                    page.on("pageerror", lambda exc: errors.append(str(exc)))
                    pages.append(page)
                lobby(pages, base, setup)
                with httpx.Client(base_url=base, trust_env=False, timeout=10) as client:
                    devices = pair_devices(pages, client, tmp)
                    sim = Simulation(client, devices)
                    exercise_live(pages, sim)
                    exercise_admin(pages, sim)
                    exercise_invites(pages)
                assert not errors, errors
            finally:
                browser.close()
    print("OK Browserprüfung abgeschlossen. Temporäre Datenbank und Pakete entfernt.")


if __name__ == "__main__":
    main()

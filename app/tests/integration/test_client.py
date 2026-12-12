"""Client contract, using a local dummy API with no external network requests."""

from contextlib import contextmanager
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import secrets
from pathlib import Path
import shutil
import subprocess
import sys
import threading
import time

import pytest

from app.client import tracker


@pytest.mark.parametrize("value", [
    "http://example.test", "http://0.0.0.0", "http://169.254.169.254",
    "http://100.128.0.1", "http://172.32.0.1", "file:///test", "http://10.2.3.4/?token=X",
    "http://localhost:abc", "https://abc@localhost", "https://example.test/tracker",
    "http://127.0.0.1:0", "http://192.168.0.3#data", "https://a\\x", "http://[fdaa::3]",
])
def test_bad_address(value):
    with pytest.raises(tracker.Problem):
        tracker.server_address(value)


@pytest.mark.parametrize("value", [
    "http://localhost:8000", "http://[::1]:8000", "http://127.0.0.1:8100",
    "http://100.67.22.1", "http://192.168.254.250", "http://10.3.4.5", "http://172.31.0.3/",
    "https://privat.example",
])
def test_host(value):
    factory, _, _ = tracker.server_address(value)
    assert factory == (http.client.HTTPSConnection if value.startswith("https") else http.client.HTTPConnection)


@pytest.mark.skipif(os.name != "nt", reason="DPAPI is Windows-only")
def test_windows_credentials_bound_to_profile():
    secret = b"private-test-credential"
    encrypted = tracker.dpapi(secret, b"one")
    assert secret not in encrypted
    assert tracker.dpapi(encrypted, b"one", True) == secret
    with pytest.raises(tracker.Problem):
        tracker.dpapi(encrypted, b"two", True)


IDENTITY = {"run_id": "run-1", "player_id": "user-1"}
EVENT = {**IDENTITY, "event_id": "evt", "kind": "start", "at_ms": 1712354123000,
         "battle_id": "b-45", "pokemon_id": "12345678", "species_id": 45, "level": 8,
         "place_id": "r29", "method": "land"}
# Unique dummy credential, generated here only for the loopback test host.
TOKEN = secrets.token_urlsafe(32)


def package(root, base_url="http://127.0.0.1:8192"):
    cfg = {
        **IDENTITY, "game": "SoulSilver", "base_url": base_url, "name": 'A"lex · Test',
        "code": "private-pair-code", "places": {"33": "r29", "67": "cherry"},
    }
    profile = root / "profile.json"
    profile.write_text(json.dumps(cfg), encoding="utf-8")
    app = Path(__file__).resolve().parents[2]
    shutil.copyfile(app / "emulator" / "hgss_encounter_tracker.lua", root / "hgss_encounter_tracker.lua")
    shutil.copyfile(app / "client" / "tracker.py", root / "tracker.py")
    return profile


def write(folder, event, filename="event.json"):
    (folder / filename).write_text(json.dumps(event), encoding="utf-8")


class FakeHost:
    def __init__(self):
        self.payloads, self.headers = [], []
        self.phase = "active"
        self.return_code = 200
        self.skew = 55
        self.confirm = True

    def post(self, path, body, offset=None):
        self.payloads.append(body)
        self.headers.append(offset)
        if path == "/api/pair":
            return {**IDENTITY, "account_id": "id", "token": TOKEN}
        if body.get("kind") != "heartbeat" and self.return_code != 200:
            raise tracker.Rejected(self.return_code)
        return {"ok": self.confirm, "phase": self.phase, "server_ms": tracker.millis()+self.skew}


@pytest.fixture
def client(tmp_path):
    t = tracker.Tracker(package(tmp_path))
    t.prepare()
    t.token = TOKEN
    t.host = FakeHost()
    t.post = t.host.post
    return t


def test_replay_after_failure_and_restart(client, tmp_path):
    t = client
    write(t.out_dir, EVENT)
    t.host.return_code = 503
    with pytest.raises(tracker.Rejected):
        t.sync()
    old_offset = t.host.headers[-1]
    assert (t.out_dir / "event.json").is_file()
    restarted = tracker.Tracker(tmp_path / "profile.json")
    restarted.token = TOKEN
    restarted.post = t.host.post
    t.host.skew = -250
    t.host.return_code = 200
    assert restarted.sync()
    assert t.host.headers[-1] == old_offset
    assert t.host.payloads[-1] == EVENT
    assert not (t.out_dir / "event.json").exists()


@pytest.mark.parametrize("code", [401, 403, 409, 422, 500, 301])
def test_never_consume_without_confirmation(client, code):
    write(client.out_dir, EVENT)
    client.host.return_code = code
    if code in (422, 301):
        assert not client.sync()
    else:
        with pytest.raises(tracker.Rejected):
            client.sync()
    assert (client.out_dir/"event.json").exists()


def test_ack_required(client):
    write(client.out_dir, EVENT)
    client.heartbeat()
    client.host.confirm = False
    with pytest.raises(tracker.Problem):
        client.sync()
    assert (client.out_dir/"event.json").exists()


def test_stale_heartbeat_and_lobby(client):
    t = client
    write(t.out_dir, EVENT)
    write(t.out_dir, {"at_ms": tracker.millis()-90000, "state": "ready", "message": "Test"}, "heartbeat.json")
    os.utime(t.out_dir / "heartbeat.json", (time.time()-30, time.time()-30))
    t.host.phase = "lobby"
    assert not t.sync()
    heartbeat, = t.host.payloads
    assert heartbeat["kind"] == "heartbeat" and heartbeat["state"] == "waiting"
    assert (t.out_dir / "event.json").exists()
    t.host.phase = "active"
    write(t.out_dir, {"at_ms": tracker.millis(), "state": "ready", "message": "Test", "place_id": "r29"},
          "heartbeat.json")
    assert t.sync()
    assert t.host.payloads[1]["place_id"] == "r29"
    assert t.host.payloads[2] == EVENT


def test_partial_or_mismatched_player_cannot_block_valid_events(client):
    t = client
    write(t.out_dir, {**EVENT, "player_id": "user-2"}, "foreign.json")
    (t.out_dir / "broken.json").write_text("{")
    write(t.out_dir, EVENT, "z.json")
    write(t.out_dir, {**EVENT, "event_id": "evt2", "at_ms": EVENT["at_ms"]+1}, "a.json")
    assert not t.sync()
    assert [e["event_id"] for e in t.host.payloads[1:]] == ["evt", "evt2"]
    assert {file.name for file in t.out_dir.glob("*.json")} == {"foreign.json", "broken.json"}


def test_script_and_progressing_clock(client, tmp_path):
    t = client
    wrapper = (tmp_path / "SoulLink.lua").read_text(encoding="ascii")
    assert "SOULLINK_CONFIG" in wrapper and '[33] = "r29"' in wrapper
    assert "private-pair-code" not in wrapper and "127.0.0.1" not in wrapper and TOKEN not in wrapper
    before = int((t.out_dir / "clock.txt").read_text())
    stop = threading.Event()
    clock = threading.Thread(target=t.serve_clock, args=(stop,))
    clock.start()
    try:
        time.sleep(0.10)
    finally:
        stop.set()
        clock.join(1)
    assert int((t.out_dir / "clock.txt").read_text()) > before


@contextmanager
def local_api(*, redirect=False):
    results = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            results.append((self.path, dict(self.headers), data))
            if redirect:
                self.send_response(307)
                self.send_header("Location", "/different")
                self.end_headers()
                return
            if self.path == "/api/pair":
                response = {**IDENTITY, "account_id": "test", "token": TOKEN}
            else:
                response = {"ok": True, "phase": "active", "server_ms": tracker.millis()}
            raw = json.dumps(response).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}", results
        finally:
            server.shutdown()
            thread.join(2)


def test_no_redirect(tmp_path):
    with local_api(redirect=True) as (url, results):
        tracker_client = tracker.Tracker(package(tmp_path, url))
        with pytest.raises(tracker.Rejected):
            tracker_client.authenticate()
        assert len(results) == 1


@pytest.mark.skipif(os.name != "nt", reason="CLI uses Windows-only DPAPI and msvcrt")
def test_packaged_cli_real_loopback_and_dpapi(tmp_path):
    with local_api() as (url, results):
        t = tracker.Tracker(package(tmp_path, url))
        write(t.out_dir, EVENT)
        for _ in range(2):
            process = subprocess.run(
                [sys.executable, "-X", "utf8", str(tmp_path / "tracker.py"), "--once"],
                capture_output=True, timeout=10,
            )
            assert process.returncode == 0, process.stderr.decode()
            assert TOKEN.encode() not in process.stdout and b"private-pair-code" not in process.stdout
        assert TOKEN.encode() not in t.session.read_bytes()
        assert [p for p, _, _ in results] == ["/api/pair", "/api/events", "/api/events", "/api/events"]
        assert "Authorization" not in results[0][1]
        assert results[2][1]["Authorization"] == "Bearer " + TOKEN
        assert "X-Clock-Offset-Ms" in results[2][1]
        assert results[2][2] == EVENT
        assert not (t.out_dir / "event.json").exists()



@pytest.mark.skipif(os.name != "nt", reason="DPAPI is Windows-only")
def test_confirmed_run_switch_reuses_device_but_isolates_queue(tmp_path, monkeypatch):
    cfg = package(tmp_path)
    t = tracker.Tracker(cfg)
    t.prepare()
    t.post = FakeHost().post
    t.authenticate()
    original_folder, original_session = t.out_dir, t.session
    available = [
        {**IDENTITY, "name": "Alt", "phase": "active", "game": "SoulSilver"},
        {"run_id": "run-2", "player_id": "user-2", "name": "Neu", "phase": "lobby", "game": "HeartGold"},
    ]
    t.post = lambda path, body: {"runs": available}
    entries = iter(["2", "nein", "2", "JA", "1", "ja"])
    monkeypatch.setattr("builtins.input", lambda question: next(entries))
    t.change_run()
    assert t.identity == IDENTITY
    t.change_run()
    again = tracker.Tracker(cfg)
    again.authenticate()
    assert again.token == TOKEN and again.session == original_session
    assert again.out_dir != original_folder and again.identity["run_id"] == "run-2"
    assert again.game == "HeartGold"
    assert "run-2" in (tmp_path / "SoulLink.lua").read_text()
    again.post = t.post
    again.change_run()
    assert tracker.Tracker(cfg).out_dir == original_folder


def test_switch_with_pending_json_is_blocked(client):
    write(client.out_dir, EVENT)
    with pytest.raises(tracker.Problem):
        client.change_run()
    assert client.identity == IDENTITY
    assert (client.out_dir/"event.json").is_file()


def test_forward_evolution(client):
    event = {**IDENTITY, "kind": "evolution", "event_id": "evolution-ABCDEF00", "at_ms": 1712354123000,
             "species_id": 196, "level": 11, "pokemon_id": "ABCDEF00"}
    write(client.out_dir, event)
    assert client.sync()
    assert client.host.payloads[-1] == event


@pytest.mark.skipif(os.name != "nt", reason="DPAPI is Windows-only")
def test_failed_switch_restores_original_queue_and_binding(client, monkeypatch):
    previous = client.out_dir
    before = (client.root/"SoulLink.lua").read_bytes()
    replace = tracker.replace_file

    def blocked(path, data, **kwargs):
        if path == client.target_file:
            raise PermissionError
        replace(path, data, **kwargs)

    monkeypatch.setattr(tracker, "replace_file", blocked)
    with pytest.raises(PermissionError):
        client.activate({"run_id":"second", "player_id":"elsewhere", "game":"HeartGold", "name":"New"})
    assert client.out_dir == previous
    assert client.identity == IDENTITY
    assert client.active_file.read_text() == client.binding
    assert before == (client.root/"SoulLink.lua").read_bytes()
    assert not client.target_file.exists()


def test_close_with_backlog_keeps_unacknowledged_events(client):
    write(client.out_dir, EVENT)
    stop = threading.Event()
    stop.set()
    assert not client.sync(stop)
    assert (client.out_dir/"event.json").is_file()
    assert client.sync()
    assert not (client.out_dir/"event.json").exists()

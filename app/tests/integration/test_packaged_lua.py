"""Loopback acceptance test of the actual ZIP, Lua observer, DPAPI, FastAPI and SQLite.

Only the emulator RAM and frame clock are synthetic. Everything is disposable under tmp_path.
"""

from contextlib import contextmanager
import io
import os
from pathlib import Path
import socket
import threading
import time
from zipfile import ZipFile

import httpx
import pytest
import uvicorn

from app.client.tracker import Tracker
from app.src.main import create_app

pytest.importorskip("lupa.lua51")
from test_emulator import Game, MAP, SETUP, TEAM, pk4  # noqa: E402
from test_windows_exe import invoke  # noqa: E402


@contextmanager
def local_server(path):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{sock.getsockname()[1]}"
        app = create_app(path, base_url=url)
        config = uvicorn.Config(app, log_level="error", access_log=False, ws="none")
        server = uvicorn.Server(config)
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 10
            while not server.started and thread.is_alive() and time.monotonic() < deadline:
                time.sleep(0.01)
            assert server.started
            yield url, app
        finally:
            server.should_exit = True
            thread.join(10)


def package(client, url, player_id, directory):
    response = client.post(f"{url}/players/{player_id}/package").raise_for_status()
    with ZipFile(io.BytesIO(response.content)) as archive:
        assert all(Path(name).name == name for name in archive.namelist())
        files = set(archive.namelist())
        assert {"profile.json", "hgss_encounter_tracker.lua", "START.txt"} <= files
        if "SoulLink.exe" in files:
            assert files == {"profile.json", "hgss_encounter_tracker.lua", "START.txt", "SoulLink.exe"}
        else:
            assert {"tracker.py", "start_spieler.bat", "run_wechseln.bat"} <= files
        archive.extractall(directory)
    t = Tracker(directory / "profile.json")
    t.prepare()
    assert t.sync() and t.phase == "lobby"
    game = Game(t.out_dir)
    game.api.dofile((directory / "SoulLink.lua").as_posix())
    return game, t


@pytest.mark.skipif(os.name != "nt", reason="The packaged client protects device credentials via Windows DPAPI.")
def test_packaged_multiplayer_from_lua_to_sqlite(tmp_path, monkeypatch):
    monkeypatch.setattr("test_emulator.T0", time.time_ns() // 1_000_000 - 5000)
    database = tmp_path / "tracker.sqlite3"
    with (local_server(database) as (base_url, app),
          httpx.Client(base_url=base_url, trust_env=False) as host,
          httpx.Client(base_url=base_url, trust_env=False) as guest):
        password = "isolierter Testlauf 2026"
        host.post("/api/setup", json=dict(code=app.state.auth.bootstrap(), username="Host", password=password)).raise_for_status()
        invitation = host.post("/api/accounts", json={"username": "Gast"}).raise_for_status().json()
        guest.post("/api/join", json=dict(code=invitation["url"].split("#join=")[1], password=password)).raise_for_status()
        account = guest.get("/api/meta").json()["account_id"]
        run = host.post("/api/runs", json={"name": "Alpha", "host_name": "A", "slots": 2}).raise_for_status().json()
        url = "/api/runs/" + run["id"]
        player = host.post(url+"/players", json={"account_id": account, "name": "B", "game": "SoulSilver"}).raise_for_status().json()["players"][1]
        guest.patch(url+"/players/"+player["id"], json={"ready": True}).raise_for_status()
        a, t1 = package(host, url, run["players"][0]["id"], tmp_path/"host")
        b, t2 = package(guest, url, player["id"], tmp_path/"gast")
        host.post(url+"/start").raise_for_status()

        for game, client, species in ((a, t1, 152), (b, t2, 158)):
            game.set(MAP, 61)
            game.party(TEAM)
            game.frame(15)
            game.party(TEAM, pk4(0x10, species))
            game.frame(80)
            client.last_heartbeat = 0
            assert client.sync()
        state = host.get(url).json()
        assert state["links"][0]["state"] == "active"
        assert [p["connection"]["place_id"] for p in state["players"]] == ["newbark", "newbark"]

        for game, client, species in ((a, t1, 133), (b, t2, 25)):
            game.battle(pokemon=pk4(0x20, species))
            game.frame(230)
            assert client.sync()
            game.set(SETUP + 0x14, 4)
            game.frame(650)
            executable = client.root / "SoulLink.exe"
            if client is t2 and executable.is_file():
                # The guest's captured Pokemon travels through the actual
                # downloaded EXE, with no Python installation on PATH.
                assert invoke(executable, tmp_path).returncode == 0
                assert client.pending() == ([], 0)
            else:
                assert client.sync()
            game.finish()
            game.frame(700)
        state = guest.get(url).json()
        assert len(state["encounters"]) == 4 and len(state["links"]) == 2
        assert state["links"][1]["state"] == "active"
        assert all(e["source"] == "lua" and e["status"] == "caught" for e in state["encounters"])

        # Same PID on two machines. Evolution belongs to A. B's KO must kill both.
        a.party(TEAM, pk4(0x20, 196))
        a.frame(900)
        assert t1.sync()
        b.party(TEAM, pk4(0x20, 25, hp=0))
        b.frame(1300)
        t2 = Tracker(tmp_path/"gast"/"profile.json")
        assert t2.sync()
        state = host.get(url).json()
        assert not state["pending"]
        assert state["links"][1]["state"] == "dead"
        eevee = next(e for e in state["encounters"] if e["species_id"] == 133)
        assert eevee["current_species_id"] == 196
        assert eevee["player_id"] == t1.identity["player_id"]
        assert 196 in {lock["lock_id"] for lock in state["locks"]}

        second = host.post("/api/runs", json={"name": "Beta", "host_name": "A", "slots": 2}).raise_for_status().json()
        runs = t1.post("/api/device/runs", {})["runs"]
        assert len(runs) == 2
        assert len(t2.post("/api/device/runs", {})["runs"]) == 1
        selection = next(i for i, r in enumerate(runs, 1) if r["run_id"] == second["id"])
        replies = iter([str(selection), "JA"])
        monkeypatch.setattr("builtins.input", lambda _: next(replies))
        os.utime(t1.out_dir/"heartbeat.json", (1_700_000_000, 1_700_000_000))
        t1.change_run()
        switched = Tracker(tmp_path/"host"/"profile.json")
        assert switched.identity["run_id"] == second["id"]
        assert switched.sync() and switched.token == t1.token and switched.phase == "lobby"
        assert not host.get("/api/runs/"+second["id"]).json()["encounters"]

    reopened = create_app(database)
    durable = reopened.state.store.get(run["id"], {"id": account, "admin": False})
    assert len(durable["encounters"]) == 4 and durable["links"][1]["state"] == "dead"

"""Restart the real CLI and replay a queued battle through the downloaded Windows EXE.

Only the encounter data is synthetic. Both host processes and all player data
are isolated under pytest's temporary directory, on a single loopback port.
"""
from contextlib import closing, contextmanager
import hashlib
from io import BytesIO
import json
import os
from pathlib import Path
import secrets
import socket
import sqlite3
import subprocess
import sys
import time
from zipfile import ZipFile

import httpx
import pytest


APP = Path(__file__).resolve().parents[2]
EXE = APP / "client" / "dist" / "SoulLink.exe"
HOST = "127.0.0.1"
pytestmark = pytest.mark.skipif(os.name != "nt" or not EXE.is_file(),
                                reason="This test requires the locally built Windows client")


def cli(db, port):
    return [sys.executable, "-X", "utf8", str(APP/"run_dashboard.py"),
            "--database", str(db), "--port", str(port)]


@contextmanager
def service(db, port):
    """Wait for this child to bind successfully before sending any request."""
    url = f"http://{HOST}:{port}"
    output = db.parent / f"service-{secrets.token_hex(4)}.txt"
    with output.open("wb") as stream:
        process = subprocess.Popen(
            [*cli(db, port), "--service"], cwd=db.parent,
            stdout=stream, stderr=stream, stdin=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        try:
            greeting = f"Soul Link · {url} ·".encode()
            deadline = time.monotonic() + 40
            while greeting not in output.read_bytes():
                if process.poll() is not None or time.monotonic() > deadline:
                    pytest.fail("The isolated dashboard child did not reach its own startup banner.")
                time.sleep(0.05)
            assert process.poll() is None
            with httpx.Client(base_url=url, trust_env=False, timeout=20) as browser:
                yield browser
        finally:
            # Never signal by process name, port, or process group.
            if process.poll() is None:
                process.terminate()
            process.wait(timeout=15)
    assert b"#setup=" not in output.read_bytes() and b"#join=" not in output.read_bytes()


def sync(exe, expected):
    environment = {k:v for k,v in os.environ.items() if not k.startswith("PYTHON")}
    environment["PATH"] = str(Path(os.environ["SystemRoot"])/"System32")
    completed = subprocess.run(
        [str(exe), "--once"], cwd=exe.parent.parent, env=environment,
        timeout=50, capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW,
    )
    assert completed.returncode == expected


def test_process_restart_and_offline_result(tmp_path):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as reservation:
        reservation.bind((HOST, 0))
        port = reservation.getsockname()[1]
    db = tmp_path / "isolated.sqlite3"
    account = {"username": "u" + secrets.token_hex(6), "password": secrets.token_urlsafe(27)}
    with service(db, port) as browser:
        bootstrap = subprocess.run(
            [*cli(db, port), "--bootstrap-only"], cwd=tmp_path, check=True, timeout=40,
            capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW,
        )
        prefix = f"http://{HOST}:{port}/#setup="
        code, = [line[len(prefix):] for line in bootstrap.stdout.decode("utf-8").splitlines()
                 if line.startswith(prefix)]
        browser.post("/api/setup", json=dict(account, code=code)).raise_for_status()
        run = browser.post("/api/runs", json={
            "name": "r" + secrets.token_hex(5), "host_name": account["username"],
            "game": "SoulSilver", "slots": 2,
        }).raise_for_status().json()
        endpoint = "/api/runs/" + run["id"]
        player = run["players"][0]["id"]
        guest = browser.post(endpoint+"/players", json={
            "name": "p" + secrets.token_hex(5), "game": "SoulSilver",
        }).raise_for_status().json()["players"][1]
        browser.patch(endpoint+"/players/"+guest["id"], json={"ready": True}).raise_for_status()
        assert browser.post(endpoint+"/start").raise_for_status().json()["phase"] == "active"

        content = browser.post(endpoint+"/players/"+player+"/package").raise_for_status().content
        folder = tmp_path / "test player"
        with ZipFile(BytesIO(content)) as archive:
            assert set(archive.namelist()) == {"SoulLink.exe", "profile.json", "hgss_encounter_tracker.lua", "START.txt"}
            archive.extractall(folder)
        exe = folder / "SoulLink.exe"
        assert hashlib.sha256(exe.read_bytes()).digest() == hashlib.sha256(EXE.read_bytes()).digest()
        profile = json.loads((folder/"profile.json").read_bytes())
        assert profile["base_url"] == f"http://{HOST}:{port}"
        assert profile["run_id"] == run["id"] and profile["player_id"] == player

        sync(exe, 0)
        session, = list((folder/"lokal").glob("*/zugang-*.dpapi"))
        session_digest = hashlib.sha256(session.read_bytes()).digest()
        assert (folder/"SoulLink.lua").is_file()
        spool = session.parent
        shared = {"player_id": player, "run_id": run["id"], "battle_id": "b-" + secrets.token_hex(8),
                  "pokemon_id": secrets.token_hex(4).upper()}
        start = dict(shared, kind="start", event_id="start-" + shared["battle_id"],
                     at_ms=time.time_ns()//1_000_000, method="land", place_id="r29", species_id=152, level=4)
        start_file = spool / (start["event_id"]+".json")
        start_file.write_text(json.dumps(start), encoding="utf-8")
        sync(exe, 0)
        assert not start_file.exists()
        initial, = browser.get(endpoint).raise_for_status().json()["encounters"]
        assert initial["status"] == "encountered" and initial["decision"] == "valid"

    # Exclusively reserve the old port without listening. No unrelated server
    # can receive a bearer token in the intentional offline interval.
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as offline:
        offline.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        offline.bind((HOST, port))
        result = dict(shared, kind="result", event_id="result-"+shared["battle_id"],
                      at_ms=time.time_ns()//1_000_000, status="caught")
        payload = json.dumps(result).encode()
        result_file = spool / (result["event_id"]+".json")
        result_file.write_bytes(payload)
        sync(exe, 1)
        assert result_file.read_bytes() == payload

    with service(db, port) as restarted:
        assert restarted.get(endpoint).status_code == 401
        restarted.post("/api/login", json=account).raise_for_status()
        assert restarted.get(endpoint).raise_for_status().json()["encounters"][0]["status"] == "encountered"
        # Also replay the already acknowledged start, as after a lost response.
        start_file.write_text(json.dumps(start), encoding="utf-8")
        sync(exe, 0)
        assert not result_file.exists() and not start_file.exists()
        assert hashlib.sha256(session.read_bytes()).digest() == session_digest
        state = restarted.get(endpoint).raise_for_status().json()
        final, = state["encounters"]
        assert not state["pending"] and state["phase"] == "active"
        assert final["id"] == initial["id"] and final["player_id"] == player
        assert final["status"] == "caught" and final["attempt"] == 1

    with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as connection:
        assert connection.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
        assert connection.execute("SELECT COUNT(*) FROM auth_devices").fetchone() == (1,)
        rows = connection.execute("SELECT kind, event_id FROM device_events ORDER BY at_ms").fetchall()
        assert rows == [("start", start["event_id"]), ("result", result["event_id"])]
        snapshot, = connection.execute("SELECT data FROM dashboard_runs WHERE id=?", (run["id"],)).fetchone()
        assert json.loads(snapshot)["encounters"] == [final]

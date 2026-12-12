"""Desktop status and real network worker tests. No interaction with the user's desktop."""
import os
import queue
import time

import pytest

pytest.importorskip("tkinter")
from app.client.desktop import Connection, Status
from app.client.tracker import Tracker
from test_client import local_api, package, write


def status(**changes):
    values = dict(username="Glutpfote", run="Demo", game="SoulSilver", paired=True, connected=True,
                  phase="active", count=0, lua="ready", message="Spiel läuft", error="", invalid=False)
    return Status(**{**values, **changes})


@pytest.mark.parametrize("changes,heading", [
    ({"error": "Offline"}, "Verbindung prüfen"),
    ({"invalid": True}, "Ereignis zurückgehalten"),
    ({"lua": "missing"}, "SoulLink.lua in DeSmuME öffnen"),
    ({"lua": "error"}, "DeSmuME prüfen"),
    ({"lua": "warning"}, "DeSmuME prüfen"),
    ({"lua": "waiting"}, "Spielstand laden"),
    ({"phase": "lobby"}, "Auf den gemeinsamen Start warten"),
    ({"lua": "battle"}, "Kampf erkannt"),
    ({}, "Alles bereit"),
])
def test_guidance(changes, heading):
    assert status(**changes).guidance()[0] == heading


def next_update(worker, expected):
    until = time.monotonic() + 8
    while time.monotonic() < until:
        try:
            kind, value = worker.updates.get(timeout=0.25)
        except queue.Empty:
            continue
        assert kind not in ("fatal", "action-error"), value
        if kind == expected:
            return value
    raise AssertionError(f"Missing desktop update: {expected}")


@pytest.mark.skipif(os.name != "nt", reason="Uses Windows locking and DPAPI")
def test_background_sync_and_close(tmp_path):
    with local_api() as (url, requests):
        profile = package(tmp_path, url)
        client = Tracker(profile)
        worker = Connection(profile)
        worker.thread.start()
        try:
            assert next_update(worker, "status").connected is None
            initial = next_update(worker, "status")
            assert initial.connected and initial.paired and initial.lua == "missing"
            assert (tmp_path/"SoulLink.lua").exists()
            write(client.out_dir, {"at_ms": int(time.time()*1000), "state": "battle", "message": "Angeln"},
                  "heartbeat.json")
            worker.commands.put(("retry", None))
            current = next_update(worker, "status")
            assert current.lua == "battle" and current.message == "Angeln"
            assert len([r for r in requests if r[0] == "/api/pair"]) == 1
        finally:
            worker.stop.set()
            worker.commands.put(("stop", None))
            worker.thread.join(7)
        assert not worker.thread.is_alive()
        with client.acquire():
            assert client.session.exists()

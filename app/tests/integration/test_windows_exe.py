"""Smoke-test the local Windows artifact without any real account, ROM or user profile."""

import os
from pathlib import Path
import shutil
import subprocess
import time

import pytest

from app.client import tracker
from test_client import EVENT, TOKEN, local_api, package, write


EXE = Path(__file__).resolve().parents[2] / "client" / "dist" / "SoulLink.exe"
pytestmark = pytest.mark.skipif(os.name != "nt" or not EXE.is_file(),
                                reason="Windows EXE is a local build artifact")


def invoke(executable, cwd):
    # No PATH lookup or system Python required by the executable.
    environment = {k:v for k,v in os.environ.items() if not k.startswith("PYTHON")}
    environment["PATH"] = str(Path(os.environ["SystemRoot"])/"System32")
    return subprocess.run([str(executable), "--once"], cwd=cwd, env=environment,
                          timeout=35, capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)


def test_onefile_without_python_or_user_profile(tmp_path):
    directory = tmp_path / "Spieler Paket"
    directory.mkdir()
    exe = directory / "SoulLink.exe"
    shutil.copyfile(EXE, exe)
    assert invoke(exe, tmp_path).returncode == 1
    with local_api() as (url, requests):
        profile = package(directory, url)
        (directory/"tracker.py").unlink()
        device = tracker.Tracker(profile)
        write(device.out_dir, {**EVENT, "at_ms": int(time.time()*1000)})
        for _ in range(2):
            process = invoke(exe, tmp_path)
            assert process.returncode == 0
            assert not process.stdout and not process.stderr
        assert (directory/"SoulLink.lua").exists()
        assert "private-pair-code" not in (directory/"SoulLink.lua").read_text()
        assert TOKEN.encode() not in device.session.read_bytes()
        assert [r[0] for r in requests] == ["/api/pair", "/api/events", "/api/events", "/api/events"]
        assert requests[2][2]["kind"] == "start" and requests[2][1]["Authorization"] == "Bearer " + TOKEN
        assert not (device.out_dir/"event.json").exists()


def test_exe_neutral_archive():
    reader = pytest.importorskip("PyInstaller.archive.readers")
    archive = reader.CArchiveReader(str(EXE))
    assets = {name.lower() for name in archive.toc}
    assert not any(name.endswith((".nds", ".sav", ".dsv", ".lua", ".dpapi", ".json", ".sqlite3", ".db", ".state"))
                   for name in assets)
    assert any("tcl" in item for item in assets)
    assert any("tk" in item for item in assets)
    assert any("python3" in item and item.endswith(".dll") for item in assets)

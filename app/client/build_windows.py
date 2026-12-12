"""Build the neutral Windows EXE from this folder, without bundling any game assets."""
import hashlib
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import zlib

from PyInstaller.archive.readers import CArchiveReader


def icon():
    # Pixel-art link, drawn programmatically. PNG bytes in a single ICO frame.
    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag+data))

    def color(x, y):
        for cx, cy in ((7, 14), (15, 7)):
            if cx <= x <= cx+14 and cy <= y <= cy+14 and not (cx+3 <= x <= cx+11 and cy+3 <= y <= cy+11):
                return bytes((32, 51, 52, 255))
        return bytes((217, 236, 141, 255))

    raw = b"".join(b"\0" + b"".join(color(x*36//64, y*36//64) for x in range(64)) for y in range(64))
    png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 64, 64, 8, 6, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))
    return struct.pack("<HHHBBBBHHII", 0, 1, 1, 64, 64, 0, 0, 1, 32, len(png), 22) + png


def build():
    if os.name != "nt" or struct.calcsize("P") != 8:
        raise SystemExit("Windows x64 mit 64-Bit-Python erforderlich.")
    here = Path(__file__).resolve().parent
    destination = here / "dist"
    destination.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="soul-link-build-") as temp:
        staging = Path(temp)
        for filename in ("desktop.py", "tracker.py"):
            (staging / filename).write_bytes((here / filename).read_bytes())
        (staging/"soul.ico").write_bytes(icon())
        subprocess.run([sys.executable, "-m", "PyInstaller", "--onefile", "--windowed",
                        "--icon", "soul.ico", "--name", "SoulLink", "--noupx",
                        "--log-level", "WARN", "desktop.py"],
                       cwd=staging, env={**os.environ, "PYINSTALLER_CONFIG_DIR": str(staging/"cache")}, check=True)
        exe = staging / "dist" / "SoulLink.exe"
        archive = CArchiveReader(str(exe))
        forbidden = (".nds", ".sav", ".dsv", ".lua", ".dpapi", ".json", ".sqlite3", ".db", ".state")
        assert not any(name.lower().endswith(forbidden) for name in archive.toc), "Unerwartete Daten"
        blob = exe.read_bytes()
        digest = hashlib.sha256(blob).hexdigest()
        staged = destination/"SoulLink.exe.part"
        staged.write_bytes(blob)
        staged.replace(destination/"SoulLink.exe")
        print(f"SoulLink.exe · {len(blob)} Bytes · SHA-256 {digest}")


if __name__ == "__main__":
    build()

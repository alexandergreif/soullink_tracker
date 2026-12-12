"""Privater Soul-Link-Client. Python 3.10+, ausschließlich Standardbibliothek."""

from __future__ import annotations

import argparse
import ctypes
import hashlib
import http.client
import ipaddress
import json
import os
from pathlib import Path
import re
import sys
import threading
import time
from urllib.parse import urlsplit


def millis() -> int:
    return time.time_ns() // 1_000_000


class Problem(Exception):
    """Human-readable, deliberately free of credentials and server payloads."""


class Rejected(Problem):
    def __init__(self, status):
        self.status = status
        explanation = {
            401: "Zugang ungültig oder widerrufen. Bitte neues Spielerpaket verwenden.",
            403: "Zugang gesperrt. Bitte Host um ein neues Spielerpaket bitten.",
            409: "Run noch nicht gestartet oder Zuordnung geändert. Lobby prüfen.",
            422: "Ungültiger Datensatz. Bitte Version und Zuordnung prüfen.",
        }.get(status, "Server hat die Übertragung nicht bestätigt.")
        super().__init__(f"HTTP {status} · {explanation}")


def replace_file(path: Path, data: bytes, *, durable=True):
    temp = path.with_suffix(path.suffix + ".part")
    with temp.open("wb") as file:
        file.write(data)
        if durable:
            file.flush()
            os.fsync(file.fileno())
    temp.replace(path)


def dpapi(data: bytes, context: bytes, decrypt=False) -> bytes:
    """Current Windows user only. Bind to the exact server/run/player tuple."""
    if os.name != "nt":
        raise Problem("Dieser Client benötigt Windows mit DPAPI für die lokale Anmeldung.")

    class Blob(ctypes.Structure):
        _fields_ = [("size", ctypes.c_uint32), ("data", ctypes.c_void_p)]

    crypt = ctypes.WinDLL("crypt32", use_last_error=True)
    release = ctypes.WinDLL("kernel32").LocalFree
    release.argtypes = [ctypes.c_void_p]
    release.restype = ctypes.c_void_p
    operation = crypt.CryptUnprotectData if decrypt else crypt.CryptProtectData
    operation.argtypes = [
        ctypes.POINTER(Blob), ctypes.c_void_p, ctypes.POINTER(Blob), ctypes.c_void_p,
        ctypes.c_void_p, ctypes.c_uint32, ctypes.POINTER(Blob),
    ]
    operation.restype = ctypes.c_int
    source, entropy = ctypes.create_string_buffer(data), ctypes.create_string_buffer(context)
    payload = Blob(len(data), ctypes.addressof(source))
    extra = Blob(len(context), ctypes.addressof(entropy))
    result = Blob()
    # CRYPTPROTECT_UI_FORBIDDEN. No machine-wide key and no UI prompt.
    if not operation(ctypes.byref(payload), None, ctypes.byref(extra), None, None, 1, ctypes.byref(result)):
        raise Problem("Windows konnte die Anmeldung nicht sichern oder lesen. Windows-Konto und Paket prüfen.")
    try:
        return ctypes.string_at(result.data, result.size)
    finally:
        release(result.data)


def server_address(address):
    if not isinstance(address, str) or re.search(r"[\s\\#?@]", address):
        raise Problem("Ungültige Serveradresse im Profil.")
    try:
        parsed = urlsplit(address)
        host = parsed.hostname
        port = parsed.port
    except ValueError:
        raise Problem("Fehlerhafte Serveradresse im Profil.") from None
    if not host or parsed.path not in ("", "/") or port == 0:
        raise Problem("Das Profil muss eine Serveradresse ohne Pfad enthalten.")
    if parsed.scheme == "https":
        return http.client.HTTPSConnection, host, port
    # Use numeric addresses for private HTTP, without DNS or system proxies.
    if host == "localhost":
        host = "127.0.0.1"
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        ip = None
    networks = ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "100.64.0.0/10")
    allowed = ip and (ip.is_loopback or any(ip in ipaddress.ip_network(n) for n in networks))
    if parsed.scheme == "http" and allowed:
        return http.client.HTTPConnection, host, port
    raise Problem("Nur HTTPS oder lokale und private IP-Adressen über HTTP sind zulässig.")


def lua_string(value: str) -> str:
    """Use ASCII Lua source with escaped bytes for the Windows ANSI C runtime."""
    try:
        raw = value.encode("mbcs" if os.name == "nt" else "utf-8", errors="strict")
    except UnicodeError:
        raise Problem("Bitte den entpackten Ordner in einen Pfad ohne Sonderzeichen verschieben.") from None
    return '"' + "".join(chr(b) if 32 <= b < 127 and b not in (34, 92) else f"\\{b:03}" for b in raw) + '"'


def read_object(path: Path) -> dict:
    if path.stat().st_size > 128 * 1024:
        raise ValueError("Größenlimit")
    value = json.loads(path.read_bytes())
    if not isinstance(value, dict):
        raise ValueError("JSON-Objekt fehlt")
    return value


class Tracker:
    def __init__(self, profile_path):
        self.root = Path(profile_path).resolve().parent
        try:
            profile = read_object(Path(profile_path))
            for key in ("run_id", "player_id", "base_url", "code", "game"):
                if not isinstance(profile.get(key), str) or not profile[key]:
                    raise ValueError
            if profile["game"] not in ("HeartGold", "SoulSilver"):
                raise ValueError
            self.places = {int(k): v for k, v in profile["places"].items()
                           if isinstance(v, str) and v}
            if not self.places or len(self.places) != len(profile["places"]):
                raise ValueError
        except (ValueError, TypeError, KeyError, OSError, AttributeError):
            raise Problem("profile.json fehlt oder ist unvollständig. Bitte das ganze Spielerpaket entpacken.") from None
        self.server = server_address(profile["base_url"])
        self.name = str(profile.get("name") or "Windows-Tracker")[:60]
        self.username = str(profile.get("username") or profile.get("player_name") or self.name.split(" – ")[0])
        self.code, self.game = profile["code"], profile["game"]
        self.base_url = profile["base_url"]
        self.original = {k: profile[k] for k in ("run_id", "player_id")}
        self.context = self.directory_key(self.original)
        self.local = self.root / "lokal"
        self.active_file = self.local / "aktiv.txt"
        package = hashlib.sha256(self.code.encode()).hexdigest()[:16]
        self.target_file = self.local / f"auswahl-{package}.dpapi"
        self.session = self.local / self.context.hex()[:16] / f"zugang-{package}.dpapi"
        if self.target_file.exists():
            saved = dpapi(self.target_file.read_bytes(), self.context, decrypt=True)
            self.select_target(json.loads(saved))
        else:
            self.select_target(profile)
        self.token = None
        self.clock_offset = 0
        self.clock_guard = threading.Lock()
        self.last_heartbeat = 0
        self.phase = None
        self.last_notice = {}
        self.last_file_time = None
        self.last_beat = {}

    def directory_key(self, identity):
        return hashlib.sha256(json.dumps([self.base_url, identity]).encode()).digest()

    def select_target(self, target):
        if (not isinstance(target, dict) or target.get("game") not in ("HeartGold", "SoulSilver")
                or not all(isinstance(target.get(k), str) and target[k] for k in ("run_id", "player_id"))):
            raise Problem("Ungültige Spielerauswahl. Bitte das Spielerpaket prüfen.")
        self.identity = {k: target[k] for k in ("run_id", "player_id")}
        self.game = target["game"]
        self.run_name = str(target.get("run_name") or target.get("name") or self.identity["run_id"])
        self.binding = self.directory_key(self.identity).hex()[:16]
        self.out_dir = self.local / self.binding
        self.out_dir.mkdir(mode=0o700, parents=True, exist_ok=True)

    def check_empty(self):
        waiting = [p for p in self.out_dir.glob("*.json*") if not p.name.startswith("heartbeat.json")]
        if waiting:
            raise Problem("Es gibt noch offene Ereignisse. Zuerst die Übertragung abschließen.")

    def available_runs(self):
        self.authenticate()
        runs = self.post("/api/device/runs", {}).get("runs")
        if not isinstance(runs, list) or not runs:
            raise Problem("Keine zugewiesenen Runs gefunden.")
        if not all(isinstance(r, dict) and all(isinstance(r.get(k), str) and r[k]
                   for k in ("name", "phase", "run_id", "player_id", "game")) for r in runs):
            raise Problem("Die Liste der Runs ist unvollständig. Bitte erneut versuchen.")
        return runs

    def change_run(self):
        self.check_empty()
        beat = self.out_dir / "heartbeat.json"
        if beat.exists() and time.time() - beat.stat().st_mtime < 5:
            print("Bitte das Lua-Skript in DeSmuME anhalten.")
            time.sleep(5.1)
            if beat.exists() and time.time() - beat.stat().st_mtime < 5:
                raise Problem("Lua ist noch aktiv. Für den Wechsel bitte stoppen und erneut versuchen.")
        runs = self.available_runs()
        print("Zugewiesene Runs")
        for i, run in enumerate(runs, 1):
            selected = " (aktuell)" if all(run.get(k) == v for k, v in self.identity.items()) else ""
            phase = "Lobby" if run.get("phase") == "lobby" else "aktiv"
            print(f"{i}. {run['name']} · {run['game']} · {phase}{selected}")
        choice = input("Nummer wählen, Enter bricht ab > ").strip()
        if not choice:
            return
        if not choice.isdecimal() or not 1 <= int(choice) <= len(runs):
            raise Problem("Ungültige Nummer. Auswahl unverändert.")
        target = runs[int(choice)-1]
        if input(f"„{target['name']}“ für dieses Gerät verwenden? JA bestätigen > ").strip().upper() != "JA":
            print("Auswahl unverändert.")
            return
        self.activate(target)
        print("Auswahl gespeichert. Jetzt start_spieler.bat starten und SoulLink.lua in DeSmuME neu laden.")

    def activate(self, target):
        self.check_empty()
        beat = self.out_dir / "heartbeat.json"
        if beat.exists() and time.time() - beat.stat().st_mtime < 5:
            if not read_object(beat).get("message", "").startswith("Lua gestoppt"):
                raise Problem("Bitte zuerst in DeSmuME das Lua-Skript stoppen und fünf Sekunden warten.")
        protected = dpapi(json.dumps(target).encode(), self.context)
        previous = {**self.identity, "game": self.game, "run_name": self.run_name}
        replace_file(self.active_file, b"wechsel")
        try:
            self.check_empty()
            self.select_target(target)
            self.prepare()
            # Only persist a change after the new wrapper and clock work.
            replace_file(self.target_file, protected)
        except Exception:
            self.select_target(previous)
            replace_file(self.active_file, self.binding.encode())
            self.prepare()
            raise
        self.phase, self.last_heartbeat, self.last_file_time, self.last_beat = None, 0, None, {}

    def prepare(self):
        script = self.root / "hgss_encounter_tracker.lua"
        if not script.is_file():
            raise Problem("hgss_encounter_tracker.lua fehlt. Das Spielerpaket bitte vollständig entpacken.")
        # Deliberately whitelist the entire Lua configuration: no token, no
        # network address, no pairing code, no user-provided trainer name.
        config = {**self.identity, "out_dir": self.out_dir.as_posix(), "game": self.game,
                  "binding_file": self.active_file.as_posix(), "binding": self.binding}
        lines = ["SOULLINK_CONFIG = {"]
        lines.extend(f"    {k} = {lua_string(v)}," for k, v in config.items())
        lines.append("    places = {")
        lines.extend(f"        [{k}] = {lua_string(v)}," for k, v in sorted(self.places.items()))
        lines.extend(["    },", "}", f"dofile({lua_string(script.as_posix())})", ""])
        replace_file(self.root / "SoulLink.lua", "\n".join(lines).encode("ascii"))
        replace_file(self.active_file, self.binding.encode())
        self.clock()

    def clock(self):
        with self.clock_guard:
            replace_file(self.out_dir / "clock.txt", str(millis()).encode("ascii"), durable=False)

    def serve_clock(self, stop):
        while not stop.wait(0.020):
            try:
                self.clock()
            except OSError:
                # A non-sharing Lua file handle can briefly block replace on Windows.
                continue

    def post(self, path, body, offset=None):
        factory, host, port = self.server
        connection = factory(host, port, timeout=5)
        headers = {"Content-Type": "application/json"}
        if self.token:
            headers["Authorization"] = "Bearer " + self.token
        if offset is not None:
            headers["X-Clock-Offset-Ms"] = str(offset)
        try:
            connection.request("POST", path, json.dumps(body, allow_nan=False).encode(), headers)
            response = connection.getresponse()
            # http.client never follows redirects. In particular do not pass
            # credentials to a Location header in the host's HTTP response.
            if response.status != 200 and not (path == "/api/pair" and response.status == 201):
                raise Rejected(response.status)
            reply = json.loads(response.read(65537))
            if not isinstance(reply, dict):
                raise ValueError
            return reply
        except (ValueError, UnicodeError):
            raise Problem("Ungültige Serverantwort. Die Warteschlange bleibt erhalten.") from None
        finally:
            connection.close()

    def authenticate(self):
        if self.token:
            return
        if self.session.exists():
            token = dpapi(self.session.read_bytes(), self.context, decrypt=True).decode("ascii")
        else:
            reply = self.post("/api/pair", {"code": self.code, "name": self.name})
            if any(reply.get(k) != v for k, v in self.original.items()):
                raise Problem("Die Serverzuordnung passt nicht zu diesem Spielerpaket.")
            token = reply.get("token")
            if not isinstance(token, str) or not re.fullmatch(r"[!-~]{1,2048}", token):
                raise Problem("Die Kopplung hat keine gültige Anmeldung zurückgegeben.")
            replace_file(self.session, dpapi(token.encode("ascii"), self.context))
        self.token = token

    def send(self, body, offset=None):
        reply = self.post("/api/events", body, offset)
        if (reply.get("ok") is not True or type(reply.get("server_ms")) is not int
                or reply.get("phase") not in ("active", "lobby")):
            raise Problem("Serverbestätigung unvollständig. Ausstehende Ereignisse bleiben gespeichert.")
        return reply

    def notice(self, key, text):
        if self.last_notice.get(key) != text:
            print(text, flush=True)
            self.last_notice[key] = text

    def heartbeat(self):
        path = self.out_dir / "heartbeat.json"
        now = millis()
        try:
            modified = path.stat().st_mtime_ns // 1_000_000
            if abs(now - modified) > 5000:
                raise ValueError
            if modified == self.last_file_time and now - self.last_heartbeat < 1500:
                return
            beat = read_object(path)
            if (beat.get("state") not in ("waiting", "ready", "battle", "warning", "error")
                    or not isinstance(beat.get("message"), str) or type(beat.get("at_ms")) is not int):
                raise ValueError
        except (ValueError, OSError):
            modified = None
            if modified == self.last_file_time and now - self.last_heartbeat < 1500:
                return
            beat = {"at_ms": now, "state": "waiting", "message": "Warte auf DeSmuME und SoulLink.lua"}
        reply = self.send({**beat, **self.identity, "kind": "heartbeat"})
        self.clock_offset = reply["server_ms"] - (now + millis()) // 2
        self.last_heartbeat = now
        self.last_file_time = modified
        self.phase = reply["phase"]
        self.last_beat = beat

    def pending(self):
        valid, unreadable = [], 0
        for path in self.out_dir.glob("*.json"):
            if path.name == "heartbeat.json":
                continue
            try:
                if path.is_symlink():
                    raise ValueError
                event = read_object(path)
                if (any(event.get(k) != v for k, v in self.identity.items())
                        or type(event.get("at_ms")) is not int
                        or event.get("kind") not in ("start", "result", "starter", "faint", "evolution")
                        or not isinstance(event.get("event_id"), str) or not event["event_id"]):
                    raise ValueError
                json.dumps(event, allow_nan=False)
            except (OSError, ValueError):
                unreadable += 1
                continue
            valid.append((event["at_ms"], path, event))
        valid.sort()
        return valid, unreadable

    def sync(self, stop=None):
        self.authenticate()
        self.heartbeat()
        valid, skipped = self.pending()
        failures = 0
        if self.phase == "active":
            for _, path, event in valid:
                if stop is not None and stop.is_set():
                    return False
                try:
                    sidecar = path.with_suffix(".offset")
                    if not sidecar.exists():
                        replace_file(sidecar, str(self.clock_offset).encode("ascii"))
                    # Persist the estimate before sending, even if the first
                    # response gets lost after the host has committed the event.
                    offset = int(sidecar.read_text(encoding="ascii"))
                    reply = self.send(event, offset)
                    if reply["phase"] != "active":
                        self.phase = reply["phase"]
                        break
                    if read_object(path) == event:
                        path.unlink()
                        sidecar.unlink(missing_ok=True)
                        print("Übertragen · " + event["kind"], flush=True)
                except Rejected as exc:
                    if exc.status in (401, 403, 409) or exc.status >= 500:
                        raise
                    failures += 1
                    self.notice(str(path), str(exc))
                except (ValueError, FileNotFoundError):
                    skipped += 1
        self.notice("connection", "Verbunden · " + (
            "Lobby · Auf den gemeinsamen Start warten." if self.phase == "lobby"
            else "Run aktiv · " + self.last_beat["message"]
        ))
        if skipped or failures:
            self.notice("queue", f"Achtung · {skipped+failures} fehlerhafte Dateien bleiben in {self.out_dir}")
        else:
            self.last_notice.pop("queue", None)
        return skipped == failures == 0 and not (self.phase != "active" and valid)

    def acquire(self):
        import msvcrt

        lock = (self.local / "client.lock").open("a+b")
        try:
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            lock.close()
            raise Problem("Dieses Spielerpaket läuft bereits. Bitte das offene Fenster verwenden.") from None
        return lock

    def run(self, once=False, switch=False):
        lock = self.acquire()
        stop = threading.Event()
        try:
            if switch:
                try:
                    self.change_run()
                except (ConnectionError, http.client.HTTPException, TimeoutError, EOFError):
                    raise Problem("Run-Wechsel abgebrochen. Verbindung zum Host und Eingabe prüfen.") from None
                return 0
            self.prepare()
            print(f'{self.run_name} · {self.game}')
            print(f'DeSmuME · Unter Tools > Lua Scripting die Datei "{self.root / "SoulLink.lua"}" starten.')
            print("Dieses Fenster geöffnet lassen. Strg+C beendet die Übertragung.", flush=True)
            clock = threading.Thread(target=self.serve_clock, args=(stop,), daemon=True)
            clock.start()
            retry = 1
            while True:
                try:
                    success = self.sync()
                    if once:
                        return 0 if success else 1
                    retry = 1
                    time.sleep(0.20)
                except (Problem, OSError, http.client.HTTPException) as exc:
                    if isinstance(exc, Problem):
                        message = str(exc)
                    elif isinstance(exc, OSError) and exc.filename:
                        message = "Dateizugriff fehlgeschlagen. Ordner und freien Speicher prüfen."
                    else:
                        message = "Host nicht erreichbar. Privates Netz und Host prüfen."
                    self.notice("connection", message + " Offene Ereignisse bleiben lokal gespeichert.")
                    self.last_heartbeat = 0
                    if once:
                        return 1
                    time.sleep(retry)
                    retry = min(8, retry*2)
        finally:
            stop.set()
            lock.close()


def main():
    parser = argparse.ArgumentParser(description="Soul Link · Ereignisse privat an den Host übermitteln.")
    parser.add_argument("--profile", default=Path(__file__).with_name("profile.json"), type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--once", action="store_true", help="Einmal synchronisieren und beenden")
    mode.add_argument("--wechsel", action="store_true", help="Einen zugewiesenen Run auswählen")
    options = parser.parse_args()
    if os.name != "nt":
        raise Problem("Bitte in Windows starten. Die Anmeldung verwendet das Windows-Konto.")
    return Tracker(options.profile).run(options.once, options.wechsel)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\nÜbertragung beendet. Offene Ereignisse werden beim nächsten Start gesendet.")
    except Problem as exc:
        print(str(exc))
        sys.exit(1)
    except OSError:
        print("Dateizugriff fehlgeschlagen. Spielerpaket vollständig in einen beschreibbaren Ordner entpacken.")
        sys.exit(1)

"""Soul Link Windows desktop client. No host configuration or credentials in the executable."""
from __future__ import annotations

from contextlib import redirect_stdout
from dataclasses import dataclass
import http.client
from pathlib import Path
import queue
import sys
import threading
import time
import tkinter as tk
from tkinter import messagebox, ttk

if __package__:
    from .tracker import Problem, Rejected, Tracker, read_object
else:
    from tracker import Problem, Rejected, Tracker, read_object


PAPER = "#f4f6f0"
DARK = "#203334"
DUSK = "#516761"
LINE = "#d9e1d7"
LIME = "#d9ec8d"
GREEN = "#336447"
WARN = "#835113"
RED = "#9c3935"
WHITE = "#ffffff"


def failure_text(error):
    if isinstance(error, Problem):
        return str(error)
    if isinstance(error, OSError) and error.filename:
        return "Der Ordner ist nicht beschreibbar. Speicherplatz und Schreibrechte prüfen."
    if isinstance(error, (http.client.HTTPException, OSError)):
        return "Der Host ist nicht erreichbar. Die Verbindung wird automatisch erneut versucht."
    return "Das Spielerpaket konnte nicht gelesen werden. Bitte vollständig entpacken."


@dataclass(frozen=True)
class Status:
    username: str
    run: str
    game: str
    paired: bool
    connected: bool | None
    phase: str
    count: int
    lua: str
    message: str
    error: str
    invalid: bool

    def guidance(self):
        if self.error:
            return "Verbindung prüfen", self.error, RED
        if self.invalid:
            return "Ereignis zurückgehalten", "Eine Datei konnte nicht bestätigt werden. Bitte das Spielerpaket behalten und den Host um Prüfung bitten.", RED
        if self.connected is None:
            return "Verbindung wird aufgebaut", "Dein persönliches Spielerpaket wird geprüft.", DUSK
        if self.lua in ("error", "warning"):
            return "DeSmuME prüfen", self.message, RED
        if self.lua == "missing":
            return "SoulLink.lua in DeSmuME öffnen", "Pfad unten kopieren. In DeSmuME unter Tools › Lua Scripting › New Lua Script Window einfügen und starten.", DARK
        if self.lua == "waiting":
            return "Spielstand laden", self.message, WARN
        if self.phase == "lobby":
            return "Auf den gemeinsamen Start warten", "Im Dashboard bereit melden. Den Starter erst nach dem Start des Runs wählen.", WARN
        if self.lua == "battle":
            return "Kampf erkannt", self.message + ". Die Fangentscheidung steht im Dashboard.", GREEN
        return "Alles bereit", "Dieses Fenster und das Lua-Skript beim Spielen geöffnet lassen. Die Ereignisse werden automatisch übertragen.", GREEN


class Connection:
    """One thread owns the device token, network requests and run changes."""

    def __init__(self, path):
        self.path = path
        self.commands = queue.Queue()
        self.updates = queue.Queue()
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self.worker, daemon=True)
        self.previous = None

    def report(self, tracker, online, error="", invalid=False):
        lua, message = "missing", ""
        try:
            path = tracker.out_dir / "heartbeat.json"
            if abs(time.time() - path.stat().st_mtime) < 5:
                beat = read_object(path)
                if (isinstance(beat.get("state"), str) and isinstance(beat.get("message"), str)
                        and not beat["message"].startswith("Lua gestoppt")):
                    lua, message = beat.get("state", "waiting"), beat["message"]
        except (ValueError, OSError):
            pass
        count = sum(p.name != "heartbeat.json" for p in tracker.out_dir.glob("*.json"))
        status = Status(tracker.username, tracker.run_name, tracker.game, bool(tracker.token), online,
                        tracker.phase, count, lua, message, error, invalid)
        if self.previous != status:
            self.updates.put(("status", status))
            self.previous = status

    def worker(self):
        try:
            tracker = Tracker(self.path)
            with tracker.acquire():
                tracker.prepare()
                self.report(tracker, None)
                clock = threading.Thread(target=tracker.serve_clock, args=(self.stop,), daemon=True)
                clock.start()
                try:
                    self.loop(tracker)
                finally:
                    self.stop.set()
                    clock.join(timeout=1)
        except Exception as error:
            self.updates.put(("fatal", failure_text(error)))
        finally:
            self.updates.put(("done", None))

    def loop(self, tracker):
        delay, command, argument = 1, None, None
        while not self.stop.is_set():
            if command == "retry":
                self.previous = None
            if command in ("runs", "switch"):
                try:
                    if command == "runs":
                        self.updates.put(("runs", tracker.available_runs()))
                    else:
                        tracker.activate(argument)
                        self.updates.put(("changed", None))
                except Exception as error:
                    self.updates.put(("action-error", failure_text(error)))
            if command:
                tracker.last_heartbeat = 0
            try:
                success = tracker.sync(self.stop)
                self.report(tracker, True, invalid=not success and tracker.phase == "active")
                wait, delay = (0.25 if success or tracker.phase == "lobby" else 2), 1
            except Exception as error:
                if isinstance(error, Rejected) and error.status in (401, 403):
                    tracker.token = None
                self.report(tracker, False, failure_text(error))
                tracker.last_heartbeat = 0
                wait, delay = delay, min(8, delay*2)
            try:
                command, argument = self.commands.get(timeout=wait)
            except queue.Empty:
                command, argument = None, None


def label(parent, text="", *, size=10, bold=False, color=DARK, bg=None, **options):
    return tk.Label(parent, text=text, fg=color, bg=bg or parent["bg"], anchor="w",
                    font=("Segoe UI", -size, "bold" if bold else "normal"),
                    padx=0, pady=0, borderwidth=0, **options)


def button(parent, text, command, *, primary=False):
    return tk.Button(parent, text=text, command=command, font=("Segoe UI", -14, "bold"),
                     bg=LIME if primary else "#e5ebe3", fg=DARK, activebackground="#cadd9e",
                     activeforeground=DARK, disabledforeground="#7d897f", relief="flat",
                     overrelief="flat", padx=13, pady=7, borderwidth=0, cursor="hand2",
                     highlightthickness=0)


class Window:
    def __init__(self, root, profile):
        self.root, self.profile = root, profile
        self.connection = Connection(profile)
        self.closing, self.last_status = False, None
        root.title("Soul Link  ·  Spieler")
        root.configure(bg=PAPER)
        root.resizable(False, False)
        root.protocol("WM_DELETE_WINDOW", self.close)
        top = tk.Frame(root, bg=DARK, padx=22, pady=16)
        top.pack(fill="x")
        logo = tk.Canvas(top, width=36, height=36, bg=LIME, highlightthickness=0)
        logo.pack(side="left", padx=(0, 12))
        for x, y in ((7, 14), (15, 7)):
            logo.create_rectangle(x, y, x+13, y+13, width=3, outline=DARK)
        label(top, "Soul Link", size=22, bold=True, color=WHITE).pack(side="left")
        self.indicator = label(top, "Verbinden …", color=LIME, size=14, bold=True)
        self.indicator.pack(side="right")
        body = tk.Frame(root, bg=PAPER, padx=22, pady=18)
        body.pack(fill="both", expand=True)
        body.grid_columnconfigure(0, minsize=514, weight=1)
        self.run = label(body, "Spielerprofil", size=22, bold=True, wraplength=505, justify="left")
        self.run.grid(row=0, column=0, sticky="ew")
        self.account = label(body, "Konto wird geladen …", size=14, color=DUSK)
        self.account.grid(row=1, column=0, sticky="ew", pady=(3, 14))
        panel = tk.Frame(body, bg=WHITE, padx=15, pady=6, highlightbackground=LINE, highlightthickness=1)
        panel.grid(row=2, column=0, sticky="ew")
        panel.grid_columnconfigure(1, weight=1)
        self.items = {}
        for idx, key in enumerate(("Gerät", "Run", "DeSmuME", "Warteschlange")):
            label(panel, key, size=14, color=DUSK).grid(row=idx, column=0, sticky="w", pady=6)
            item = label(panel, "…", size=14, bold=True, wraplength=345, justify="right")
            item.grid(row=idx, column=1, sticky="e")
            self.items[key] = item
        self.heading = label(body, "Verbindung wird aufgebaut", size=18, bold=True)
        self.heading.grid(row=3, column=0, sticky="ew", pady=(17, 4))
        self.hint = label(body, "", size=14, color=DUSK, wraplength=509, justify="left", height=3)
        self.hint.grid(row=4, column=0, sticky="ew")
        path = tk.Frame(body, bg=PAPER)
        path.grid(row=5, column=0, sticky="ew", pady=(9, 17))
        filename = tk.StringVar(value=str(profile.with_name("SoulLink.lua")))
        self.filename = filename
        self.copy = button(path, "Pfad kopieren", self.copy_path, primary=True)
        self.copy.pack(side="right", padx=(8, 0))
        self.copy.config(state="disabled")
        entry = tk.Entry(path, state="readonly", textvariable=filename, font=("Segoe UI", -13),
                         bg=WHITE, readonlybackground=WHITE, fg=DARK, relief="flat",
                         highlightbackground=LINE, highlightthickness=1)
        entry.pack(side="left", fill="both", expand=True, ipady=6)
        root.after_idle(lambda: entry.xview_moveto(1))
        footer = tk.Frame(body, bg=PAPER)
        footer.grid(row=6, column=0, sticky="ew")
        self.reconnect = button(footer, "Neu verbinden", self.retry)
        self.reconnect.pack(side="left")
        self.switch = button(footer, "Run wechseln", self.runs)
        self.switch.pack(side="left", padx=8)
        self.switch.config(state="disabled")
        button(footer, "Schließen", self.close).pack(side="right")
        self.connection.thread.start()
        self.root.after(70, self.poll)

    def update(self, info):
        self.last_status = info
        self.indicator.config(text={True:"●  Verbunden", False:"●  Getrennt", None:"Verbinden …"}[info.connected],
                              fg="#ffb3a7" if info.connected is False else LIME)
        self.run.config(text=info.run)
        self.account.config(text=f"Konto  {info.username}    ·    {info.game}")
        self.items["Gerät"].config(text="Gekoppelt" if info.paired else "Nicht gekoppelt",
                                   fg=GREEN if info.paired else WARN)
        self.items["Run"].config(text={"active":"Aktiv", "lobby":"Lobby"}.get(info.phase, "Wird geprüft")
                                 if info.connected else "Unbekannt")
        state = {"ready":"Lua aktiv", "missing":"Lua nicht aktiv", "waiting":"Wartet auf Spiel",
                 "battle":"Kampf erkannt", "error":"Fehler", "warning":"Prüfung nötig"}.get(info.lua, "Prüfen")
        if info.lua == "ready" and "Team " in info.message:
            state += "  ·  Team " + info.message.split("Team ", 1)[1]
        self.items["DeSmuME"].config(text=state, fg=GREEN if info.lua in ("ready", "battle") else WARN)
        self.items["Warteschlange"].config(text=f"{info.count} offen" if info.count else "Leer",
                                          fg=WARN if info.count else DARK)
        heading, hint, color = info.guidance()
        self.heading.config(text=heading, fg=color)
        self.hint.config(text=hint)
        self.copy.config(state="normal")
        self.switch.config(state="normal" if info.paired else "disabled")
        self.reconnect.config(state="normal", text="Neu verbinden")

    def copy_path(self):
        self.root.clipboard_clear()
        self.root.clipboard_append(self.filename.get())
        self.copy.config(text="Kopiert ✓")
        self.root.after(1800, lambda: self.copy.config(text="Pfad kopieren"))

    def retry(self):
        self.reconnect.config(text="Verbinde …", state="disabled")
        self.connection.commands.put(("retry", None))

    def runs(self):
        self.switch.config(state="disabled")
        self.connection.commands.put(("runs", None))

    def choose(self, runs):
        self.switch.config(state="normal")
        popup = tk.Toplevel(self.root, bg=PAPER)
        popup.withdraw()
        popup.title("Run wechseln")
        popup.transient(self.root)
        popup.resizable(False, False)
        panel = tk.Frame(popup, bg=PAPER, padx=20, pady=20)
        panel.pack(fill="both")
        label(panel, "Zugewiesenen Run wählen", size=18, bold=True).pack(anchor="w")
        label(panel, "Zuerst das Lua-Skript in DeSmuME stoppen. Offene Ereignisse müssen übertragen sein.",
              size=14, color=DUSK, wraplength=415, justify="left").pack(anchor="w", pady=10)
        values = [f"{r['name']}  ·  {r['game']}  ·  " + ("Lobby" if r["phase"] == "lobby" else "aktiv")
                  for r in runs]
        choice = ttk.Combobox(panel, values=values, width=53, state="readonly", font=("Segoe UI", -14))
        choice.pack(fill="x", ipady=5)
        choice.current(0)

        def confirm():
            target = runs[choice.current()]
            if messagebox.askyesno("Run bestätigen", f"„{target['name']}“ für dieses Gerät verwenden?",
                                   parent=popup):
                popup.destroy()
                self.connection.commands.put(("switch", target))

        actions = tk.Frame(panel, bg=PAPER)
        actions.pack(fill="x", pady=(17, 0))
        button(actions, "Wechseln", confirm, primary=True).pack(side="right")
        button(actions, "Abbrechen", popup.destroy).pack(side="left")
        popup.geometry(f"+{self.root.winfo_x()+28}+{self.root.winfo_y()+90}")
        popup.deiconify()
        popup.grab_set()

    def poll(self):
        while not self.connection.updates.empty():
            kind, value = self.connection.updates.get_nowait()
            if kind == "done":
                self.root.destroy()
                return
            if self.closing:
                continue
            if kind == "status":
                self.update(value)
            elif kind in ("fatal", "action-error"):
                messagebox.showerror("Soul Link", value, parent=self.root)
                self.switch.config(state="normal")
            elif kind == "runs":
                self.choose(value)
            elif kind == "changed":
                messagebox.showinfo("Run gewechselt", "Der neue Run ist ausgewählt. Jetzt SoulLink.lua in DeSmuME neu laden.", parent=self.root)
        self.root.after(100, self.poll)

    def close(self):
        if self.closing:
            return
        if self.last_status and self.last_status.count:
            if not messagebox.askyesno("Offene Übertragung",
                    "Offene Ereignisse bleiben für den nächsten Start gespeichert. Soul Link jetzt schließen?",
                    parent=self.root):
                return
        self.closing = True
        self.indicator.config(text="Wird beendet …")
        self.connection.stop.set()
        self.connection.commands.put(("stop", None))


def main():
    location = Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent
    profile = location / "profile.json"
    if "--profile" in sys.argv:
        try:
            profile = Path(sys.argv[sys.argv.index("--profile")+1]).resolve()
        except IndexError:
            return 1
    if "--once" in sys.argv:
        try:
            with redirect_stdout(None):
                return Tracker(profile).run(once=True)
        except Exception:
            return 1
    root = tk.Tk()
    Window(root, profile)
    root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())

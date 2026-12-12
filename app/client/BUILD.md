# Windows-Client bauen und prüfen

## Für Spieler

Die persönliche ZIP-Datei aus dem Dashboard vollständig entpacken und **SoulLink.exe** doppelklicken. Das Paket enthält die Python-Laufzeit. Für die Spieler ist keine Installation von Python oder PyInstaller erforderlich. Der Client braucht die beigepackten Dateien `profile.json` und `hgss_encounter_tracker.lua` im gleichen Ordner. Der [Ablauf in DeSmuME](../emulator/EMULATOR.md) erklärt Kopplung, Spielstart und Run-Wechsel.

Das persönliche Spielerpaket vertraulich behandeln. Das lokale Programm ist nicht digital signiert. Bei einer Windows-Warnung zuerst Quelle und SHA-256 der EXE mit dem Host abgleichen. Bitte keine Schutzfunktionen abschalten.

## Für den Host

Die neutrale EXE liegt im Projekt unter `app/client/dist/SoulLink.exe`. Die Datei ist ein lokal erzeugtes Buildprodukt. Auf dem Host an diesen Ort kopieren, wenn die Spieler das Paket ohne Python erhalten sollen. FastAPI fügt bei jeder persönlichen Paketerstellung eine eigene `profile.json`, das Lua-Skript und die Starthilfe hinzu. Den eigenen Ordner `lokal`, die Geräteanmeldung und die Spielstände niemals mit der EXE verteilen.

Das Python-Programm erzeugt die EXE mit dem Windows-Bootloader von [PyInstaller 6.15.0](https://pyinstaller.org/en/v6.15.0/usage.html). Eingaben sind ausschließlich die Dateien `desktop.py` und `tracker.py`, ein im Buildskript gezeichnetes Symbol und die benötigten Laufzeitbibliotheken. Der Build erfolgt in einem temporären Verzeichnis. Das Skript kontrolliert vor dem Bereitstellen die Archiveinträge auf Geräteanmeldungen, Profile, Datenbanken, Skripte und Spieldateien.

## Erneut bauen

Aus dem Verzeichnis `lua-restart` unter Windows x64 mit CPython 3.12 einschließlich Tk/Tcl ausführen. Für dieses Build wurde Python 3.12.0 mit Tk 8.6 verwendet. Der Build selbst benötigt weder laufendes Dashboard noch Emulator, Konten oder Spieldateien.

```powershell
py -3.12 -m venv .venv-client
.\.venv-client\Scripts\python.exe -m pip install PyInstaller==6.15.0 pyinstaller-hooks-contrib==2025.8 setuptools==80.9.0
.\.venv-client\Scripts\python.exe app/client/build_windows.py
Get-FileHash -Algorithm SHA256 app/client/dist/SoulLink.exe
```

Der Befehl erzeugt eine einzelne grafische EXE. Sie findet das Spielerprofil über den [Pfad der gestarteten Datei](https://pyinstaller.org/en/v6.15.0/runtime-information.html). Ein erneuter Build kann durch Zeitstempel und andere Bibliotheksversionen einen abweichenden Hash erhalten.

## Tests mit isolierten Daten

```powershell
.\.venv-client\Scripts\python.exe -m pip install -r app/requirements.txt lupa==2.8
.\.venv-client\Scripts\python.exe -m pytest app/tests/integration/test_windows_exe.py app/tests/integration/test_desktop.py app/tests/integration/test_client.py app/tests/integration/test_emulator.py app/tests/integration/test_packaged_lua.py -q
```

- `test_windows_exe.py` prüft das lokal gebaute Archiv und startet eine isolierte Kopie der EXE ohne Python-Suchpfad. Ein lokaler Testserver bestätigt die einmalige Kopplung und ein fiktives Ereignis. Eine zweite Ausführung verwendet dieselbe geschützte Anmeldung.
- `test_desktop.py` prüft die Anzeigetexte, den Netzwerkprozess der grafischen App und das kontrollierte Beenden. Es bedient keine fremden Fenster.
- Die übrigen Tests prüfen Protokoll, Lua-Skript und einen kompletten Durchlauf mit zwei Spielerpaketen, einer temporären FastAPI-Instanz, SQLite und simuliertem Spielspeicher. Enthält das vom Server erstellte Gastpaket die EXE, sendet genau diese Datei das Fangergebnis an den Host.
- Für isolierte Tests führt `SoulLink.exe --once` einen Synchronisationsdurchlauf ohne GUI aus. Rückgabewert 0 bedeutet Erfolg. Rückgabewert 1 bedeutet fehlende Voraussetzungen oder eine nicht abgeschlossene Übertragung. Der Aufruf kann einen Einmalcode einlösen. Dafür ausschließlich eigene Testprofile verwenden.

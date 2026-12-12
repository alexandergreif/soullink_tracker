# Soul Link Tracker

Für den gemeinsamen Spielstart zuerst die [deutsche Startanleitung](../START.md) öffnen. Sie erklärt die Windows-Installation, Konten, Lobby, Kopplung, Regeln und Wiederaufnahme.

Die automatische Erfassung ist für deutsches SoulSilver **IPGD, Revision 0** freigegeben. HeartGold und andere Ausgaben können im Dashboard manuell geführt werden. Der Host betreibt eine gemeinsame Datenbank für Runs mit zwei oder drei Spielern.

## Aufbau

| Bestandteil | Aufgabe |
| --- | --- |
| [run_dashboard.py](run_dashboard.py) | Startet die Zentrale standardmäßig am lokalen Rechner auf Port 8765. |
| [src/main.py](src/main.py) und [src/services](src/services) | FastAPI prüft Konten und Geräte, ordnet Ereignisse zu und berechnet aus dem zeitlichen Verlauf Versuche, Sperren und Links. SQLite speichert den Zustand unter `app/data/dashboard.sqlite3`. |
| [web](web) | Deutsche Browseroberfläche mit Lobby, Live-Anzeige, Karte, Verlauf, Konten und Administration. |
| [client](client) und [emulator](emulator) | Das persönliche Spielerpaket verbindet DeSmuME mit dem Host. Lua liest die Spielereignisse. Der Windows-Client sendet sie und hält unbestätigte Meldungen lokal vor. |

## Weiterführende Anleitungen

- [DeSmuME und Lua verbinden](emulator/EMULATOR.md)
- [Windows-Client bauen und prüfen](client/BUILD.md)
- [Familienzuordnung und Evoli-Ausnahme](../FAMILIEN.md)
- [HTTPS-Betrieb, Datensicherung und Wiederherstellung](../BETRIEB.md)
- [Abnahme, Testbelege und offene Grenzen](../ABNAHME.md)

## Lokale Prüfung

Nach `install.bat` aus dem übergeordneten Ordner `lua-restart` in PowerShell ausführen.

```powershell
.\.venv\Scripts\python.exe -m pytest -q app/tests/unit app/tests/contract
```

Dieser Lauf prüft Modelle, Regeln und Schnittstellen. Die [Emulatoranleitung](emulator/EMULATOR.md) und die [Build-Anleitung](client/BUILD.md) beschreiben zusätzliche Voraussetzungen für die Integrationstests. Für Probeläufe eine separate Datenbank und isolierte Spielstandkopien verwenden.

# Dashboard, Karte und lokale Run-Verwaltung

> Historischer Plan vom 23. Oktober 2026. Die damalige lokale Lobby wurde inzwischen um Konten, eine Windows-Anwendung und die automatische Erfassung erweitert. Die geltenden Regeln und der aktuelle Ablauf stehen in [START.md](../../START.md). Die Ergebnisse sind in [ABNAHME.md](../../ABNAHME.md) dokumentiert.

## Autorisierter Umfang

Die interaktiven Entwürfe für Dashboard, Karte, Lobby, Run-Erstellung und Administration sind bestätigt. Die Umsetzung erfolgt im bestehenden Lua-Neustart. Die Live-Zentrale ist die Ausgangsrichtung. Tailscale, echte Einladungen, Remote-Beitritt und automatische Lua-Übertragung folgen separat.

Die Oberfläche wird als lokale FastAPI-/SQLite-Anwendung mit Vanilla JavaScript umgesetzt. Neue Runs beginnen leer. Der Host verwaltet Spieler und Bereitschaft lokal. Die Oberfläche behauptet keine verbundenen Remote-Spieler. Manuelle Begegnungen ermöglichen die Nutzung und Prüfung der Karte bis zur späteren Lua-Anbindung.

## Ablauf

1. Vertragstests für Run-Erstellung, persistierte Änderungen, Spielergrenzen, Bereitschaft/Start, manuelle Begegnungen und Korrekturen schreiben und rot ausführen.
2. SQLite-Speicherung und lokale API implementieren. Bestehende Lua-/Encounter-Modelle unverändert lassen.
3. Bestätigte Oberfläche anbinden, inklusive Leerzuständen, Fehlern, Tastaturbedienung und schmalen Bildschirmgrößen.
4. Bestehende Modelltests, neue API-Tests und verfügbare Browserprüfung ausführen. Startanleitung und tatsächliche Grenzen dokumentieren.

## Bewusste Abweichungen von der bisherigen Constitution

Die Oberfläche hat in dieser Etappe Vorrang vor einer erneuten Emulatorprüfung. Der Umfang schließt Vertragstests ein. Lua wird in dieser Etappe nicht verändert. Die Prüfung eines gemeinsamen Netzwerkspiels folgt separat.

## Lokaler Betriebsrahmen

- Start ausschließlich auf Loopback ohne öffentliche Bereitstellung oder Tailscale-Freigabe.
- API prüft zulässige Hostnamen und fremde Browser-Origins.
- SQLite-Transaktionen schützen Kapazitäts- und Startbedingungen.
- Die lokale Oberfläche gehört dem Host. Remote-Authentifizierung und Einladungstoken sind bewusst noch nicht implementiert.
- Klassische Johto-Karte aus dem Entwurf. Zusätzliche HG/SS-Gebiete bleiben offen und werden in der UI kenntlich gemacht.

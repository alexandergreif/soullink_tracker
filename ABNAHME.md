# Lokale Abnahme am 12. Dezember 2026

**Ergebnis.** Auf dem geprüften Windows-PC erreichten echte Kämpfe aus der deutschen SoulSilver-Ausgabe über DeSmuME, Lua und das heruntergeladene Windows-Programm die gemeinsame SQLite-Datenbank und die laufende Browseransicht. Die Spielregeln, Konten und gemeinsamen Abläufe für zwei und drei Spieler wurden zusätzlich mit isolierten Tests geprüft. Der [Spielstart](START.md) beschreibt den Ablauf.

## Am Emulator beobachtet

Getestet wurde DeSmuME X432R x64 mit Lua 5.1 und **SoulSilver IPGD, Revision 0**. Die verwendeten Dateien stammen aus dem lokalen Bestand. Das Emulatorlabor hat eine separate Konfiguration, ROM- und Spielstandkopie. Der Tracker liest den Spielspeicher. Für Wegstrecken kamen zusätzlich im Labor simulierte Tasten des DS-Controllers zum Einsatz. Im Kampf wurden die üblichen Menüs und der Touchscreen bedient. Die Eingabehilfe gehört nicht zum Spielerpaket. Es gab keine Schreibzugriffe des Trackers auf Spielcode, Begegnungstabellen, Zufallszustand oder Spielstände.

### Erste Aufzeichnung und spätere Übertragung

- Die ROM der Laborkopie, die lokale K.-o.-Testkopie und deren lokale Quelle hatten identische SHA-256-Prüfsummen. Das belegt die Gleichheit dieser drei Dateien. Daraus lässt sich keine unveränderte Handelsversion oder ein bestimmter Randomizer-Seed ableiten.
- In der vorhandenen ROM stehen nachts auf Route 29 acht reguläre Grasplätze für Bisasam und vier für Hunduster. Diese Einträge sind keine gleichgewichtete Wahrscheinlichkeitsangabe. Bisasam war bereits in den Spieldaten enthalten.
- Lua beobachtete 21 Bisasam, anschließend Hunduster auf Level 2. Die 22 Kämpfe hatten unterschiedliche Pokémon-IDs und passende Ergebnisse. Beim ersten Bisasam auf Level 3 gelang der Fang nach dem zweiten Ball. Das Team wuchs von zwei auf drei. Die anderen 21 Kämpfe endeten mit Flucht.
- Für die Wiedergabe im separaten Test-Run wurden nur die Testkennungen von Run und Platz übernommen. Die EXE übertrug 44 unveränderte Meldungen zweimal. SQLite enthielt weiterhin 44 Fakten und der Browser 22 Kämpfe. Nur der erste gültige Kampf beanspruchte die Landchance. Das spätere Hunduster erzeugte hier keine weitere Sperre.

### Zweiter Durchlauf mit Live-Verbindung

Für diesen Test entstand ein eigener leerer Run mit einem verbundenen Spieler und einem zweiten Platz ohne verbundenes Gerät. Die Testkopie wurde mit ihrem vorhandenen Team fortgesetzt. Frühere Fänge wurden nicht nachträglich als Starter eingesetzt. Die tatsächlich im Dashboard geladene ZIP enthielt die EXE, das Lua-Skript, das persönliche Profil und eine Starthilfe.

| Schritt | Beobachtung |
| --- | --- |
| Route 29, Karte 33 | Beim ersten wilden Hunduster, weiblich, Level 2, zeigte die Live-Zentrale bereits vor der Auswahl im Kampfmenü „Jetzt fangen“ und „Versuch 1 · verbindlich“. |
| Flucht als Fehlertest | Der Link ging für beide Plätze verloren. Ein weiteres Bisasam auf demselben Weg wurde erfasst, verbrauchte keinen zweiten Versuch und sperrte keine neue Familie. |
| Ortswechsel | Rosalia City wurde auf Karte 67 erkannt, der Markt auf Karte 68. Nach dem Einkauf ging es auf Route 30, Karte 34. |
| Erster Landkampf auf Route 30 | Shnebedeck, männlich, Level 3. Nach drei erfolglosen Würfen wurde der Kampf manuell weitergespielt und der Fang gelang. Der Pokédex zeigte den neuen Eintrag. |
| Fang und Wartezustand | Das Team wuchs von drei auf vier. Lua meldete Fang, die EXE bestätigte eine leere Warteschlange. SQLite enthielt drei Kampfbeginne und drei Ergebnisse. Für Route 30 zählten ein Versuch beim Fänger und null beim anderen Platz. Der Link blieb offen, bis alle gefangen haben. |
| Wiederaufnahme | Der Test-Run wurde per SQLite-Backup im getrennten Labor fortgeführt. Nach dem Neustart blieben sechs Meldungen und die Linkzustände erhalten. Der Client verband sich mit seiner bisherigen Gerätekopplung. |

Die zunächst im Hintergrund beobachtete Browseransicht wurde während des Hunduster-Kampfs zusätzlich in einer sichtbaren, angemeldeten Chrome-Testsitzung auf demselben lokalen Host geöffnet. Das Labor verwendet ausschließlich eigene Testkonten. Der später ergänzte Schutz bei der Ausgabe von Konten und Links wurde in eigenen, frisch gestarteten Instanzen geprüft.

## Reproduzierbare Prüfungen

**283 Tests bestanden** unter Windows mit Python 3.12. Keine Fehler oder übersprungenen Tests im abschließenden Lauf. Hinzu kommen eigenständige Browser-, Desktop- und Liveprüfungen. Der [Windows-Build](app/client/BUILD.md) ist lokal erstellt und unsigniert. Das persönliche ZIP bekommen Spieler über ihr eigenes Konto.

| Prüfung | Umfang und Grenze |
| --- | --- |
| Regeln | 493 Arten, 247 Familien, alle 246 Entwicklungskanten im separaten [Datenabgleich](FAMILIEN.md). Verzweigungen, Babyformen, Evoli, Kollisionen, drei Versuche, verlorene Chancen, Fischen, Surfen, Starter, Link-Tod und Korrekturen. |
| Reihenfolge | Gleichzeitig eingereichte Meldungen, verspätete Anfänge, Ergebnis vor Beginn, Wiederholungen und Neustart. Bei exakt gleicher Millisekunde entscheidet die stabile Begegnungs-ID. Eine früher begonnene zulässige Begegnung kann eine vorläufige Anzeige korrigieren. |
| Lua und Mehrspieler | Lua 5.1 mit nachgebildetem Spielspeicher und zwei persönlichen ZIPs. Geprüft wurden unter anderem Starter, gleiche Pokémon-ID bei zwei Spielern, Fang, Evoli-Entwicklung, Tod und Run-Wechsel. Frühere lokale Speicheraufnahmen und Diagnoseprotokolle sind [separat ausgewertet](app/emulator/EMULATOR.md). |
| Ausfall | Zwei echte Hostprozesse nacheinander, vier EXE-Starts ohne Python im Suchpfad. Das simulierte Ergebnis blieb bei gestopptem Server bytegleich erhalten. Danach wurden Ergebnis und wiederholter Beginn einmalig gewertet. SQLite-Integrität und Fremdschlüssel ohne Befund. |
| Bedienung unter Windows | Echte ZIP entpackt, sichtbares Fenster, erste Kopplung, Status, bestätigter Wechsel zur zweiten Lobby und normales Schließen. Separater Test der geschützten Anmeldung über Windows-DPAPI. |
| Administration | Drei getrennte Chrome-Kontexte mit simulierten Spielereignissen. Rollen, Zuweisung, Bereitschaft, Live-Update, Karte, Link-Tod, Nachtrag, Storno, Evoli-Konflikt, Gerätestatus, Passwortwechsel, Sperren, Widerruf, Abmelden und Zugriffsprotokoll. Bei veralteter Vorschau verhinderte HTTP 409 das Überschreiben neuer Ereignisse. |
| Anmeldeschutz | 14 Authentifizierungs- und Grenztests als Teil der Gesamtsuite. Zehn gleichzeitige Kontoanfragen ergaben sechs Erfolge und vier Ablehnungen. Browserprüfung von HTTP 429 bei Link- und Kontolimit, einmaliger Verwendung und normaler Anmeldung ohne Link. Die Zwischenablage wurde dabei nachgebildet. |
| Darstellung | Aufnahmen mit 360, 390, 1024, 1366 und 1440 Pixeln Breite ohne seitlichen Überlauf. Separate Tests ab 320 Pixeln mit langen Namen und Meldungen. |
| Altdaten | Die Migration wurde mit einer nachgebildeten älteren Dashboard-Datenbank geprüft. Das ursprüngliche JSON bleibt vor der ersten Änderung erhalten und wird bei der Änderung in `pre_rules_runs` gesichert. Mangels historischer Methodenangabe beginnt die Übernahme als Landbegegnung. Fehlerhafte Zuordnungen im Verlauf berichtigen. |

### Wiederholen

Im Projektordner eine eigene Testumgebung verwenden. Für den vollen Umfang die [Windows-EXE bauen](app/client/BUILD.md), Chrome installieren und die folgenden Befehle mit dem Python dieser Umgebung ausführen.

```powershell
python -m pip install -r app/requirements.txt lupa==2.8 playwright
python -m pytest -q -ra
python -X utf8 app/tests/browser_check.py
python -X utf8 app/tests/desktop_check.py
```

Der Desktop-Test öffnet ein sichtbares Fenster. Nach dem Anzeigen der Verbindung über **Schließen** beenden. `python -X utf8 app/tests/live_check.py` dient der manuellen Prüfung mit einer eigenen, isolierten DeSmuME-Kopie. Das erzeugte Skript laden, den ersten gültigen Kampf bis zur Dashboardmeldung offen lassen, anschließend beenden und nach der Übertragung Lua und Client schließen. Das Testprogramm prüft den ersten Kampf. Die weitere Route wurde im selben Test zusätzlich manuell beobachtet. `replay_route29.py` benötigt die private Aufzeichnung unter `nachweise/route29.json`. Sie ist kein Teil des Git-Projekts.

## Grenzen

- Nur **IPGD Revision 0** ist automatisch freigegeben. Keine reale HeartGold- oder US-Abnahme. Ein unveränderter ROM-Kopf allein garantiert keine kompatible Speicherstruktur. Die geprüfte Zuordnung enthält 137 Kartennummern und 90 auswählbare Orte. Für unbekannte oder mehrdeutige Zustände gilt die Warnung des Clients.
- Angeln, Starter und Team-K. o. wurden mit früheren Aufnahmen und Tests abgeglichen. Der Surffall und die Evoli-Entwicklung wurden mit nachgebildetem Spielspeicher geprüft. Es gab keinen vollständigen gemeinsamen Durchlauf auf zwei oder drei getrennten physischen PCs.
- Der Tracker verhindert keine Eingaben im Spiel. Er kann Entwicklungen erst nach Sichtbarkeit der Form im Team einer früher erfassten Pokémon-ID zuordnen. Inaktive Skripte, unklare IDs und zurückgeladene Spielstände können eine Hostkorrektur erfordern. Unbestätigte Daten und Differenzen der Rechneruhren begrenzen die Genauigkeit bei nahezu gleichzeitigem Kampfbeginn.
- Liveprüfungen liefen auf Loopback. Keine Prüfung im Internet oder über ein entferntes Netz, keine Änderung an einem VPS. Die [Betriebsanleitung](BETRIEB.md) ist eine Vorbereitung.
- Die lokalen Nachweise und Kopien enthalten private Daten und gehören nicht in die Versionsverwaltung.

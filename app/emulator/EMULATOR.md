# Automatische Erfassung in DeSmuME

## So startet jeder Spieler

1. Im Dashboard mit dem eigenen Konto anmelden und das eigene Spielerpaket laden. Die ZIP-Datei vollständig in einen beschreibbaren Ordner entpacken. Das Paket enthält einen persönlichen Einmalcode für die erste Anmeldung. Bitte weder Paket noch Profil weitergeben.
2. Unter Windows x64 **`SoulLink.exe`** per Doppelklick starten. Die Laufzeit ist enthalten. Beim ersten Start innerhalb von 15 Minuten nach Erstellung des Pakets mit dem Host verbinden. Sobald „Gekoppelt“ erscheint, sind Gerät und Konto verknüpft. Das Fenster während des Spielens geöffnet lassen.
3. Im Client **Pfad kopieren** anklicken. In DeSmuME mit Lua 5.1 die eigene Spielkopie öffnen. Im Menü **Tools > Lua Scripting > New Lua Script Window** den Pfad zur erzeugten Datei **`SoulLink.lua`** einfügen und starten. Das Skriptfenster offen lassen. Die kleine Datei enthält die Zuordnung zum Spieler und lädt den eigentlichen Beobachter.
4. Namen des Runs, Spielerplatz im Dashboard und Edition prüfen. Bis zum gemeinsamen Start in der Lobby warten. Das Skript muss schon laufen, bevor in Professor Linds Labor der Starter gewählt wird. Die ungewählten Pokémon bleiben unberücksichtigt.
5. Bei Verbindungsfehlern vor der nächsten Fangentscheidung auf die gemeinsame Anzeige warten. Der Client überträgt offene Ereignisse nach einem Verbindungsabbruch erneut. **Neu verbinden** stößt sofort einen weiteren Versuch an. **Vor dem Beenden** Lua anhalten und warten, bis die Warteschlange leer ist. Danach auf **Schließen** klicken.

Für einen anderen zugewiesenen Run erst das laufende Skript anhalten und alle ausstehenden Ereignisse senden. Im Programm **Run wechseln** anklicken, den gewünschten Run auswählen und bestätigen. Anschließend die neu erzeugte `SoulLink.lua` in DeSmuME erneut starten. Für den Rückwechsel gelten dieselben Schritte. Die Auswahl erfolgt ausdrücklich, der Zugang bleibt am ursprünglichen Spielerpaket. Jeder Run und jeder Spieler hat einen eigenen Datenordner.

Falls der Betreiber die [Windows-EXE](../client/BUILD.md) nicht zum Server kopiert hat, enthält das Entwicklerpaket stattdessen `start_spieler.bat`. Dafür ist Python 3.12 unter Windows nötig. In dieser Variante den Client mit Strg+C schließen und für den Wechsel `run_wechseln.bat` starten.

## Erkennung und Grenzen

**Lokal geprüft** ist das Speicherprofil der deutschen SoulSilver-Ausgabe **IPGD, Revision 0** mit DeSmuME X432R x64. Der Code prüft beim Lesen ROM-Kennung, Revision, konfigurierte Edition, zusammenhängende Speicherstrukturen, Kartennummern, Teamgrößen und Pokémon-Prüfsummen. Andere ROMs, Revisionen und inkompatible Änderungen des Speicherlayouts erhalten standardmäßig keine Freigabe. IPKD, IPKE und IPGE Rev. 0 sind nur vorbereitete Entwicklerprofile. Das Spielerpaket aktiviert sie nicht. Die Kennung kann verschiedene Randomizer-Seeds nicht unterscheiden. Vor jedem Spiel die richtige Spielkopie und den richtigen Spielstand öffnen.

| Signal | Bedingung für die Meldung |
| --- | --- |
| Starter | Das tatsächliche Team wächst im Labor auf Karte 61 von null auf eins. Beim Laden eines älteren Spielstands wird das erste Teammitglied nicht nachträglich zum Starter erklärt. |
| Beginn | Die aktive Feldaufgabe verweist auf ein gültiges `BattleSetup`. Erst die passende Kampfanwendung mit Overlay 12 bestätigt es. Für die zeitliche Reihenfolge zählt die erste Sichtung der dazugehörigen Aufgabe. Trainer und Fangvorführung zählen nicht. |
| Ort | Das Skript gleicht die aktuelle Feldkarte mit der Karte des Kampfes ab. Das persönliche Paket enthält die Zuordnung der unterstützten Karten. Fehlende Fangorte erzeugen eine Warnung. |
| Angeln | Wassergelände und gesetzte Angelmarkierung im Kampf. Alle drei Ruten haben dieselbe Kennung. Sie hat auch beim Angeln vom Wasser aus Vorrang. |
| Surfen | Wassergelände ohne Angelmarkierung und Spieler im Surfzustand. Diese Kombination wurde synthetisch geprüft. |
| Land | Andere zulässige Gelände ohne Surfzustand oder Angelmarkierung. Für besondere Einzelkämpfe mit denselben Merkmalen vergibt der Beobachter keine zusätzlichen Fangchancen. |
| Ergebnis | `winFlag` am zugehörigen Kampf. 1 meldet Gegner-K. o., 2 und 3 melden Fehlschlag, 4 Fang, 5 und 6 Flucht. Ein fehlendes Ergebnis bleibt offen. |
| Team-K. o. | Null KP in einem gültigen Teamdatensatz, auch im laufenden Trainerkampf. Das Skript meldet auch ein schon beim Start sichtbares Mitglied mit null KP. |
| Evoli | Eine der sieben Entwicklungen mit den Nummern 134–136, 196, 197, 470 und 471 im Team erzeugt eine Meldung je PID. Der Host prüft die Zuordnung zu einem zuvor registrierten Evoli. |

Das Skript liest pro Frame und verändert weder Spielspeicher noch Spielstände. Es kann einen Kampf, der vollständig ohne laufendes Skript stattgefunden hat, nicht nachträglich rekonstruieren. Beim Nachladen mitten im Kampf ist der frühere Beginn eventuell unbekannt. Das Zurückspulen mit Savestates setzt die gemeinsame Datenbank nicht zurück. Die 32-Bit-PID bleibt bei einer regulären Entwicklung erhalten. Bei zwei tatsächlich identischen PIDs desselben Spielers kann die Zuordnung mehrdeutig werden. Unbekannte oder nicht eindeutig lesbare Kämpfe, etwa Mehrfachbegegnungen, müssen im Verlauf geprüft werden.

## Verbindung und Wiederanlauf

- Der Client erstellt aus `profile.json` eine lokale Zuordnung. Der Bearer-Zugang wird über [Windows-DPAPI](https://learn.microsoft.com/en-us/windows/win32/api/dpapi/nf-dpapi-cryptprotectdata) für das aktuelle Windows-Konto mit einer Bindung an Host und ursprünglichen Spielerplatz geschützt. Im Lua-Skript steht kein Zugang. Den entpackten Ordner einschließlich `lokal` behalten.
- Die Übertragung nutzt HTTPS mit Zertifikatsprüfung oder eine explizite lokale bzw. private IP-Adresse. HTTP ist unverschlüsselt und gehört ausschließlich in ein vertrauenswürdiges, abgeschirmtes Netz. Eine private IP-Adresse allein garantiert keine Verschlüsselung. Der Client öffnet keine eingehenden Netzwerkverbindungen und folgt keinen Weiterleitungen.
- Lua veröffentlicht jedes Ereignis als eigene, vollständig geschlossene und anschließend umbenannte JSON-Datei. Der Client entfernt sie erst nach positiver Bestätigung durch den aktiven Run. `*.state` hält bereits gemeldete IDs und die aktuelle Kampfzuordnung fest. `*.offset` speichert die vor dem ersten Versand geschätzte Abweichung zur Serveruhr. `heartbeat.json` ist ein ersetzbarer Zustandsbericht.
- Der Client aktualisiert `clock.txt` ungefähr alle 20 ms. Gegenüber dem Host schätzt er den Zeitversatz aus dem Mittelpunkt der Statusabfrage. Das ist keine Garantie für eine exakte Reihenfolge im Millisekundenbereich. Netzwerkverzögerungen, Zeitkorrekturen und die Abtastung pro Frame begrenzen die Genauigkeit. Fällt der Client aus, nimmt Lua die lokale Uhr als Ersatz und meldet das im Status.
- Bei Ausfall des Hosts startet der Client neue Versuche mit wachsendem Abstand bis acht Sekunden. HTTP 401 oder 403 deutet auf einen gesperrten Zugang oder eine geänderte Zuordnung hin. Im Dashboard die Berechtigung und das Gerät prüfen. Beim Ersetzen des Pakets denselben Ordner und die offenen Dateien erhalten. Eine neue Geräteanmeldung braucht einen neuen Einmalcode. Die erstmalige Kopplung kann auch dann einen neuen Code erfordern, wenn die Antwort genau nach Einlösen des alten Codes verloren ging.
- Beschädigte Dateien werden zurückbehalten. Der Client nennt den betroffenen Ordner und überträgt gültige Nachbarn weiter. Bei Schreibfehlern mit dem Spielen pausieren und den freien Speicher sowie die Schreibrechte prüfen. Niemals offene Dateien zwischen Spielern oder Runs kopieren.

## Prüfnachweise

Die Tests in `app/tests/integration/test_emulator.py` führen das echte Lua-Skript in Lua 5.1 aus. Sie erzeugen verschlüsselte PK4-Datensätze mit unabhängiger Testlogik. Geprüft werden unter anderem alle 32 Blockcodes, die Starterwahl, Evoli, die Methoden, K. o. vor Heilung, alle Ergebniswerte, ein späteres Ergebnis nach Ende des Overlays und der Skriptneustart. `test_client.py` prüft unter anderem die echte Windows-DPAPI, eine lokale Test-HTTP-Verbindung mit zwei getrennten CLI-Starts sowie Widerruf, Wiederholung, Nachrichtenreihenfolge und Wechsel der Run-Zuordnung.

Im Projektverzeichnis `lua-restart` mit einer separaten Testumgebung ausführen.

```powershell
python -m pip install -r app/requirements.txt lupa==2.8
python -m pytest app/tests/integration/test_client.py app/tests/integration/test_emulator.py app/tests/integration/test_packaged_lua.py -q
```

Der Test in `test_packaged_lua.py` startet FastAPI auf einem zufälligen lokalen Loopback-Port. Er meldet zwei Konten an, lädt ihre persönlichen ZIP-Pakete und verbindet beide Clients mit Lua und einer temporären SQLite-Datenbank. Bei simuliertem Spielspeicher und simulierten Frame-Zeitpunkten prüft er getrennte Zuordnung identischer PIDs, Starter, Fänge, die Entwicklung zu Psiana, einen dauerhaften Link-Tod und einen weiteren Run mit demselben Gerät. Er öffnet die Datenbank nach dem Herunterfahren erneut.

[Auswertung der früheren lokalen Aufnahmen](replay-summary.json) vom 12. Dezember 2026. Diese Wiedergabe ergänzt die synthetischen Tests. Sie ist keine neue gemeinsame Spielsession.

- Sechs frühere, unveränderte Arbeitsspeicherabbilder von jeweils 4 MiB ergaben drei Szenen außerhalb eines Kampfes, je eine Landbegegnung auf Route 29 und Route 30 sowie eine Angelbegegnung in Rosalia City. Der Tracker erkannte in einer Aufnahme ein Teammitglied mit null KP.
- Zwei historische Diagnoseprotokolle lieferten zusätzlich 39 Wildstarts, 34 Fluchten, zwei Gegner-K. o., einen Fang, eine Niederlage und einen offenen Beginn ohne aufgezeichnetes Ende. Die Fangvorführung und der Trainerkampf wurden ausgeschlossen. Der Laborwechsel von null auf ein Teammitglied löste genau eine Startermeldung aus.
- Bei den Diagnoseprotokollen stammen die Pokémon-Blöcke, Kartennummern und Ergebniswerte aus der Aufzeichnung. Die Zeiger wurden in einer Testumgebung rekonstruiert. Nur acht Wildkämpfe enthielten die Methode im Protokoll. Sechs davon waren Land und zwei Angeln. Die übrigen 31 prüften die Methode nicht. Es handelt sich teilweise um dieselben Szenen wie in den vollständigen Arbeitsspeicherabbildern.
- Für eine Wiederholung mit den eigenen vorhandenen Rohdaten `python app/tests/integration/replay_hgss.py "<Ordner mit den früheren Aufnahmen>"` verwenden. Das Werkzeug liest `ram-*.bin`, `probe-v3.jsonl` und `probe-v4.jsonl`. Es führt die Auswertung in temporären Ordnern aus und gibt nur Summen aus. Die Rohdaten bleiben außerhalb des Projekts.

## Technische Referenzen

Die Adressprofile und der Fahrzeugstatus sind mit [PokeLua für HG/SS](https://github.com/Real96/PokeLua/blob/main/Gen%204/DeSmuMe/HGSS_RNG_DeSmuMe.lua) abgeglichen. Der [Aufbau der Pokémon-Blöcke](https://github.com/pret/pokeheartgold/blob/master/src/pokemon.c), das [Kampfobjekt](https://github.com/pret/pokeheartgold/blob/master/include/battle/battle_setup.h), die [Ergebniswerte](https://github.com/pret/pokeheartgold/blob/master/include/constants/battle.h) und die [Aufgabenkette](https://github.com/pret/pokeheartgold/blob/master/src/encounter.c) folgen der öffentlichen HG-Dokumentation im Quellcode. Die [Angelerkennung](https://github.com/pret/pokeheartgold/blob/master/src/field/encounter_check.c) setzt im [Kampfaufbau](https://github.com/pret/pokeheartgold/blob/master/src/battle/battle_setup.c) Gelände und Angelmarkierung gemeinsam. Die früheren lokalen Diagnoseadapter und Speicheraufnahmen lieferten den Abgleich für die deutsche Ausgabe.

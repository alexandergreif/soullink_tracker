# Soul Link gemeinsam spielen

Eine Person hostet die Live-Zentrale. Ihr spielt zu zweit oder zu dritt, jeder mit **eigenem Konto, Spielerpaket und eigener Spielkopie**. Im Browser seht ihr, wer fangen darf und welche Links ihr einsetzen könnt. Der Tracker liest das Spiel. Er greift weder in Kämpfe ein noch verschiebt er Pokémon in die Box.

**Als Gast mit Einladung** öffnest du den Link, setzt dein Passwort und wartest bei Bedarf auf die Zuordnung zur Lobby. Lade dort neben deinem Namen das **Spielerpaket** und entpacke es vollständig. [Verbinde deinen Spiel-PC](#3-auf-jedem-spiel-pc-verbinden) innerhalb von 15 Minuten und melde dich in der Lobby bereit.

**Vor dem Start die Edition prüfen.** Die automatische Erfassung ist für **deutsches SoulSilver, IPGD, Revision 0** freigegeben. Geprüft wurde DeSmuME X432R x64 mit Lua 5.1. HeartGold und andere Ausgaben lassen sich im Dashboard auswählen und manuell führen. Das Spielerpaket schaltet dafür keine automatische Erkennung frei. Die ROM-Kennung unterscheidet keine Randomizer-Seeds. Prüft selbst, ob Spielkopie und Spielstand zum Run passen.

## 1. Host einrichten

Der Host braucht Windows, Python 3.12 mit Windows-Launcher, einen aktuellen Browser und einen beschreibbaren Projektordner. Die übrigen Spieler benötigen mit dem EXE-Paket nur Windows x64, Browser, DeSmuME mit Lua und ihre eigene berechtigte Spielkopie. Das Projekt enthält keine ROMs.

1. Im Ordner `lua-restart` einmal [install.bat](install.bat) doppelklicken. Der Installer lädt die benötigten Python-Pakete in die projektlokale Umgebung `.venv`. Bei einem Update mit geänderten Abhängigkeiten erneut ausführen.
2. **Genau eine** der folgenden Startarten wählen. Das Konsolenfenster bleibt während des Spiels geöffnet.

| Situation | Start |
| --- | --- |
| Erst ausprobieren, nur auf diesem PC | [start_dashboard.bat](start_dashboard.bat) öffnet [die lokale Zentrale](http://127.0.0.1:8765/). Diese Adresse funktioniert nur auf dem Host-PC. |
| Getrennte PCs in einem vorhandenen, isolierten und verschlüsselten Netz | [start_privat.bat](start_privat.bat) öffnen und die eigene IPv4-Adresse des Host-PCs in diesem Netz eingeben. Alle benutzen die dort angezeigte Basisadresse. |
| Eigene HTTPS-Subdomain | Der Betreiber richtet den Server nach [BETRIEB.md](BETRIEB.md) ein. Alle verwenden anschließend dieselbe HTTPS-Adresse. |

Die private Startart bindet den Tracker an eine einzelne private IPv4-Adresse. **HTTP selbst ist unverschlüsselt.** Der Tracker richtet weder ein privates Netz noch eine Portweiterleitung ein. Keine öffentliche Freigabe und keine Router-Weiterleitung einrichten. Für getrennte PCs die Verbindungsart festlegen, bevor Einladungen und Spielerpakete erstellt werden. Beide enthalten die gewählte Serveradresse.

Beim ersten Start öffnet der Browser **Host einrichten**. Falls das Fenster fehlt, den vollständigen Einrichtungslink aus der Konsole öffnen. Er gilt 30 Minuten und gehört nur dem Host. Einen Kontonamen mit 2 bis 24 Zeichen und ein eigenes Passwort mit 12 bis 128 Zeichen wählen. Bei späteren Starts genügt die Anmeldung.

## 2. Konten und Lobby vorbereiten

1. Der Host öffnet **Konten → Konto anlegen** und legt für jeden Freund einen eigenen Zugang an. Der Tracker verschickt keine Nachrichten. **Einmallink kopieren** wählen und den persönlichen Einmallink nur an diesen Spieler geben. Der Empfänger öffnet ihn auf seinem PC und setzt sein Passwort. Der Link gilt 30 Minuten. Für spätere Anmeldungen unter **Anmeldeadresse** auf **Adresse kopieren** klicken. Die Spieler verwenden diese gemeinsame Basisadresse zusammen mit Kontoname und Passwort.
2. Über **Neuer Run** Namen, eigenen Trainernamen, Teamgröße und Edition festlegen. **Lobby eröffnen** wählen. Unter **Administration** die Optionen für Surfen, Legendäre und Korrekturen prüfen.
3. In der **Lobby** jedem freien Platz das richtige Konto, einen eindeutigen Trainernamen und die Edition zuordnen. **Spieler hinzufügen** wählen. Die Freunde sehen den Run nun unter ihrem Konto. Fehlt bei einem bestehenden Platz das Konto, kann der Host es über **Konto zuweisen** einmalig ergänzen. Ein Platz **Ohne Konto · manuell** hat kein eigenes Spielerpaket.
4. Jeder lädt in der Lobby neben **Du** sein eigenes **Spielerpaket** herunter. Auch der Host braucht sein persönliches Paket. Die ZIP-Datei vollständig in einen eigenen beschreibbaren Ordner entpacken. Innerhalb von **15 Minuten** starten.
5. Alle prüfen ihren Platz und markieren **Bereit**. Sind alle Plätze belegt, die zugeordneten Konten aktiv und alle bereit, klickt der Host **Run starten**. Der Haken für die Bereitschaft bestätigt noch keine Emulatorverbindung.

## 3. Auf jedem Spiel-PC verbinden

1. Im entpackten Ordner **SoulLink.exe** doppelklicken. Die Anzeige **Gekoppelt** bestätigt die Anmeldung des Geräts. Das Fenster offen lassen.
2. **Pfad kopieren** wählen. Nach dem gemeinsamen Run-Start die passende Spielkopie in DeSmuME laden. Unter **Tools → Lua Scripting → New Lua Script Window** den Pfad zur erzeugten **`SoulLink.lua`** einfügen und das Skript starten.
3. Namen von Run und Spieler, Edition, **Lua aktiv** und die Verbindung im Dashboard prüfen. **Erst jetzt in Professor Linds Labor den Starter wählen.** Für die Erkennung muss das Skript den Wechsel von einem leeren Team zum ersten Pokémon sehen. Beim Laden eines fortgeschrittenen Spielstands lässt sich die frühere Auswahl über **Verlauf → Nachtrag** ergänzen.

**Fehlt die EXE im Paket?** Ohne `app/client/dist/SoulLink.exe` liefert der Host ein Paket mit `start_spieler.bat`. Dann braucht jeder Spiel-PC Python 3.12. Der Host kann die [Windows-EXE separat bauen](app/client/BUILD.md). Die lokal erzeugte EXE ist nicht digital signiert. Bei Warnungen Quelle und Prüfsumme mit dem Host abgleichen. Schutzfunktionen eingeschaltet lassen.

## 4. Während des Spiels

Das **Dashboard** zeigt je Spieler die aktuelle Handlung und die Versuche. Auf der **Johto-Karte** einen Ort anklicken oder weitere Orte in **Fangort** wählen. Die Methode auswählen, um den gemeinsamen Stand zu sehen. **Meinem Spiel folgen** springt zurück zur eigenen Position. Unter **Soul Links** findet ihr die nutzbaren Links und die Suche nach gesperrten Familien.

| Anzeige oder Ereignis | Was ihr tut |
| --- | --- |
| **Jetzt fangen** | Die erste zulässige Begegnung ist verbindlich. Ihre Familie ist ab Kampfbeginn für alle im Run gesperrt, auch für den Finder. |
| **Duplikat · Weitersuchen** | Nur bei einem Duplikat weitersuchen. Pro Spieler, Ort und Fangchance zählen höchstens drei Begegnungen insgesamt. Nach drei Duplikaten ist die Chance für das Team verloren. |
| **Gefangen · Auf das Team warten** | Erst einsetzen, wenn alle gefangen haben und der Link aktiv ist. Im Dreier-Run reichen zwei Fänge nicht. |
| Fang gescheitert, Flucht oder wildes Pokémon K. o. | Bei der verbindlichen Begegnung verliert das ganze Team diese Chance. Schon gefangene Partner nicht einsetzen. Andere Chancen bleiben bestehen. |
| Teammitglied auf 0 KP | Den gesamten zugehörigen Link dauerhaft aus dem Einsatz nehmen. Die Familien bleiben gesperrt. |
| **Blockiert**, Widerspruch oder fehlende Verbindung | Vor der nächsten Entscheidung pausieren. Die Anzeige nach der Synchronisierung und den Verlauf prüfen. |

### Fangchancen und Sperren

Land und Angeln zählen getrennt. Alle drei Angeln teilen sich eine Chance pro Ort, auch in Städten. Surfen zählt standardmäßig separat. Bei ausgeschalteter Option teilen sich Surfen und Angeln dieselbe Chance.

Die **Familiensperre** gilt über alle Orte hinweg, einschließlich Vorstufen und Verzweigungen. Sie bleibt auch nach Flucht, Fehlschlag oder Tod bestehen. Nur die gewählten Starter bilden den ersten Link und müssen aus verschiedenen Familien stammen. Evoli darf mehrfach vorkommen. Jede seiner sieben Entwicklungen ist einmal pro Run möglich, auch wenn sie erst im Team entsteht. Die bisherige Ausnahme für die 18 hinterlegten legendären Arten ist standardmäßig aktiv. Details stehen in [FAMILIEN.md](FAMILIEN.md).

Bei **gleichzeitigen Kämpfen** hat der frühere zulässige Kampfbeginn Vorrang. Verspätete Meldungen können eine frühere Anzeige ändern. Bei exakt gleicher erfasster Millisekunde entscheidet die Begegnungs-ID. Der Client schätzt den Zeitversatz zum Host. Bei knappen Entscheidungen die Windows-Uhren und den Verlauf vergleichen.

## 5. Fehler nachvollziehbar korrigieren

Der Host prüft in **Administration** die Konten, fehlende Signale und offenen Zuordnungen. **Manuelle Korrekturen erlauben** muss aktiviert sein. Unter **Verlauf** nach Spieler, Ort oder Pokémon suchen. Für einen bestehenden Eintrag **Korrigieren** wählen. **Nachtrag** ist für tatsächlich fehlende Begegnungen gedacht.

- Kampfbeginn in Ortszeit, Ort, Methode, Pokémon und Ergebnis kontrollieren. Die optionale achtstellige Pokémon-ID aus Lua hilft bei der Zuordnung von Teamereignissen. Nur eine bekannte ID übernehmen.
- Bei falschen Meldungen **Fehleintrag stornieren** auswählen. Für Evoli lassen sich die aktuelle Form und der Entwicklungszeitpunkt prüfen. **Automatisch** übernimmt wieder die Spielmeldung.
- Grund eintragen, **Vorschau** öffnen und die Folgen für Sperren und Links prüfen. Erst **Änderung speichern** übernimmt die Änderung. Bei zwischenzeitlichen Meldungen die aktuelle Fassung erneut prüfen.

Auch geänderte Run-Regeln können frühere Sperren und Links neu berechnen. Änderungen bleiben im Verlauf erkennbar. Ein Savestate setzt den Tracker nicht zurück.

## 6. Pausieren, wechseln und sichern

Zum **Beenden** zuerst Lua anhalten. Warten, bis die **Warteschlange** im Client **Leer** zeigt. Danach den Client schließen. Erst wenn alle fertig sind, beendet der Host den Server mit **Strg+C**. Beim nächsten Start denselben Projektordner, dieselbe Serveradresse und denselben entpackten Spielerordner verwenden.

Die Auswahl im Browser wechselt nur die Ansicht. Für einen **Run-Wechsel** Lua anhalten, offene Meldungen übertragen und im Client **Run wechseln** wählen. Den zugewiesenen Run bestätigen, passende Spielkopie und Spielstand prüfen und die neu erzeugte `SoulLink.lua` laden. Beim BAT-Paket erst den Client beenden, `run_wechseln.bat` und dann `start_spieler.bat` starten.

Der Host bewahrt Runs, Konten und Protokolle standardmäßig in `app/data/dashboard.sqlite3` auf. Vor Updates den Server vollständig stoppen und den Ordner `app/data` an einen geschützten, datierten Sicherungsort kopieren. Für laufende Systeme und eine Wiederherstellung siehe [SQLite sichern und wiederherstellen](BETRIEB.md#sqlite-sichern-und-wiederherstellen). **Spielstände separat sichern.** Der Tracker legt keine Spielstandkopien an.

Einmallinks, ZIP, `profile.json`, den Unterordner `lokal` und die Datenbank **vertraulich behandeln**. Das Gerät speichert die Anmeldung geschützt für das aktuelle Windows-Konto. Die Warteschlange bleibt bis zur Bestätigung vor Ort. Niemals offene Meldungen zwischen Spielern oder Runs verschieben.

## Schnelle Hilfe

| Problem | Nächster Schritt |
| --- | --- |
| Start schlägt fehl | Python 3.12 und `install.bat` prüfen. Bei belegtem Port zuerst nach einem bereits laufenden Tracker suchen. Keine zweite Instanz mit derselben Datenbank starten. |
| Freunde sehen keine Lobby | Gemeinsame Adresse, Anmeldung und Kontozuordnung prüfen. Ein lokaler Link mit `127.0.0.1` führt auf jedem PC zum eigenen Rechner. Nach einem Adresswechsel neue Links und Pakete erstellen. |
| Einladung oder Kopplung abgelaufen | Unter **Konten** einen neuen Aktivierungslink erstellen oder in **Lobby** das persönliche Spielerpaket erneut laden. Ein neuer Link ersetzt den vorherigen. Bei Paketwechsel den Ordner `lokal` erhalten. |
| Gerät gekoppelt, aber keine Begegnungen | Das richtige Skriptfenster, die erzeugte `SoulLink.lua`, die Edition und den laufenden Run prüfen. Bei Warnungen die [Erkennungsgrenzen](app/emulator/EMULATOR.md) beachten. Ohne laufendes Skript verpasste Kämpfe lassen sich nicht automatisch nachholen. |
| Übertragung stockt | Host erreichbar machen und **Neu verbinden** wählen. Offene Dateien behalten. Unter **Konten** oder **Mein Konto** den letzten Gerätekontakt prüfen. |
| Passwort vergessen | Für Gäste erstellt der Host unter **Konten** einen **Passwortlink**. Für das Hostkonto den Konsolenbefehl unten verwenden. Nach zehn Fehlversuchen bis zu fünf Minuten warten. |

### Zugänge verwalten

Browsersitzungen laufen spätestens nach sieben Tagen ab. **Alle Browser abmelden** lässt gekoppelte Geräte verbunden. **Zugang widerrufen** trennt ein einzelnes Gerät. **Konto sperren** beendet alle Sitzungen, Kopplungen und offenen Codes des Kontos. Nach der Freigabe funktioniert das bisherige Passwort wieder. Geräte müssen neu gekoppelt werden. Ein eingelöster Passwortlink setzt ebenfalls alle bisherigen Zugänge zurück. Der Host sieht die Aktionen im **Zugriffsprotokoll**.

### Wie viele Konten und Einmallinks sind möglich?

Die folgenden Grenzen gelten gleichzeitig für die gesamte Zentrale über alle Runs hinweg. Der erste Aktivierungslink eines neuen Kontos zählt bereits mit. Auch jeder neu ausgestellte Aktivierungs- oder Passwortlink zählt, selbst wenn ihn niemand öffnet.

| Aktion des Hosts | In den letzten 15 Minuten | In den letzten 24 Stunden |
| --- | --- | --- |
| Neue Gastkonten | 6 | 18 |
| Einmallinks an dasselbe Gastkonto | 3 | Es gilt die Gesamtgrenze |
| Einmallinks an alle Gastkonten zusammen | 12 | 36 |

Bei jeder Anfrage schaut der Tracker 15 Minuten und 24 Stunden zurück. Bei erreichter Grenze warten, bis die älteste gezählte Aktion aus dem jeweiligen Zeitraum fällt. Widerrufen, erneutes Anmelden oder ein Serverneustart setzen die Zähler nicht zurück. Wer sein Passwort kennt, kann sich weiterhin über die Basisadresse anmelden.

### Bei Verdacht auf fremden Zugriff

**Gestohlene Host-Sitzung.** Wer eine gültige Sitzung übernimmt, kann im Dashboard wie der Host handeln, etwa Gastzugänge erstellen, Passwortlinks einlösen oder Run-Daten ändern. Die Grenzen bremsen das massenhafte Erstellen von Konten und Links. Schon ein einzelner Link kann ein Konto gefährden.

1. Das Spiel pausieren. Von einem vertrauenswürdigen Gerät aus beim Hostkonto **Alle Browser abmelden** wählen. Das beendet auch die eigene Sitzung. Falls das Passwort bekannt geworden sein könnte, auf dem vertrauenswürdigen Host den [Hostzugang zurücksetzen](#hostpasswort-zurücksetzen).
2. Neu anmelden und **Zugriffsprotokoll**, Konten, Geräte und Run-Verlauf prüfen. Offene verdächtige Links widerrufen, unbekannte Geräte trennen und betroffene Gastkonten vorübergehend sperren.
3. Mit den betroffenen Spielern die Zuordnung prüfen. Nach der Freigabe ein neues Passwort über einen frischen persönlichen Link setzen und Geräte neu koppeln. Eine Freigabe allein würde das bisherige Passwort wieder zulassen. Änderungen im Run gemeinsam prüfen, bevor ihr weiterspielt.

**Vollständiger Zugriff auf den Host-PC.** Wer die Anwendung und ihre Datenbank kontrolliert, kann auch Zugangsdaten, Protokolle oder Grenzen verändern. Dann den Host vom Netz trennen, den Tracker stoppen und keine neuen Passwörter auf diesem PC eingeben. Erst auf einem wieder vertrauenswürdigen System mit geprüfter Anwendung und [sauberer Sicherung](BETRIEB.md#sqlite-sichern-und-wiederherstellen) fortfahren. Alle Zugänge erneuern und den letzten bestätigten Run-Stand abgleichen.

### Hostpasswort zurücksetzen

Bei laufender Zentrale in einem zweiten PowerShell-Fenster aus dem Ordner `lua-restart` den passenden Befehl für dieselbe Datenbank und Adresse ausführen.

**Lokaler Standardstart**

```powershell
.\.venv\Scripts\python.exe app\run_dashboard.py --admin-reset
```

**Privater Start** mit erneuter Eingabe der eigenen privaten Adresse

```powershell
.\.venv\Scripts\python.exe app\run_dashboard.py --admin-reset --private-ip
```

Den ausgegebenen Link innerhalb von 30 Minuten selbst einlösen. Für eigene Ports oder Datenbanken dieselben Optionen wie beim Serverstart ergänzen. Weitere [Prüfergebnisse und Grenzen](ABNAHME.md) und die [technische Übersicht](app/README.md) sind separat dokumentiert.

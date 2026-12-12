# Soul Link auf einem bestehenden Hostinger-VPS

Diese Anleitung beschreibt eine spätere Einrichtung durch den VPS-Betreiber. Sie setzt Linux mit systemd, Python 3.12 und einen bereits laufenden HTTPS-Proxy auf demselben Rechner voraus. Es wurde kein VPS eingerichtet oder geprüft. Für lokale Spiele ist dieser Schritt entbehrlich.

Der Tracker lauscht auf `127.0.0.1:8765`. Der bestehende Proxy übernimmt HTTPS für eine eigene Subdomain am vorhandenen Port 443. Alle URLs liegen direkt unter `/`. Die Browser und Windows-Spielerclients verwenden dieselbe HTTPS-Adresse. DeSmuME, Spielstände und ROMs bleiben auf den Spieler-PCs.

**Reichweite beachten** – Ohne weitere Zugriffsbeschränkung ist die Anmeldeseite über die Subdomain aus dem Internet erreichbar. Konten begrenzen den Zugriff auf Run-Daten. Für einen privaten Kreis mit festen Anschlussadressen lässt sich zusätzlich der [Zugriff im Nginx-vHost beschränken](https://nginx.org/en/docs/http/ngx_http_access_module.html). Die Regel muss auch für die Spielerclients passen. Eine zweite HTTP-Basic-Anmeldung kann deren Geräteauthentifizierung blockieren. Ein VPN ist für die HTTPS-Variante keine Voraussetzung.

## Vorbereitungen

1. Im VPS prüfen, welcher Dienst Port 443 verwaltet, ob `127.0.0.1:8765` frei ist und wie der vorhandene Dienst vor der Änderung reagiert. Seine Konfiguration sichern. Falls ein Panel, Caddy, Traefik oder Apache den Proxy verwaltet, dort einen zusätzlichen Host einrichten. Das Nginx-Beispiel gilt nur für einen vorhandenen Nginx auf dem Host. Im Container bezeichnet `127.0.0.1` normalerweise den Container selbst.
2. `soullink.example.org` in allen Beispielen durch die eigene Subdomain ersetzen. DNS und gültiges Zertifikat samt automatischer Erneuerung für genau diesen Namen vorbereiten. IPv6 nur mit passendem DNS-Eintrag und Listener nutzen. In [Hostingers Firewall](https://www.hostinger.com/support/4805502-how-to-set-up-a-firewall-at-vps/) und am System bleibt Port 8765 geschlossen. Keine anderen Regeln oder bestehenden Websites ändern.
3. Den geprüften Programmstand aus `lua-restart` unter `/opt/soullink` ablegen. Lokale Datenbanken, Gerätezugänge, Warteschlangen, Protokolle und Testdateien mit Spielinhalten ausschließen. Für einen Umzug vorhandener Runs den Abschnitt zur Sicherung verwenden. Einen eigenen unprivilegierten Systembenutzer und eine Gruppe namens `soullink` vorsehen. Der Dienst liest die Anwendung und schreibt ausschließlich seine Betriebsdaten.
4. Eine [eigene Python-Umgebung](https://docs.python.org/3.12/library/venv.html) mit dem Installationsbenutzer anlegen. Den Datenordner nur für diese Anwendung neu erstellen. Verzeichnisse anderer Dienste unangetastet lassen.

```bash
cd /opt/soullink
python3.12 -m venv .venv
.venv/bin/python -m pip install -r app/requirements.txt
.venv/bin/python -m pip check
sudo install -d -o soullink -g soullink -m 0700 /var/lib/soullink
```

Freien Speicher und RAM für beide Dienste prüfen. Das Hashen der Passwörter benötigt zusätzlich ungefähr 32 MiB pro Berechnung, höchstens zwei gleichzeitig pro Prozess. Einen einzigen Tracker-Prozess und eine lokale Datenbank verwenden. SQLite und Python mit Sicherheitsupdates versorgen. Bei älteren WAL-Datenbanken die [Hinweise von SQLite zum WAL-Reset](https://sqlite.org/wal.html#the_wal_reset_bug) beachten.

## Dienst starten

Beispiel für `/etc/systemd/system/soullink.service`. Die [Schutzoptionen von systemd](https://www.freedesktop.org/software/systemd/man/latest/systemd.exec.html) halten das Programmverzeichnis schreibgeschützt. `--service` unterdrückt die Ausgabe der Einmalzugänge.

```ini
[Unit]
Description=Soul Link Tracker
After=network.target

[Service]
Type=simple
User=soullink
Group=soullink
WorkingDirectory=/opt/soullink
Environment=PYTHONDONTWRITEBYTECODE=1
Environment=FORWARDED_ALLOW_IPS=127.0.0.1
ExecStart=/opt/soullink/.venv/bin/python app/run_dashboard.py --port 8765 --base-url https://soullink.example.org --database /var/lib/soullink/dashboard.sqlite3 --service
Restart=on-failure
RestartSec=5
UMask=0077
NoNewPrivileges=yes
PrivateTmp=yes
ProtectHome=yes
ProtectSystem=strict
ReadWritePaths=/var/lib/soullink

[Install]
WantedBy=multi-user.target
```

Die neue Unit mit [systemctl](https://www.freedesktop.org/software/systemd/man/latest/systemctl.html) einlesen und zunächst probeweise starten.

```bash
sudo systemctl daemon-reload
sudo systemctl start soullink
sudo systemctl status soullink
ss -ltn 'sport = :8765'
```

Nur bei einer Bindung an `127.0.0.1:8765` fortfahren. Bei einer Kollision einen freien lokalen Port für Dienst und Proxy festlegen. Bei Problemen zeigt `sudo journalctl -u soullink -n 50` die letzten Dienstmeldungen.

## Eigenen HTTPS-Host ergänzen

Im bestehenden Nginx als zusätzliche Konfiguration einbinden. Listener-Optionen und Zertifikatspfade an den Host anpassen. Die [Auswahl des virtuellen Hosts](https://nginx.org/en/docs/http/request_processing.html) erfolgt über den Hostnamen. Die bestehende Standardseite und die [HTTPS-Konfiguration der anderen Dienste](https://nginx.org/en/docs/http/configuring_https_servers.html) bleiben erhalten.

```nginx
server {
    listen 443 ssl;
    server_name soullink.example.org;
    ssl_certificate /etc/letsencrypt/live/soullink.example.org/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/soullink.example.org/privkey.pem;

    location / {
        proxy_pass http://127.0.0.1:8765;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-Proto https;
        proxy_set_header X-Forwarded-For $remote_addr;
        proxy_set_header Forwarded "";
        proxy_set_header X-Forwarded-Host "";
        proxy_cache off;
        proxy_buffering off;
    }
}
```

Der [Proxy setzt die Header selbst](https://nginx.org/en/docs/http/ngx_http_proxy_module.html#proxy_set_header). [Uvicorn vertraut weitergeleiteten Adressen](https://uvicorn.dev/settings/#http) nur vom lokalen Proxy. Keine Wildcard für vertrauenswürdige Absender verwenden. Dieses Beispiel setzt einen direkt erreichbaren Proxy ohne vorgeschaltetes CDN voraus. Andere lokale Prozesse können den Loopback-Port ebenfalls ansprechen. Die Anmeldung und Geräteprüfung bleiben deshalb erforderlich.

Zunächst [die gesamte Nginx-Konfiguration testen](https://nginx.org/en/docs/switches.html). Nur bei Erfolg neu laden, dann den bisherigen Dienst und den neuen Host prüfen.

```bash
sudo nginx -t && sudo systemctl reload nginx
curl --fail --show-error https://soullink.example.org/api/meta
```

## Host einrichten und testen

Für die erste Einrichtung in einer privaten SSH-Konsole ausführen. `--bootstrap-only` erzeugt einen Einmallink und beendet sich. Die Anwendung läuft bereits als Dienst.

```bash
cd /opt/soullink
sudo -u soullink .venv/bin/python app/run_dashboard.py --port 8765 --base-url https://soullink.example.org --database /var/lib/soullink/dashboard.sqlite3 --bootstrap-only
```

Den Link innerhalb von 30 Minuten selbst öffnen und ein starkes, eigenes Passwort setzen. Bei Verlust des Hostpassworts denselben Befehl mit `--admin-reset` anstelle von `--bootstrap-only` ausführen. Erst das Einlösen entzieht dem betroffenen Konto seine bisherigen Sitzungen, Geräte und offenen Codes. Links weder im Dienstprotokoll noch in Screenshots oder gemeinsamen Konsolen ablegen.

Mit getrennten Browserprofilen einen Test-Run anlegen, Gäste einladen, Bereitschaft und Start prüfen. Eine Geräteverbindung testen, widerrufen und erneut koppeln. Eine abgemeldete Sitzung darf keine Run-Daten lesen. Das Zertifikat muss ohne Warnung gelten. Beide Websites nach einem Tracker-Neustart erneut prüfen. Erst dann mit `sudo systemctl enable soullink` den Autostart aktivieren.

Bei Problemen `sudo systemctl stop soullink` ausführen, nur den neuen virtuellen Host deaktivieren, die Proxy-Konfiguration erneut prüfen und neu laden. Eine [vollständige VPS-Wiederherstellung](https://www.hostinger.com/support/1583232-how-to-back-up-or-restore-a-vps-at-hostinger/) würde auch den zweiten Dienst betreffen.

## SQLite sichern und wiederherstellen

Vor Updates und regelmäßig eine eigene Sicherung erstellen. Die [SQLite-Backup-API von Python](https://docs.python.org/3.12/library/sqlite3.html#sqlite3.Connection.backup) liefert auch im laufenden Betrieb eine zusammengehörige Kopie. Ein bloßes Kopieren der Hauptdatei kann neuere Transaktionen übergehen. Die Datenbank gehört auf ein lokales Laufwerk. Sicherungen vertraulich behandeln und zusätzlich verschlüsselt außerhalb des VPS aufbewahren.

Das folgende Beispiel als `/opt/soullink/db_copy.py` ablegen. Es liest die Quelle schreibgeschützt, schreibt ausschließlich in eine **neue** Datei und prüft sie mit [`integrity_check`](https://sqlite.org/pragma.html#pragma_integrity_check). Für eine Wiederherstellung setzt es in der neuen Kopie alle Anmeldedaten zurück, damit früher widerrufene Zugänge nicht wieder gültig werden. Konten und Run-Zuordnungen bleiben bestehen.

```python
import os
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

mode, original, target = sys.argv[1:]
if mode not in ('backup', 'restore'):
    raise SystemExit('backup oder restore angeben')
os.umask(0o077)
source = Path(original).resolve(strict=True).as_uri() + '?mode=ro'
Path(target).touch(exist_ok=False)
with closing(sqlite3.connect(source, uri=True)) as src, closing(sqlite3.connect(target)) as dst:
    src.backup(dst)
    if mode == 'restore':
        with dst:
            dst.execute('DELETE FROM auth_sessions')
            dst.execute('DELETE FROM auth_devices')
            dst.execute('DELETE FROM auth_codes')
            dst.execute('UPDATE accounts SET verifier=NULL, salt=NULL')
    if dst.execute('PRAGMA integrity_check').fetchall() != [('ok',)]:
        raise SystemExit('Prüfung fehlgeschlagen. Ziel nicht verwenden.')
    print('Geprüfte Runs', dst.execute('SELECT COUNT(*) FROM dashboard_runs').fetchone()[0])
```

Beispiel für eine Sicherung mit einmaligem Dateinamen.

```bash
cd /opt/soullink
sudo -u soullink .venv/bin/python db_copy.py backup /var/lib/soullink/dashboard.sqlite3 "/var/lib/soullink/backup-$(date -u +%Y%m%dT%H%M%SZ).sqlite3"
```

**Wiederherstellung** – Zuerst Spielerclients pausieren, den Tracker stoppen und den aktuellen Stand separat sichern. Den tatsächlichen Namen der ausgewählten Sicherung und einen neuen, unbenutzten Zielnamen einsetzen.

```bash
sudo -u soullink .venv/bin/python db_copy.py restore /var/lib/soullink/backup-ZEITSTEMPEL.sqlite3 /var/lib/soullink/wiederhergestellt.sqlite3
```

Nur nach erfolgreicher Prüfung in der Unit `--database` auf die neue Kopie setzen, `sudo systemctl daemon-reload` und `sudo systemctl start soullink` ausführen. Für den Host den Befehl mit `--admin-reset` und **dem neuen Datenbankpfad** verwenden. Bei einer leeren Installation ohne Host `--bootstrap-only` wählen. Danach die Gäste erneut aktivieren, Geräte neu koppeln und den zuletzt bestätigten Spielstand abgleichen. Seit der Sicherung eingegangene Ereignisse können fehlen. Die alte Datenbank samt Begleitdateien bis zur erfolgreichen Prüfung getrennt aufbewahren.

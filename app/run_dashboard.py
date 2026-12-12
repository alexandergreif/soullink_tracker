"""Start the Windows dashboard or the loopback upstream of an HTTPS proxy."""
import argparse
import asyncio
import ipaddress
from pathlib import Path
import re
import socket
import sqlite3
import sys
from urllib.parse import urlsplit
import webbrowser

import uvicorn

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

_LOOPBACK = '127.0.0.1'
_PRIVATE_NETWORKS = tuple(ipaddress.IPv4Network(cidr) for cidr in (
    '10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16', '100.64.0.0/10',
))


def _https_origin(value):
    """One explicit origin. Do not accept credentials, paths or URL ambiguities."""
    try:
        if not re.fullmatch(r'https://[a-zA-Z0-9.-]+(?::[0-9]{1,5})?/?', value):
            raise ValueError
        url = urlsplit(value)
        host = url.hostname
        port = url.port
        if not host or len(host) > 253 or port == 0:
            raise ValueError
        for label in host.split('.'):
            if not re.fullmatch(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?', label):
                raise ValueError
    except ValueError:
        raise argparse.ArgumentTypeError('HTTPS-Adresse ohne Pfad angeben, z. B. https://soullink.example.org')
    return f'https://{host}' + (f':{port}' if port and port != 443 else '')


def options(argv=None):
    parser = argparse.ArgumentParser(description='Soul Link – lokale Live-Zentrale', allow_abbrev=False)
    parser.add_argument('--port', type=int, default=8765, help='Lokaler Port (Standard 8765)')
    parser.add_argument('--database', type=Path, help='Eigene SQLite-Datei für diese Instanz')
    network = parser.add_mutually_exclusive_group()
    network.add_argument('--base-url', type=_https_origin, help='HTTPS-Adresse des vorgeschalteten lokalen Proxys')
    network.add_argument('--private-ip', nargs='?', const='', metavar='IPv4',
                         help='Nur die eigene IPv4 im isolierten, verschlüsselten Netz')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--admin-reset', action='store_true', help='Host-Zugang erneuern, keinen Server starten')
    mode.add_argument('--bootstrap-only', action='store_true', help='Einrichtungslink ohne Serverstart erzeugen')
    mode.add_argument('--service', action='store_true', help='Server ohne Ausgabe von Einmalzugängen starten')
    mode.add_argument('--open', action='store_true', help='Bei Erfolg Dashboard im Browser öffnen')
    args = parser.parse_args(argv)
    if not 1024 <= args.port <= 65535:
        parser.error('Der Port muss zwischen 1024 und 65535 liegen.')
    if args.open and args.base_url:
        parser.error('Beim Betrieb hinter einem HTTPS-Proxy die Website selbst öffnen.')
    args.host = _LOOPBACK
    args.proxy = args.base_url is not None
    if args.private_ip is not None:
        if not args.private_ip:
            if args.service:
                parser.error('Im Dienstbetrieb ist die explizite private IPv4 erforderlich.')
            print('Nur in einem bereits verschlüsselten, isolierten Netz verwenden.')
            print('Die HTTP-Verbindung selbst ist unverschlüsselt. Keine Portweiterleitung einrichten.')
            try:
                args.private_ip = input('Eigene IPv4 im privaten Netz (leer zum Abbrechen): ').strip()
            except EOFError:
                parser.error('Keine private IPv4 angegeben.')
        try:
            ip = ipaddress.IPv4Address(args.private_ip)
        except ValueError:
            parser.error('Die eigene einzelne IPv4 des privaten Netzes angeben.')
        if not any(ip in net for net in _PRIVATE_NETWORKS):
            parser.error('Nur private IPv4-Adressen (RFC 1918 oder 100.64.0.0/10) sind erlaubt.')
        args.host = str(ip)
    if not args.proxy:
        args.base_url = f'http://{args.host}:{args.port}'
    return args


def _access_link(auth, args):
    if args.admin_reset:
        return f'{args.base_url}/#join={auth.admin_reset()}'
    code = auth.bootstrap()
    return f'{args.base_url}/#setup={code}' if code else None


def _open_browser(url):
    try:
        if webbrowser.open(url):
            return
    except (OSError, webbrowser.Error):
        pass
    print('Browser konnte nicht geöffnet werden. Bitte die angezeigte Adresse verwenden.', flush=True)


class DashboardServer(uvicorn.Server):
    """Issue a setup code only after this process has started its own listener."""

    def __init__(self, app, args):
        self.args = args
        self.auth = app.state.auth
        super().__init__(uvicorn.Config(
            app, host=args.host, port=args.port, workers=1, access_log=False, ws='none',
            server_header=False, proxy_headers=args.proxy, forwarded_allow_ips=_LOOPBACK,
        ))

    async def startup(self, sockets=None):
        await super().startup(sockets=sockets)
        if not self.started or self.should_exit:
            return
        args = self.args
        print(f'Soul Link · {args.base_url} · Beenden mit Strg+C', flush=True)
        if args.service:
            return
        if args.private_ip:
            print('Nur für das isolierte, verschlüsselte Netz. HTTP selbst ist unverschlüsselt.', flush=True)
        link = _access_link(self.auth, args)
        if link:
            print(f'Nur für den Host · Einrichten innerhalb von 30 Minuten\n{link}', flush=True)
        if args.open:
            asyncio.get_running_loop().run_in_executor(None, _open_browser, link or args.base_url)


def _application(args):
    from app.src.main import create_app
    return create_app(db_path=args.database, base_url=args.base_url)


def main(argv=None):
    args = options(argv)
    from app.src.services.dashboard_store import StoreError
    try:
        if args.admin_reset or args.bootstrap_only:
            link = _access_link(_application(args).state.auth, args)
            if link:
                print(f'Nur für den Host · 30 Minuten gültig\n{link}', flush=True)
            else:
                print('Das Hostkonto ist bereits eingerichtet.')
            return 0
        # A second launch must neither rotate an outstanding setup code nor send
        # the browser to an unrelated service already listening on this port.
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
            if hasattr(socket, 'SO_EXCLUSIVEADDRUSE'):
                listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            else:
                listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                listener.bind((args.host, args.port))
            except OSError:
                print(f'{args.host}:{args.port} nicht verfügbar. Läuft der Tracker bereits? '
                      'Adresse und Port prüfen.', file=sys.stderr)
                return 1
            server = DashboardServer(_application(args), args)
            server.run(sockets=[listener])
            return 0 if server.started else 1
    except KeyboardInterrupt:
        return 0
    except (OSError, sqlite3.Error, StoreError) as error:
        print(f'Start fehlgeschlagen: {error}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())

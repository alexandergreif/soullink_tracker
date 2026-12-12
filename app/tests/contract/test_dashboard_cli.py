"""CLI policy and startup sequencing. All listeners and browser launches are doubles."""
import asyncio
from types import SimpleNamespace
from unittest.mock import Mock, MagicMock

import pytest
import httpx

from app import run_dashboard as cli


@pytest.mark.parametrize('arguments', [
    ['--private-ip', '0.0.0.0'], ['--private-ip', '8.8.8.8'], ['--private-ip', '10.0.0.0/8'],
    ['--private-ip', '172.32.0.1'], ['--private-ip', '100.128.0.1'], ['--private-ip', '::'],
    ['--private-ip', 'host.example.org'], ['--private-ip', '169.254.0.1'],
    ['--private-ip', '192.168.0.1', '--base-url', 'https://tracker.example.org'],
    ['--private-ip', '--service'], ['--port', '80'], ['--port', '65536'],
    ['--base-url', 'http://example.org'], ['--base-url', 'https://example.org/sub'],
    ['--base-url', 'https://secret@example.org'], ['--base-url', 'https://example.org?x'],
    ['--base-url', 'https://example.org#reset'], ['--base-url', 'https://*.example.org'],
    ['--base-url', 'https://example.org:65536'], ['--base-url', 'https://example.org:0'],
    ['--base-url', 'https://example.org', '--open'], ['--service', '--admin-reset'],
    ['--service', '--bootstrap-only'], ['--service', '--open'],
])
def test_reject_unsafe_addresses_and_incompatible_modes(arguments):
    with pytest.raises(SystemExit) as exc:
        cli.options(arguments)
    assert exc.value.code == 2


def test_default_config_and_proxy_trust():
    args = cli.options([])
    assert (args.host, args.base_url, args.port) == ('127.0.0.1', 'http://127.0.0.1:8765', 8765)
    assert not args.open and not args.proxy
    assert not cli.DashboardServer(Mock(), args).config.proxy_headers
    args = cli.options(['--base-url', 'https://Tracker.example.org:443/', '--port', '9810', '--service'])
    assert (args.host, args.base_url) == ('127.0.0.1', 'https://tracker.example.org')
    config = cli.DashboardServer(Mock(), args).config
    assert config.host == '127.0.0.1' and config.port == 9810
    assert config.proxy_headers and config.forwarded_allow_ips == '127.0.0.1'
    assert config.workers == 1 and not config.access_log


@pytest.mark.parametrize('ip', ['10.0.0.7', '172.31.0.42', '192.168.1.1', '100.64.0.1'])
def test_private_mode_binds_one_numeric_address_and_never_uses_proxy_headers(ip, monkeypatch):
    monkeypatch.setattr('builtins.input', lambda _: ip)
    args = cli.options(['--private-ip'])
    assert args.host == ip
    assert args.base_url == f'http://{ip}:8765'
    config = cli.DashboardServer(Mock(), args).config
    assert config.host == ip and not config.proxy_headers


def test_busy_port_never_opens_browser_or_creates_application(monkeypatch, capsys):
    listener = MagicMock()
    listener.bind.side_effect = OSError()
    factory = Mock(return_value=MagicMock(__enter__=Mock(return_value=listener)))
    monkeypatch.setattr(cli.socket, 'socket', factory)
    build, open_tab = Mock(), Mock()
    monkeypatch.setattr(cli, '_application', build)
    monkeypatch.setattr(cli.webbrowser, 'open', open_tab)
    assert cli.main(['--open']) == 1
    listener.bind.assert_called_once_with(('127.0.0.1', 8765))
    build.assert_not_called()
    open_tab.assert_not_called()
    assert 'nicht verfügbar' in capsys.readouterr().err


@pytest.mark.parametrize('mode,ready,setup', [
    ('--open', False, False), ('--open', True, False), ('--open', True, True), ('--service', True, True),
])
def test_only_open_after_successful_start_and_no_service_secrets(monkeypatch, capsys, mode, ready, setup):
    auth = Mock()
    auth.bootstrap.return_value = 'setup-placeholder' if setup else None
    app = SimpleNamespace(state=SimpleNamespace(auth=auth))
    calls = []

    async def start(server, sockets=None):
        auth.bootstrap.assert_not_called()
        calls.append('startup')
        server.started = ready

    def open_browser(url):
        calls.append(url)
        return True

    monkeypatch.setattr(cli.uvicorn.Server, 'startup', start)
    monkeypatch.setattr(cli.webbrowser, 'open', open_browser)
    server = cli.DashboardServer(app, cli.options([mode]))
    asyncio.run(server.startup())
    output = capsys.readouterr().out
    if mode == '--service' or not ready:
        auth.bootstrap.assert_not_called()
        assert 'setup-placeholder' not in output
        assert calls == ['startup']
    else:
        auth.bootstrap.assert_called_once_with()
        url = 'http://127.0.0.1:8765' + ('/#setup=setup-placeholder' if setup else '')
        assert calls == ['startup', url]
        assert url in output


def test_console_codes_use_custom_database_and_no_listener(tmp_path, monkeypatch, capsys):
    path = tmp_path / 'isolated.sqlite3'
    args = ['--database', str(path), '--base-url', 'https://example.org']
    start = Mock(side_effect=AssertionError('unexpected server start'))
    monkeypatch.setattr(cli.DashboardServer, 'run', start)
    auth = Mock()
    auth.bootstrap.return_value = 'host-setup'
    auth.admin_reset.return_value = 'host-reset'
    app = SimpleNamespace(state=SimpleNamespace(auth=auth))
    build = Mock(return_value=app)
    monkeypatch.setattr(cli, '_application', build)
    assert cli.main([*args, '--bootstrap-only']) == 0
    assert 'https://example.org/#setup=host-setup' in capsys.readouterr().out
    assert build.call_args.args[0].database == path
    assert cli.main([*args, '--admin-reset']) == 0
    assert 'https://example.org/#join=host-reset' in capsys.readouterr().out
    start.assert_not_called()


def test_cli_and_proxy_serve_real_asgi_only_trusting_the_local_peer(tmp_path, capsys):
    """Run the actual app plus Uvicorn middleware in memory, without a TCP listener."""
    origin = 'https://tracker.example.org'
    flags = ['--database', str(tmp_path / 'proxy.sqlite3'), '--base-url', origin]
    assert cli.main([*flags, '--bootstrap-only']) == 0
    code = capsys.readouterr().out.split('/#setup=')[-1].strip()
    opts = cli.options([*flags, '--service'])
    app = cli._application(opts)
    server = cli.DashboardServer(app, opts)
    server.config.load()

    async def request(peer, route, payload):
        transport = httpx.ASGITransport(app=server.config.loaded_app, client=(peer, 12345))
        headers = {'Origin': origin, 'X-Forwarded-Proto': 'https', 'X-Forwarded-For': '192.0.2.1'}
        async with httpx.AsyncClient(transport=transport, base_url='http://tracker.example.org') as client:
            return await client.post(route, json=payload, headers=headers)

    account = {'username': 'Glutpfote', 'password': 'Eine lange Testphrase', 'code': code}
    assert asyncio.run(request('192.0.2.2', '/api/setup', account)).status_code == 403
    reply = asyncio.run(request('127.0.0.1', '/api/setup', account))
    assert reply.json() == {'username': 'Glutpfote'}
    assert 'Secure' in reply.headers['set-cookie']
    assert cli.main([*flags, '--admin-reset']) == 0
    code = capsys.readouterr().out.split('/#join=')[-1].strip()
    reset = asyncio.run(request('127.0.0.1', '/api/join', {'code': code, 'password': 'Neue Testphrase'}))
    assert reset.json() == {'username': 'Glutpfote'}

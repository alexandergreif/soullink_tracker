"""Exercise actual FastAPI routes, scrypt and isolated SQLite databases."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import sqlite3

import pytest
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient

from app.src.services import auth as auth_module
from app.src.services.auth import Auth
from app.src.services.dashboard_store import DashboardStore, StoreError


PASSWORD = 'Test für einen langen Abend'
HOST = {'username': 'Glutpfote', 'password': PASSWORD}
GUEST = {'username': 'Sam', 'password': PASSWORD}


def service(path, url='http://testserver'):
    app = FastAPI()
    auth = Auth(DashboardStore(path), url)
    auth.install(app)

    @app.exception_handler(StoreError)
    def error(_req, exc):
        return JSONResponse({'detail': exc.message}, status_code=exc.status)

    app.get('/me')(auth.viewer)
    return app, auth


def setup(client, auth):
    reply = client.post('/api/setup', json={**HOST, 'code': auth.bootstrap()})
    assert reply.json() == {'username': HOST['username']}
    return reply


def invite_guest(owner, guest):
    reply = owner.post('/api/accounts', json={'username': 'Sam'}).json()
    assert reply['url'].startswith('http://testserver/#join=')
    pending = owner.get('/api/accounts').json()[-1]
    assert not pending['active']
    code = reply['url'].split('=')[-1]
    payload = {'password': PASSWORD, 'code': code}
    assert guest.post('/api/join', json=payload).json() == {'username': 'Sam'}
    assert guest.post('/api/join', json=payload).status_code == 403
    return pending['id']


def test_host_setup_once_login_session_restart_and_logout(tmp_path):
    path = tmp_path / 'test.db'
    app, auth = service(path)
    client = TestClient(app)
    assert auth.setup_required()
    assert client.get('/api/accounts').status_code == 401
    assert client.post('/api/accounts', json={'username': 'Tim'}).status_code == 401
    with pytest.raises(StoreError):
        auth.admin_reset()
    stale, code = auth.bootstrap(), auth.bootstrap()
    assert client.post('/api/setup', json={**HOST, 'code': stale}).status_code == 403
    assert client.post('/api/join', json={'password': PASSWORD, 'code': code}).status_code == 403
    payload = {**HOST, 'code': code}
    assert client.post('/api/setup', json=dict(payload, password='short')).status_code == 422
    assert client.post('/api/setup', json=dict(payload, username='J')).status_code == 422
    assert client.post('/api/setup', json=dict(payload, username='J'*25)).status_code == 422
    assert client.post('/api/setup', json=dict(payload, password='x'*129)).status_code == 422
    reply = client.post('/api/setup', json=payload)
    assert reply.status_code == 200 and not auth.setup_required()
    cookie = reply.headers['set-cookie'].lower()
    assert 'httponly' in cookie and 'samesite=strict' in cookie and 'max-age=' in cookie
    assert client.post('/api/setup', json=payload).status_code == 403
    restarted, restart_auth = service(path)
    assert restart_auth.bootstrap() is None
    again = TestClient(restarted, cookies=client.cookies)
    assert again.get('/me').json()['admin'] is True
    assert again.post('/api/logout').status_code == 200
    assert client.get('/me').json() is None
    assert client.post('/api/login', json={**HOST, 'password': 'falsches passwort'}).status_code == 401
    assert client.post('/api/login', json={**HOST, 'username': '  GLutPfOte '}).json() == {'username': 'Glutpfote'}
    assert client.post('/api/accounts', json={'username': 'glutpfote'}).status_code == 409


def test_guest_scope_and_bound_revocable_devices(tmp_path):
    app, auth = service(tmp_path / 'test.db')
    host, guest = TestClient(app), TestClient(app)
    setup(host, auth)
    guest_id = invite_guest(host, guest)
    host_id = host.get('/me').json()['id']
    assert guest.get('/me').json() == {'username': 'Sam', 'admin': False, 'id': guest_id}
    assert guest.get('/api/accounts').json() == [
        {'id': guest_id, 'username': 'Sam', 'active': True, 'devices': [],
         'suspended': False, 'invite_expires_at': None},
    ]
    assert guest.post('/api/accounts', json={'username': 'Tim'}).status_code == 403
    assert guest.post(f'/api/accounts/{guest_id}/invite').status_code == 403
    assert host.post(f'/api/accounts/{host_id}/invite').status_code == 403

    for account_id, owner in ((host_id, host), (guest_id, guest)):
        code = auth.pair_code(account_id, 'runA', 'trainerA')
        payload = {'code': code, 'name': 'Laptop'}
        assert guest.post('/api/pair', json={**payload, 'run_id': 'runB'}).status_code == 422
        paired = TestClient(app).post('/api/pair', json=payload).json()
        token = paired.pop('token')
        assert paired == {'account_id': account_id, 'player_id': 'trainerA', 'run_id': 'runA'}
        assert guest.post('/api/pair', json=payload).status_code == 403
        with auth.store.connection() as db:
            assert auth.device(db, token) == paired
            backup = '\n'.join(db.iterdump())
            assert all(value not in backup for value in (PASSWORD, token, code, owner.cookies[auth.cookie]))
        account = next(a for a in host.get('/api/accounts').json() if a['id'] == account_id)
        device, = account['devices']
        assert set(device) == {'id', 'name', 'created_at', 'run_id', 'player_id', 'last_seen', 'online'}
        assert device['name'] == 'Laptop' and device['last_seen'] is None and not device['online']
        path = f"/api/devices/{device['id']}"
        if owner is host:
            assert guest.delete(path).status_code == 404
        assert owner.delete(path).status_code == 200
        with auth.store.connection() as db, pytest.raises(StoreError):
            auth.device(db, token)


def test_reset_only_takes_effect_on_redemption_revoking_all_credentials(tmp_path):
    app, auth = service(tmp_path / 'test.db')
    host, guest, other = TestClient(app), TestClient(app), TestClient(app)
    setup(host, auth)
    guest_id = invite_guest(host, guest)
    assert other.post('/api/login', json=GUEST).status_code == 200
    pair = auth.pair_code(guest_id, 'run1', 'trainer1')
    token = guest.post('/api/pair', json={'code': pair, 'name': 'Laptop'}).json()['token']
    pending = auth.pair_code(guest_id, 'run2', 'trainer2')
    issue_url = f'/api/accounts/{guest_id}/invite'
    first, second = [host.post(issue_url).json()['url'].split('=')[-1] for _ in range(2)]
    new_password = 'Noch ein langes Testpasswort'
    fresh = TestClient(app)
    assert fresh.post('/api/join', json={'code': first, 'password': new_password}).status_code == 403
    assert other.get('/me').json()['id'] == guest_id
    with auth.store.connection() as db:
        assert auth.device(db, token)['account_id'] == guest_id
    assert fresh.post('/api/join', json={'code': second, 'password': new_password}).status_code == 200
    assert fresh.get('/me').json()['id'] == guest_id
    assert guest.get('/me').json() is None and other.get('/me').json() is None
    assert host.get('/me').json()['admin'] is True
    assert guest.post('/api/login', json=GUEST).status_code == 401
    assert guest.post('/api/login', json={**GUEST, 'password': new_password}).status_code == 200
    assert guest.post('/api/pair', json={'code': pending, 'name': 'Laptop'}).status_code == 403
    with auth.store.connection() as db, pytest.raises(StoreError):
        auth.device(db, token)

    reset_host = auth.admin_reset()
    assert host.get('/me').json()['admin'] is True
    assert other.post('/api/join', json={'code': reset_host, 'password': new_password}).status_code == 200
    assert other.get('/me').json()['admin'] is True
    assert host.get('/me').json() is None


def test_expiry_secure_cookie_and_rate_limit_survive_restart(tmp_path, monkeypatch):
    stamp = 2500000000
    monkeypatch.setattr(auth_module, 'time', lambda: stamp)
    path, url = tmp_path / 'test.db', 'https://testserver'
    app, auth = service(path, url)
    host = TestClient(app, base_url=url)
    code = auth.bootstrap()
    stamp += 1800
    assert host.post('/api/setup', json={**HOST, 'code': code}).status_code == 403
    reply = setup(host, auth)
    assert 'Secure' in reply.headers['set-cookie'] and auth.cookie.startswith('__Host-')
    pair = auth.pair_code(host.get('/me').json()['id'], 'run1', 'trainer1')
    join = host.post('/api/accounts', json={'username': 'Sam'}).json()['url'].split('=')[-1]
    stamp += 900
    assert host.post('/api/pair', json={'code': pair, 'name': 'Laptop'}).status_code == 403
    stamp += 900
    assert host.post('/api/join', json={'code': join, 'password': PASSWORD}).status_code == 403
    stamp += 7 * 86400
    assert host.get('/me').json() is None
    for _ in range(10):
        assert host.post('/api/pair', json={'code': 'bad', 'name': 'Laptop'}).status_code == 403
    again = TestClient(service(path, url)[0], base_url=url)
    assert again.post('/api/login', json=HOST).status_code == 429
    stamp += 300
    assert again.post('/api/login', json=HOST).status_code == 200


def test_concurrent_code_redemption_has_one_winner(tmp_path):
    app, auth = service(tmp_path / 'test.db')
    host = TestClient(app)
    setup(host, auth)
    code = auth.pair_code(host.get('/me').json()['id'], 'run1', 'trainer1')

    def redeem(i):
        return TestClient(app).post('/api/pair', json={'code': code, 'name': str(i)}).status_code

    with ThreadPoolExecutor(max_workers=4) as pool:
        assert sorted(pool.map(redeem, range(4))) == [200, 403, 403, 403]
    assert len(host.get('/api/accounts').json()[0]['devices']) == 1


def test_suspend_revoke_all_then_resume_requires_new_password_login(tmp_path):
    path = tmp_path / 'test.db'
    app, auth = service(path)
    host, guest, other = TestClient(app), TestClient(app), TestClient(app)
    setup(host, auth)
    gid = invite_guest(host, guest)
    hid = host.get('/me').json()['id']
    assert other.post('/api/login', json=GUEST).status_code == 200
    pair = auth.pair_code(gid, 'runA', 'trainerA')
    token = guest.post('/api/pair', json={'code': pair, 'name': 'Laptop'}).json()['token']
    pending = auth.pair_code(gid, 'runB', 'trainerB')
    url = f'/api/accounts/{gid}'
    reset = host.post(url + '/invite').json()['url'].split('=')[-1]
    saved_cookie = guest.cookies[auth.cookie]
    assert guest.patch(url, json={'suspended': True}).status_code == 403
    assert guest.delete(url + '/invite').status_code == 403
    assert guest.post(f'/api/accounts/{hid}/logout-all').status_code == 403
    assert guest.get('/api/access-log').status_code == 403
    assert TestClient(app).get('/api/access-log').status_code == 401
    assert host.patch(f'/api/accounts/{hid}', json={'suspended': True}).status_code == 403
    assert host.patch(url, json={'suspended': 'false'}).status_code == 422
    assert host.patch(url, json={'suspended': True}).json() == {'ok': True}
    assert host.patch(url, json={'suspended': True}).status_code == 200
    assert guest.get('/me').json() is None and other.get('/me').json() is None
    assert guest.post('/api/login', json=GUEST).status_code == 401
    assert host.post(url + '/invite').status_code == 409
    with pytest.raises(StoreError):
        auth.pair_code(gid, 'runA', 'trainerA')
    restarted, auth = service(path)
    host = TestClient(restarted, cookies=host.cookies)
    guest_info = host.get('/api/accounts').json()[-1]
    assert guest_info['active'] and guest_info['suspended']
    assert guest_info['devices'] == [] and guest_info['invite_expires_at'] is None
    assert host.patch(url, json={'suspended': False}).status_code == 200
    assert guest.get('/me').json() is None and other.get('/me').json() is None
    assert guest.post('/api/join', json={'code': reset, 'password': PASSWORD}).status_code == 403
    assert guest.post('/api/pair', json={'code': pending, 'name': 'Laptop'}).status_code == 403
    with auth.store.connection() as db, pytest.raises(StoreError):
        auth.device(db, token)
    assert guest.post('/api/login', json=GUEST).status_code == 200
    assert guest.get('/me').json()['id'] == gid
    assert guest.post(url + '/logout-all').json() == {'ok': True}
    assert guest.get('/me').json() is None and auth.cookie not in guest.cookies
    log = host.get('/api/access-log')
    for secret in (saved_cookie, token, pair, reset, pending, PASSWORD):
        assert secret not in log.text
    assert all(set(item) == {'action', 'message', 'at'} and datetime.fromisoformat(item['at']).tzinfo
               for item in log.json())
    actions = [item['action'] for item in log.json()]
    assert actions[:3] == ['logout_all', 'login', 'account_resumed']
    assert actions.count('account_suspended') == 1
    assert {'invite_issued', 'device_paired', 'pair_issued', 'login_failed'} <= set(actions)


def test_revoke_invite_and_logout_all_are_scoped(tmp_path, monkeypatch):
    stamp = 2500000000
    monkeypatch.setattr(auth_module, 'time', lambda: stamp)
    app, auth = service(tmp_path / 'test.db')
    host, guest, other = TestClient(app), TestClient(app), TestClient(app)
    setup(host, auth)
    gid = invite_guest(host, guest)
    url = f'/api/accounts/{gid}'
    assert other.post('/api/login', json=GUEST).status_code == 200
    pair = auth.pair_code(gid, 'runA', 'trainerA')
    code = host.post(url + '/invite').json()['url'].split('=')[-1]
    guest_info = host.get('/api/accounts').json()[-1]
    assert datetime.fromisoformat(guest_info['invite_expires_at']).timestamp() == stamp + 1800
    assert host.delete(url + '/invite').status_code == 200
    assert host.get('/api/accounts').json()[-1]['invite_expires_at'] is None
    assert guest.post('/api/join', json={'password': PASSWORD, 'code': code}).status_code == 403
    assert guest.get('/me').json()['id'] == gid
    token = guest.post('/api/pair', json={'code': pair, 'name': 'Laptop'}).json()['token']
    assert host.post(url + '/logout-all').status_code == 200
    assert guest.get('/me').json() is None and other.get('/me').json() is None
    with auth.store.connection() as db:
        assert auth.device(db, token)['account_id'] == gid
    assert host.post(url + '/invite').status_code == 200
    stamp += 1800
    assert host.get('/api/accounts').json()[-1]['invite_expires_at'] is None
    assert host.delete('/api/accounts/missing/invite').status_code == 404
    assert host.post('/api/accounts/missing/logout-all').status_code == 404
    actions = [item['action'] for item in host.get('/api/access-log').json()]
    assert {'logout_all', 'invite_revoked'} <= set(actions)
    host_id = host.get('/me').json()['id']
    assert host.post(f'/api/accounts/{host_id}/logout-all').status_code == 200
    assert host.get('/api/accounts').status_code == 401 and auth.cookie not in host.cookies


def test_heartbeat_updates_only_one_device_and_expires_after_6500_ms(tmp_path, monkeypatch):
    stamp = 2500000000
    monkeypatch.setattr(auth_module, 'time', lambda: stamp)
    app, auth = service(tmp_path / 'test.db')
    host = TestClient(app)
    setup(host, auth)
    hid = host.get('/me').json()['id']

    def devices():
        return {device['name']: device for device in host.get('/api/accounts').json()[0]['devices']}

    keys = {}
    for name in ['A', 'B']:
        payload = {'name': name, 'code': auth.pair_code(hid, 'run1', 'trainer1')}
        keys[name] = host.post('/api/pair', json=payload).json()['token']
    with auth.store.connection() as db:
        auth.touch(db, keys['A'], 'run2', 'trainer2')
    a, b = devices()['A'], devices()['B']
    assert a['online'] and datetime.fromisoformat(a['last_seen']).timestamp() == stamp
    assert a['run_id'] == 'run2' and a['player_id'] == 'trainer2'
    assert b['last_seen'] is None and not b['online'] and b['run_id'] == 'run1'
    stamp += 6.5
    with auth.store.connection() as db:
        auth.touch(db, keys['B'], 'run1', 'trainer1')
    assert not devices()['A']['online'] and devices()['B']['online']
    assert host.delete(f"/api/devices/{b['id']}").status_code == 200
    with auth.store.connection() as db, pytest.raises(StoreError):
        auth.touch(db, keys['B'], 'run1', 'trainer1')
    assert list(devices()) == ['A']
    assert host.get('/api/access-log').json()[0]['action'] == 'device_revoked'


def test_migrate_existing_account_session_and_device_twice(tmp_path):
    path = tmp_path / 'old.db'
    db = sqlite3.connect(path)
    try:
        db.executescript('''
            CREATE TABLE accounts (id TEXT PRIMARY KEY, username TEXT NOT NULL, username_key TEXT NOT NULL UNIQUE,
                admin INTEGER NOT NULL DEFAULT 0, salt BLOB, verifier BLOB);
            CREATE TABLE auth_devices (id TEXT PRIMARY KEY, digest BLOB NOT NULL UNIQUE, account_id TEXT NOT NULL,
                run_id TEXT NOT NULL, player_id TEXT NOT NULL, name TEXT NOT NULL, created_at TEXT NOT NULL);
            CREATE TABLE auth_sessions (digest BLOB PRIMARY KEY, account_id TEXT NOT NULL, expires_at INTEGER NOT NULL);
        ''')
        db.execute('INSERT INTO accounts VALUES (?,?,?,?,?,?)',
                   ('h', 'Glutpfote', 'glutpfote', 1, bytes(16), auth_module._derive(PASSWORD, bytes(16))))
        db.execute('INSERT INTO auth_sessions VALUES (?,?,?)',
                   (auth_module._digest('existing-session'), 'h', int(auth_module.time()) + 3600))
        db.execute('INSERT INTO auth_devices VALUES (?,?,?,?,?,?,?)',
                   ('old-device', auth_module._digest('existing-token'), 'h', 'r', 'p', 'Desktop', '2026-12-01'))
        db.commit()
    finally:
        db.close()
    for _ in range(2):
        app, auth = service(path)
        client = TestClient(app, cookies={auth.cookie: 'existing-session'})
        account, = client.get('/api/accounts').json()
        assert account['active'] and not account['suspended']
        assert account['devices'][0]['id'] == 'old-device'
        assert account['devices'][0]['last_seen'] is None
        with auth.store.connection() as db:
            assert auth.device(db, 'existing-token')['player_id'] == 'p'
    assert TestClient(app).post('/api/login', json=HOST).status_code == 200

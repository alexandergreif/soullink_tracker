"""Abuse limits apply to an installation, even across host sessions."""
from concurrent.futures import ThreadPoolExecutor
import secrets

import pytest
from fastapi.testclient import TestClient

from app.src.main import create_app
from app.src.services import auth


@pytest.fixture
def admin(tmp_path, monkeypatch):
    stamp = [2500000000]
    monkeypatch.setattr(auth, 'time', lambda: stamp[0])
    path = tmp_path / 'isolated.sqlite3'
    app = create_app(path)
    login = dict(username='Hostrolle', password=secrets.token_urlsafe(24))
    with TestClient(app) as host:
        host.post('/api/setup', json=dict(login, code=app.state.auth.bootstrap())).raise_for_status()
        yield host, stamp, path, login


def add(host, number):
    return host.post('/api/accounts', json={'username': f'Platz{number:02}'})


def player_ids(host):
    return [x['id'] for x in host.get('/api/accounts').raise_for_status().json()[1:]]


def link(uid):
    return f'/api/accounts/{uid}/invite'


def check_limit(response, seconds, message):
    assert response.status_code == 429
    assert response.headers['retry-after'] == str(seconds)
    assert message in response.json()['detail'] and 'erneut versuchen' in response.json()['detail']
    assert 'url' not in response.json()


def test_create_limit_global_across_sessions_and_database_restart(admin):
    host, stamp, path, login = admin
    for i in range(6):
        add(host, i).raise_for_status()
    before = host.get('/api/access-log').json()
    check_limit(add(host, 7), 900, 'neue Konten')
    assert len(player_ids(host)) == 6 and host.get('/api/access-log').json() == before
    host.post('/api/logout').raise_for_status()
    assert add(host, 7).status_code == 401
    with TestClient(create_app(path)) as restarted:
        restarted.post('/api/login', json=login).raise_for_status()
        stamp[0] += 899
        check_limit(add(restarted, 7), 1, 'neue Konten')
        stamp[0] += 1
        add(restarted, 7).raise_for_status()
        assert len(player_ids(restarted)) == 7


def test_reissue_limits_do_not_break_redemption_revocation_login_or_pairing(admin):
    host, stamp, path, _ = admin
    first = add(host, 1).json()['url']
    uid, = player_ids(host)
    url = link(uid)
    with TestClient(host.app) as guest:
        assert guest.post(url).status_code == 401
        code = first.split('#join=')[1]
        assert guest.get('/').status_code == 200 and guest.get('/api/runs').status_code == 401
        login = dict(username='Platz01', password=secrets.token_urlsafe(24))
        assert guest.post('/api/login', json=dict(login, password=code)).status_code == 401
        guest.post('/api/join', json=dict(code=code, password=login['password'])).raise_for_status()
        assert guest.post(url).status_code == 403
        assert add(guest, 99).status_code == 403
        second = host.post(url).json()['url'].split('#join=')[1]
        last = host.post(url).json()['url'].split('#join=')[1]
        check_limit(host.post(url), 900, 'dieses Konto')
        assert guest.get('/api/runs').status_code == 200
        pair = host.app.state.auth.pair_code(uid, 'run', 'player')
        assert guest.post('/api/pair',json=dict(code=pair,name='PC')).status_code == 200
        assert guest.post('/api/join', json=dict(code=second,password=login['password'])).status_code == 403
        # A refused reissue leaves the current code usable once.
        body = dict(code=last, password=secrets.token_urlsafe(24))
        guest.post('/api/join', json=body).raise_for_status()
        assert guest.post('/api/join', json=body).status_code == 403
        guest.post('/api/logout').raise_for_status()
        guest.post('/api/login', json=dict(login,password=body['password'])).raise_for_status()
        check_limit(host.post(url), 900, 'dieses Konto')
        stamp[0] += 900
        for _ in range(3):
            host.post(url).raise_for_status()
        host.delete(url).raise_for_status()
        check_limit(host.post(url), 900, 'dieses Konto')
        assert host.get('/api/accounts').json()[1]['invite_expires_at'] is None
        add(host, 2).raise_for_status()
        host.patch('/api/accounts/'+uid,json={'suspended':True}).raise_for_status()
        assert host.post(url).status_code == 409
        assert guest.get('/api/runs').status_code == 401


def test_invite_flood_across_recipients_cannot_create_orphan_account(admin):
    host, stamp, _, _ = admin
    for i in range(4):
        add(host, i).raise_for_status()
    ids = player_ids(host)
    for batch in range(3):
        for uid in ids:
            for _ in range(2 if not batch else 3):
                host.post(link(uid)).raise_for_status()
        check_limit(add(host, 10), 900 if batch < 2 else 84600, 'insgesamt')
        assert player_ids(host) == ids
        stamp[0] += 900
    check_limit(host.post(link(ids[0])), 83700, 'insgesamt')
    stamp[0] += 83700
    add(host, 10).raise_for_status()


def test_daily_account_cap_rolls_forward(admin):
    host, stamp, _, _ = admin
    for i in range(18):
        add(host, i).raise_for_status()
        stamp[0] += 160
    check_limit(add(host, 18), 86400 - 18*160, 'neue Konten')
    stamp[0] += 86400 - 18*160
    add(host, 18).raise_for_status()
    check_limit(add(host, 19), 160, 'neue Konten')


def test_simultaneous_admin_sessions_cannot_exceed_budgets(admin):
    host, _, _, _ = admin

    def request(number, uid=None):
        with TestClient(host.app, cookies=host.cookies) as client:
            response = client.post(link(uid)) if uid else add(client, number)
            return response.status_code

    with ThreadPoolExecutor(max_workers=5) as pool:
        assert sorted(pool.map(request, range(10))) == [200]*6 + [429]*4
        uid = player_ids(host)[0]
        results = list(pool.map(lambda i: request(i, uid), range(6)))
        assert sorted(results) == [200]*2 + [429]*4
    with host.app.state.store.connection() as db:
        assert db.execute('SELECT COUNT(*) FROM auth_issuance').fetchone() == (8,)
        assert db.execute("SELECT COUNT(*) FROM auth_codes WHERE kind='join'").fetchone() == (6,)

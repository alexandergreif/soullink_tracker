"""Private tracker accounts and revocable, player-bound bridge credentials.

Only high-entropy secrets are fast-hashed. Passwords use salted scrypt. A code
is checked and consumed in one SQLite write transaction with its effects.
"""
import hashlib
import secrets
import unicodedata
from datetime import datetime, timezone
from threading import BoundedSemaphore
from time import time
from typing import Annotated
from uuid import uuid4

from fastapi import Request, Response
from pydantic import BaseModel, ConfigDict, StrictBool, StringConstraints

from .dashboard_store import StoreError


_SESSION_SECONDS = 7 * 86400
_HASH_SLOTS = BoundedSemaphore(2)
_SCHEMA = """
CREATE TABLE IF NOT EXISTS accounts (
    id TEXT PRIMARY KEY, username TEXT NOT NULL, username_key TEXT NOT NULL UNIQUE,
    admin INTEGER NOT NULL DEFAULT 0, salt BLOB, verifier BLOB,
    suspended INTEGER NOT NULL DEFAULT 0
);
CREATE UNIQUE INDEX IF NOT EXISTS one_admin ON accounts(admin) WHERE admin = 1;
CREATE TABLE IF NOT EXISTS auth_codes (
    digest BLOB PRIMARY KEY, kind TEXT NOT NULL, account_id TEXT, run_id TEXT, player_id TEXT,
    expires_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS auth_sessions (
    digest BLOB PRIMARY KEY, account_id TEXT NOT NULL, expires_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS auth_devices (
    id TEXT PRIMARY KEY, digest BLOB NOT NULL UNIQUE, account_id TEXT NOT NULL,
    run_id TEXT NOT NULL, player_id TEXT NOT NULL, name TEXT NOT NULL, created_at TEXT NOT NULL,
    last_seen_ms INTEGER
);
CREATE TABLE IF NOT EXISTS auth_attempts (
    id TEXT PRIMARY KEY, source BLOB NOT NULL, principal BLOB, expires_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS auth_issuance (
    recipient TEXT NOT NULL, issued_at INTEGER NOT NULL, new_account INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS auth_access_log (
    id INTEGER PRIMARY KEY, action TEXT NOT NULL, message TEXT NOT NULL, at TEXT NOT NULL
);
"""

_Password = Annotated[str, StringConstraints(min_length=12, max_length=128)]
_Code = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)]


class _Payload(BaseModel):
    model_config = ConfigDict(extra='forbid')


class _Account(_Payload):
    username: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=24)]


class _Suspension(_Payload):
    suspended: StrictBool


class _Login(_Account):
    password: _Password


class _Setup(_Login):
    code: _Code


class _Join(_Payload):
    code: _Code
    password: _Password


class _Pair(_Payload):
    code: _Code
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]


def _key(username):
    return unicodedata.normalize('NFKC', username).casefold()


def _digest(token):
    return hashlib.sha256(token.encode('utf-8')).digest()


def _iso(seconds):
    return datetime.fromtimestamp(seconds, timezone.utc).isoformat(timespec='milliseconds')


def _audit(db, action, message):
    # Never record request bodies, raw codes, session cookies or device tokens.
    db.execute('INSERT INTO auth_access_log (action,message,at) VALUES (?,?,?)',
               (action, message, _iso(time())))


def _reserve_invite(db, recipient, new_account):
    """Reserve one activation or reset in the caller's BEGIN IMMEDIATE transaction.

    The instance has one host. Limits follow that host across sessions and IPs.
    Keep the small sliding windows independent of any currently valid codes.
    """
    now = int(time())
    db.execute('DELETE FROM auth_issuance WHERE issued_at<=?', (now - 86400,))
    rows = db.execute('SELECT recipient,issued_at,new_account FROM auth_issuance ORDER BY issued_at').fetchall()
    accounts = [t for _, t, created in rows if created]
    all_links = [t for _, t, _ in rows]
    for_recipient = [t for uid, t, _ in rows if uid == recipient]
    limits = [
        (for_recipient, 3, 900, 'Einmallinks für dieses Konto'),
        (all_links, 12, 900, 'Einmallinks insgesamt'),
        (all_links, 36, 86400, 'Einmallinks insgesamt'),
    ]
    if new_account:
        limits.extend([(accounts, 6, 900, 'neue Konten'), (accounts, 18, 86400, 'neue Konten')])
    # Each list is sorted. The limit-th newest timestamp determines when one
    # more action fits. If multiple windows apply, report the longest wait.
    waits = [(entries[-limit] + window - now, label) for entries, limit, window, label in limits
             if len(entries) >= limit and entries[-limit] + window > now]
    if waits:
        seconds, label = max(waits)
        minutes = (seconds + 59) // 60
        delay = 'einer Minute' if minutes == 1 else f'{minutes} Minuten'
        raise StoreError(429, f'Grenze für {label} erreicht. Bitte in {delay} erneut versuchen. '
                             'Vorhandene Zugänge bleiben unverändert.', retry_after=seconds)
    db.execute('INSERT INTO auth_issuance VALUES (?,?,?)', (recipient, now, int(new_account)))


def _account(db, account_id):
    row = db.execute('SELECT username,admin,suspended FROM accounts WHERE id=?', (account_id,)).fetchone()
    if not row:
        raise StoreError(404, 'Konto nicht gefunden.')
    return row


def _revoke_all(db, account_id):
    db.execute('DELETE FROM auth_sessions WHERE account_id=?', (account_id,))
    db.execute('DELETE FROM auth_devices WHERE account_id=?', (account_id,))
    db.execute('DELETE FROM auth_codes WHERE account_id=?', (account_id,))


def _derive(password, salt):
    # OWASP scrypt profile for a small Windows host, at most 2 concurrent hashes.
    with _HASH_SLOTS:
        return hashlib.scrypt(password.encode('utf-8'), salt=salt, n=2**15, r=8, p=3,
                              dklen=32, maxmem=64 * 1024 * 1024)


def _issue(db, kind, account_id=None, run_id=None, player_id=None):
    # Replacing a pending code does not affect a currently valid password/device.
    db.execute('''DELETE FROM auth_codes WHERE kind=? AND account_id IS ?
                  AND run_id IS ? AND player_id IS ?''', (kind, account_id, run_id, player_id))
    code = secrets.token_urlsafe(24)
    ttl = 900 if kind == 'pair' else 1800
    db.execute('INSERT INTO auth_codes VALUES (?,?,?,?,?,?)',
               (_digest(code), kind, account_id, run_id, player_id, int(time()) + ttl))
    return code


def _check_code(db, code, kind, *, consume=False):
    row = db.execute('''SELECT account_id,run_id,player_id FROM auth_codes
                        WHERE digest=? AND kind=? AND expires_at>?''',
                     (_digest(code), kind, int(time()))).fetchone()
    if not row or (kind != 'setup' and _account(db, row[0])[2]):
        raise StoreError(403, 'Der Code ist ungültig, abgelaufen oder bereits verwendet.')
    if consume:
        db.execute('DELETE FROM auth_codes WHERE digest=?', (_digest(code),))
    return row


class Auth:
    def __init__(self, store, base_url):
        self.store = store
        self.base_url = base_url.rstrip('/')
        self.secure = self.base_url.lower().startswith('https://')
        self.cookie = '__Host-sl_session' if self.secure else 'sl_session'
        with store.connection() as db:
            # Serialize repeated startup of both service and local reset CLI.
            db.executescript('BEGIN IMMEDIATE;\n' + _SCHEMA)
            if 'suspended' not in {row[1] for row in db.execute('PRAGMA table_info(accounts)')}:
                db.execute('ALTER TABLE accounts ADD COLUMN suspended INTEGER NOT NULL DEFAULT 0')
            if 'last_seen_ms' not in {row[1] for row in db.execute('PRAGMA table_info(auth_devices)')}:
                db.execute('ALTER TABLE auth_devices ADD COLUMN last_seen_ms INTEGER')

    def setup_required(self):
        with self.store.connection() as db:
            return not db.execute('SELECT 1 FROM accounts WHERE admin=1').fetchone()

    def bootstrap(self):
        """For CLI startup only. Never return this secret on a public route."""
        with self.store.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            if not db.execute('SELECT 1 FROM accounts WHERE admin=1').fetchone():
                _audit(db, 'setup_issued', 'Konsole · Einrichtungslink erstellt.')
                return _issue(db, 'setup')
        return None

    def admin_reset(self):
        """For local console recovery only. Redemption revokes all old credentials."""
        with self.store.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT id FROM accounts WHERE admin=1').fetchone()
            if not row:
                raise StoreError(409, 'Es gibt noch kein Hostkonto. Zuerst den Tracker einrichten.')
            _audit(db, 'admin_reset_issued', 'Konsole · Wiederherstellung des Hostkontos angefordert.')
            return _issue(db, 'join', row[0])

    def pair_code(self, account_id, run_id, player_id):
        """The caller authorizes this exact player in this run before requesting a code."""
        with self.store.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT username FROM accounts WHERE id=? AND verifier IS NOT NULL AND suspended=0',
                             (account_id,)).fetchone()
            if not row:
                raise StoreError(409, 'Das Konto muss zuerst aktiviert werden.')
            _audit(db, 'pair_issued', f'{row[0]} · Kopplungscode für ein Spielerpaket erstellt.')
            return _issue(db, 'pair', account_id, run_id, player_id)

    @staticmethod
    def device(db, token):
        row = db.execute('''SELECT d.account_id,d.run_id,d.player_id FROM auth_devices d
                            JOIN accounts a ON a.id=d.account_id WHERE d.digest=? AND a.suspended=0''',
                         (_digest(token or ''),)).fetchone()
        if not row:
            raise StoreError(401, 'Gerät unbekannt oder Zugriff widerrufen. Bitte erneut koppeln.')
        return {'account_id': row[0], 'run_id': row[1], 'player_id': row[2]}

    @staticmethod
    def touch(db, token, run_id, player_id):
        """Only after the caller authorizes this account's target, in its transaction."""
        updated = db.execute('''UPDATE auth_devices SET last_seen_ms=?,run_id=?,player_id=?
                                WHERE digest=? AND account_id IN (SELECT id FROM accounts WHERE suspended=0)''',
                             (int(time()*1000), run_id, player_id, _digest(token or '')))
        if updated.rowcount != 1:
            raise StoreError(401, 'Gerät unbekannt oder Zugriff widerrufen. Bitte erneut koppeln.')

    def _viewer(self, db, request):
        token = request.cookies.get(self.cookie)
        if token:
            row = db.execute('''SELECT a.id,a.username,a.admin FROM accounts a
                                JOIN auth_sessions s ON a.id=s.account_id
                                WHERE s.digest=? AND s.expires_at>? AND a.suspended=0''',
                             (_digest(token), int(time()))).fetchone()
            if row:
                return {'id': row[0], 'username': row[1], 'admin': bool(row[2])}
        return None

    def viewer(self, request: Request):
        with self.store.connection() as db:
            return self._viewer(db, request)

    def _require(self, db, request, *, admin=False):
        user = self._viewer(db, request)
        if not user:
            raise StoreError(401, 'Bitte zuerst anmelden.')
        if admin and not user['admin']:
            raise StoreError(403, 'Dafür brauchst du das Hostkonto.')
        return user

    def _attempt(self, request, username=None):
        """Reserve before doing expensive work. Failures survive a process restart."""
        source = _digest(request.client.host if request.client else 'unknown')
        principal = _digest(_key(username)) if username else None
        attempt = str(uuid4())
        with self.store.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            now = int(time())
            db.execute('DELETE FROM auth_sessions WHERE expires_at<=?', (now,))
            db.execute('DELETE FROM auth_codes WHERE expires_at<=?', (now,))
            db.execute('DELETE FROM auth_attempts WHERE expires_at<=?', (now,))
            for column, value in (('source', source), ('principal', principal)):
                if value and db.execute(f'SELECT COUNT(*) FROM auth_attempts WHERE {column}=?',
                                        (value,)).fetchone()[0] >= 10:
                    raise StoreError(429, 'Zu viele Fehlversuche. Bitte fünf Minuten warten.')
            db.execute('INSERT INTO auth_attempts VALUES (?,?,?,?)', (attempt, source, principal, now + 300))
        return attempt

    def _drop_session(self, db, request):
        db.execute('DELETE FROM auth_sessions WHERE digest=?',
                   (_digest(request.cookies.get(self.cookie, '')),))

    def _open_session(self, db, request, response, account_id, attempt):
        self._drop_session(db, request)
        token = secrets.token_urlsafe(32)
        db.execute('DELETE FROM auth_attempts WHERE id=?', (attempt,))
        db.execute('INSERT INTO auth_sessions VALUES (?,?,?)',
                   (_digest(token), account_id, int(time()) + _SESSION_SECONDS))
        response.set_cookie(self.cookie, token, max_age=_SESSION_SECONDS, httponly=True,
                            secure=self.secure, samesite='strict', path='/')
        username = db.execute('SELECT username FROM accounts WHERE id=?', (account_id,)).fetchone()[0]
        return {'username': username}

    def _activate(self, request, response, data, kind):
        attempt = self._attempt(request)
        with self.store.connection() as db:
            _check_code(db, data.code, kind)
        # Keep password hashing outside the write lock so incoming encounters can commit.
        salt = secrets.token_bytes(16)
        verifier = _derive(data.password, salt)
        with self.store.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            account_id, _, _ = _check_code(db, data.code, kind, consume=True)
            if kind == 'setup':
                if db.execute('SELECT 1 FROM accounts WHERE admin=1').fetchone():
                    raise StoreError(409, 'Das Hostkonto ist bereits eingerichtet.')
                account_id = str(uuid4())
                db.execute('INSERT INTO accounts (id,username,username_key,admin) VALUES (?,?,?,1)',
                           (account_id, data.username, _key(data.username)))
            username, reset = db.execute('SELECT username,verifier IS NOT NULL FROM accounts WHERE id=?',
                                         (account_id,)).fetchone()
            db.execute('UPDATE accounts SET salt=?, verifier=? WHERE id=?', (salt, verifier, account_id))
            _revoke_all(db, account_id)
            if reset:
                _audit(db, 'password_reset', f'{username} · Passwort erneuert, alte Zugänge widerrufen.')
            else:
                _audit(db, 'account_activated', f'{username} · Konto aktiviert.')
            return self._open_session(db, request, response, account_id, attempt)

    def _invite(self, db, account_id, username, *, new_account=False):
        _reserve_invite(db, account_id, new_account)
        code = _issue(db, 'join', account_id)
        _audit(db, 'invite_issued', f'Host · Einmallink für {username} erstellt.')
        return {'url': f'{self.base_url}/#join={code}', 'username': username}

    def install(self, application):
        @application.post('/api/setup')
        def setup(data: _Setup, request: Request, response: Response):
            return self._activate(request, response, data, 'setup')

        @application.post('/api/join')
        def join(data: _Join, request: Request, response: Response):
            return self._activate(request, response, data, 'join')

        @application.post('/api/login')
        def login(data: _Login, request: Request, response: Response):
            attempt = self._attempt(request, data.username)
            with self.store.connection() as db:
                row = db.execute('''SELECT id,salt,verifier FROM accounts
                                    WHERE username_key=? AND verifier IS NOT NULL AND suspended=0''',
                                 (_key(data.username),)).fetchone()
            # Do equivalent work for unknown/inactive accounts. Recheck under the
            # write lock so a concurrent password reset cannot resurrect a session.
            candidate = _derive(data.password, row[1] if row else bytes(16))
            if not row or not secrets.compare_digest(candidate, row[2]):
                with self.store.connection() as db:
                    _audit(db, 'login_failed', 'Anmeldung fehlgeschlagen.')
                raise StoreError(401, 'Benutzername oder Passwort stimmt nicht.')
            with self.store.connection() as db:
                db.execute('BEGIN IMMEDIATE')
                if not db.execute('SELECT 1 FROM accounts WHERE id=? AND verifier=? AND suspended=0',
                                  (row[0], candidate)).fetchone():
                    raise StoreError(401, 'Zugang geändert. Bitte erneut anmelden.')
                user = self._open_session(db, request, response, row[0], attempt)
                _audit(db, 'login', f"{user['username']} · Angemeldet.")
                return user

        @application.post('/api/logout')
        def logout(request: Request, response: Response):
            with self.store.connection() as db:
                db.execute('BEGIN IMMEDIATE')
                user = self._viewer(db, request)
                self._drop_session(db, request)
                if user:
                    _audit(db, 'logout', f"{user['username']} · Abgemeldet.")
            response.delete_cookie(self.cookie, path='/', secure=self.secure, httponly=True, samesite='strict')
            return {'ok': True}

        @application.get('/api/accounts')
        def accounts(request: Request):
            with self.store.connection() as db:
                db.execute('BEGIN')
                user = self._require(db, request)
                result = []
                now_ms = int(time()*1000)
                for account_id, username, active, suspended, expires in db.execute(
                    '''SELECT a.id,a.username,a.verifier IS NOT NULL,a.suspended,
                              (SELECT MAX(c.expires_at) FROM auth_codes c
                               WHERE c.kind='join' AND c.account_id=a.id AND c.expires_at>?)
                       FROM accounts a WHERE ? OR a.id=? ORDER BY a.admin DESC, a.username_key''',
                    (now_ms//1000, user['admin'], user['id'])
                ):
                    devices = db.execute('''SELECT id,name,created_at,run_id,player_id,last_seen_ms FROM auth_devices
                                            WHERE account_id=? ORDER BY created_at,id''', (account_id,))
                    result.append({'id': account_id, 'username': username, 'active': bool(active),
                                   'suspended': bool(suspended),
                                   'invite_expires_at': _iso(expires) if expires is not None else None,
                                   'devices': [
                                       {'id': d, 'name': n, 'created_at': t, 'run_id': rid, 'player_id': pid,
                                        'last_seen': _iso(seen/1000) if seen is not None else None,
                                        'online': seen is not None and 0 <= now_ms-seen < 6500}
                                       for d, n, t, rid, pid, seen in devices
                                   ]})
                return result

        @application.post('/api/accounts')
        def add_account(data: _Account, request: Request):
            with self.store.connection() as db:
                db.execute('BEGIN IMMEDIATE')
                self._require(db, request, admin=True)
                name_key = _key(data.username)
                if db.execute('SELECT 1 FROM accounts WHERE username_key=?', (name_key,)).fetchone():
                    raise StoreError(409, 'Dieser Benutzername ist bereits vergeben.')
                account_id = str(uuid4())
                db.execute('INSERT INTO accounts (id,username,username_key) VALUES (?,?,?)',
                           (account_id, data.username, name_key))
                _audit(db, 'account_created', f'Host · Konto für {data.username} angelegt.')
                return self._invite(db, account_id, data.username, new_account=True)

        @application.post('/api/accounts/{account_id}/invite')
        def invite(account_id: str, request: Request):
            with self.store.connection() as db:
                db.execute('BEGIN IMMEDIATE')
                self._require(db, request, admin=True)
                username, admin, suspended = _account(db, account_id)
                if admin:
                    raise StoreError(403, 'Das Hostpasswort lässt sich nur an der lokalen Konsole zurücksetzen.')
                if suspended:
                    raise StoreError(409, 'Bitte zuerst das Konto freigeben.')
                return self._invite(db, account_id, username)

        @application.delete('/api/accounts/{account_id}/invite')
        def cancel_invite(account_id: str, request: Request):
            with self.store.connection() as db:
                db.execute('BEGIN IMMEDIATE')
                self._require(db, request, admin=True)
                username, _, _ = _account(db, account_id)
                removed = db.execute("DELETE FROM auth_codes WHERE account_id=? AND kind='join'", (account_id,))
                if removed.rowcount:
                    _audit(db, 'invite_revoked', f'Host · Einmallink für {username} widerrufen.')
                return {'ok': True}

        @application.patch('/api/accounts/{account_id}')
        def suspend(account_id: str, data: _Suspension, request: Request):
            with self.store.connection() as db:
                db.execute('BEGIN IMMEDIATE')
                self._require(db, request, admin=True)
                username, admin, suspended = _account(db, account_id)
                if admin:
                    raise StoreError(403, 'Das Hostkonto kann nicht gesperrt werden.')
                if bool(suspended) == data.suspended:
                    return {'ok': True}
                db.execute('UPDATE accounts SET suspended=? WHERE id=?', (data.suspended, account_id))
                if data.suspended:
                    _revoke_all(db, account_id)
                    _audit(db, 'account_suspended', f'Host · {username} gesperrt. Sitzungen, Geräte und Codes widerrufen.')
                else:
                    _audit(db, 'account_resumed', f'Host · {username} wieder freigegeben.')
                return {'ok': True}

        @application.post('/api/accounts/{account_id}/logout-all')
        def logout_all(account_id: str, request: Request, response: Response):
            with self.store.connection() as db:
                db.execute('BEGIN IMMEDIATE')
                user = self._require(db, request)
                if user['id'] != account_id and not user['admin']:
                    raise StoreError(403, 'Du darfst nur deine eigenen Sitzungen beenden.')
                username, _, _ = _account(db, account_id)
                db.execute('DELETE FROM auth_sessions WHERE account_id=?', (account_id,))
                if user['id'] == account_id:
                    response.delete_cookie(self.cookie, path='/', secure=self.secure, httponly=True, samesite='strict')
                _audit(db, 'logout_all', f"{user['username']} · Alle Browsersitzungen von {username} beendet.")
                return {'ok': True}

        @application.get('/api/access-log')
        def access_log(request: Request):
            with self.store.connection() as db:
                db.execute('BEGIN')
                self._require(db, request, admin=True)
                return [{'action': a, 'message': m, 'at': t} for a, m, t in db.execute(
                    'SELECT action,message,at FROM auth_access_log ORDER BY id DESC'
                )]

        @application.post('/api/pair')
        def pair(data: _Pair, request: Request):
            attempt = self._attempt(request)
            with self.store.connection() as db:
                db.execute('BEGIN IMMEDIATE')
                account_id, run_id, player_id = _check_code(db, data.code, 'pair', consume=True)
                token = secrets.token_urlsafe(32)
                device_id = str(uuid4())
                db.execute('''INSERT INTO auth_devices (id,digest,account_id,run_id,player_id,name,created_at)
                              VALUES (?,?,?,?,?,?,?)''',
                           (device_id, _digest(token), account_id, run_id, player_id, data.name, _iso(time())))
                db.execute('DELETE FROM auth_attempts WHERE id=?', (attempt,))
                username, _, _ = _account(db, account_id)
                _audit(db, 'device_paired', f'{username} · Gerät {device_id[:8]} gekoppelt.')
                return {'token': token, 'account_id': account_id, 'run_id': run_id, 'player_id': player_id}

        @application.delete('/api/devices/{device_id}')
        def revoke(device_id: str, request: Request):
            with self.store.connection() as db:
                db.execute('BEGIN IMMEDIATE')
                user = self._require(db, request)
                owner = db.execute('''SELECT a.username FROM auth_devices d JOIN accounts a ON a.id=d.account_id
                                      WHERE d.id=? AND (? OR d.account_id=?)''',
                                   (device_id, user['admin'], user['id'])).fetchone()
                if not owner:
                    raise StoreError(404, 'Gerät nicht gefunden.')
                db.execute('DELETE FROM auth_devices WHERE id=?', (device_id,))
                _audit(db, 'device_revoked',
                       f"{user['username']} · Zugriff von Gerät {device_id[:8]} für {owner[0]} widerrufen.")
                return {'ok': True}

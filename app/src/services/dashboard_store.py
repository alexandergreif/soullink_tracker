"""One SQLite transaction per change. Raw device observations are append-only."""

import json
import sqlite3
from copy import deepcopy
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from time import time_ns
from uuid import uuid4, uuid5, NAMESPACE_URL

from ..dashboard_locations import PLACE_BY_ID
from .rules_engine import project

SPECIES = json.loads((Path(__file__).resolve().parents[2] / 'web' / 'species-de.json').read_text(encoding='utf-8'))
METHODS = {'starter':'Starter','land':'Land','fish':'Angeln','surf':'Surfen'}
STATE = {'open':'offen','active':'einsatzbereit','lost':'verloren','dead':'tot','blocked':'blockiert'}
DECISION = {'valid':'verbindlich','closed':'belegt','void':'storniert','duplicate':'Duplikat','conflict':'Konflikt'}
RESULT = {'caught':'gefangen','ko':'K. o.','run':'Flucht','encountered':'im Kampf','failed':'gescheitert'}


def describe_changes(old, new):
    """Compare the exact same projection used for the write, including downstream effects."""
    messages = []
    players = {p['id']:p['name'] for p in new['players']}

    def label(e):
        return f"{PLACE_BY_ID[e['place_id']]['name']} · {METHODS[e['method']]}"

    def summary(e):
        species = SPECIES.get(str(e['current_species_id']), '?')
        flags = ' · 0 KP' if e.get('fainted_ms') else ''
        return (f"{label(e)} · {species} Lv. {e['level']} · {DECISION[e['decision']]} · "
                f"{RESULT[e['status']]}{flags}")

    seen = {e['id']:summary(e) for e in old['encounters']}
    for e in new['encounters']:
        then, now = seen.get(e['id'],'kein Eintrag'), summary(e)
        if then != now:
            messages.append(f"{players[e['player_id']]} · {then} → {now}")
    links = lambda run: {(label(item)):STATE[item['state']] for item in run['links']}
    before, after = links(old), links(new)
    for key in sorted(before.keys() | after.keys()):
        if before.get(key) != after.get(key):
            messages.append(f"Link {key} · {before.get(key, 'frei')} → {after.get(key,'frei')}")
    locks = lambda run: {x['lock_id']:x for x in run['locks']}
    before, after = locks(old), locks(new)
    for key in sorted(before.keys() | after.keys()):
        if before.get(key) == after.get(key):
            continue
        x = after.get(key) or before[key]
        scope = 'Art' if x['family_id']==133 else 'Familie von'
        name = SPECIES.get(str(x['species_id']), '?')
        owner = lambda d: players[d[key]['player_id']] if key in d else 'frei'
        messages.append(f"Sperre · {scope} {name} · {owner(before)} → {owner(after)}")
    if len(new['pending']) != len(old['pending']):
        messages.append(f"Offene Zuordnungen · {len(old['pending'])} → {len(new['pending'])}")
    return messages or ['Keine Änderung an Entscheidungen, Sperren oder Links.']


class StoreError(Exception):
    def __init__(self, status, message, *, retry_after=None):
        self.status = status
        self.message = message
        self.retry_after = retry_after
        super().__init__(message)


def now():
    return datetime.now(timezone.utc).isoformat(timespec='milliseconds')


def identifier():
    return str(uuid4())


def record(run, action, message, **details):
    run['log'].insert(0, {'id': identifier(), 'action': action, 'message': message, 'at': now(), **details})



def player_for(run, player_id):
    player = next((p for p in run['players'] if p['id'] == player_id), None)
    if player is None:
        raise StoreError(404, 'Dieser Spieler gehört nicht zu diesem Run.')
    return player


def require_lobby(run):
    if run['phase'] != 'lobby':
        raise StoreError(409, 'Die Spielerliste kann nur vor dem Run-Start geändert werden.')


def require_active(run):
    if run['phase'] != 'active':
        raise StoreError(409, 'Starte zuerst den Run in der Lobby.')


def millis():
    return time_ns() // 1_000_000


def member(run, user):
    return next((p for p in run['players'] if p.get('account_id') == user['id']
                 or (user['admin'] and p['role'] == 'host')), None)


def check_account(db, run, account_id):
    if not account_id:
        return
    account = db.execute('SELECT suspended FROM accounts WHERE id=?', (account_id,)).fetchone()
    if not account:
        raise StoreError(404, 'Unbekanntes Konto.')
    if account[0]:
        raise StoreError(409, 'Dieses Konto ist gesperrt. Bitte zuerst in den Konten freigeben.')
    if any(p.get('account_id') == account_id for p in run['players']):
        raise StoreError(409, 'Dieses Konto ist schon dabei.')


def check_encounter(run, candidate):
    player_for(run, candidate['player_id'])
    if candidate['place_id'] not in PLACE_BY_ID:
        raise StoreError(422, 'Unbekannter Ort. Bitte Zuordnung prüfen.')
    if candidate['method'] == 'starter':
        candidate.update(place_id='newbark', status='caught')
    if candidate.get('pokemon_id'):
        candidate['pokemon_id'] = candidate['pokemon_id'].upper()


def upgrade(run, admin_id=None):
    """Old JSON stays intact on disk until the first actual change."""
    if run.get('schema') == 2:
        return run
    run['schema'] = 2
    run.update(links=[], locks=[], pending=[])
    run['rules'].update(dupes=True, surf_separate=True)
    for p in run['players']:
        p['account_id'] = admin_id if p['role'] == 'host' else None
    for i, e in enumerate(run['encounters']):
        e['method'] = 'land'
        e['started_ms'] = int(datetime.fromisoformat(e['created_at']).timestamp()*1000) + i % 1000
        if e['status'] != 'encountered':
            e['ended_ms'] = max(e['started_ms'], int(datetime.fromisoformat(e['updated_at']).timestamp()*1000))
    return project(run)


def reconcile(db, run):
    """Match late results by battle, and party deaths by player and PID.

    Corrected fields win over a replay of the original observation. The source
    events are never edited. An unmatched observation is visible to the host.
    """
    encounters = run['encounters']
    by_battle = {(e['player_id'], e['battle_id']): e for e in encounters if e.get('battle_id')}
    pending = []
    for e in encounters:
        e['evolutions'] = []
        override = e.get('evolution_override')
        if override and override['species_id'] != 133:
            e['evolutions'].append(override)
        if 'faint_override' not in e:
            e.pop('fainted_ms', None)
    for raw, at in db.execute(
        """SELECT payload,at_ms FROM device_events WHERE run_id=? AND kind IN ('result','faint','evolution')
           ORDER BY kind DESC,at_ms,event_id""", (run['id'],)
    ):
        obs = json.loads(raw)
        pid = obs['player_id']
        if obs['kind'] == 'result':
            e = by_battle.get((pid, obs['battle_id']))
            if not e or (obs.get('pokemon_id') and obs['pokemon_id'] != e.get('original_pid')):
                pending.append(obs)
            elif not e.get('result_override'):
                e.update(status=obs['status'], ended_ms=max(at, e['started_ms']))
        else:
            candidates = [e for e in encounters if e['player_id'] == pid and not e.get('void')
                          and e.get('pokemon_id') == obs['pokemon_id'] and e['status'] == 'caught'
                          and e['started_ms'] <= at]
            if len(candidates) != 1:
                pending.append(obs)
            else:
                e = candidates[0]
                if obs['kind'] == 'evolution':
                    if not e.get('evolution_override') and e['species_id'] == 133:
                        e['evolutions'].append(dict(species_id=obs['species_id'], at_ms=at))
                elif 'faint_override' not in e:
                    e.setdefault('fainted_ms', max(e.get('ended_ms', e['started_ms']), at))
    run['pending'] = pending
    project(run)


class DashboardStore:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connection() as db:
            db.executescript("""
                PRAGMA journal_mode=DELETE;
                CREATE TABLE IF NOT EXISTS dashboard_runs (id TEXT PRIMARY KEY, data TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS pre_rules_runs (id TEXT PRIMARY KEY, data TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS device_events (
                    run_id TEXT, player_id TEXT, event_id TEXT, kind TEXT, battle TEXT,
                    at_ms INTEGER, payload TEXT NOT NULL, received_ms INTEGER,
                    PRIMARY KEY(run_id,player_id,event_id)
                );
                CREATE UNIQUE INDEX IF NOT EXISTS one_fact
                    ON device_events(run_id,player_id,battle,kind);
                CREATE TABLE IF NOT EXISTS last_signal (
                    run_id TEXT, player_id TEXT, data TEXT, received_ms INTEGER,
                    PRIMARY KEY(run_id,player_id)
                );
            """)

    @contextmanager
    def connection(self):
        db = sqlite3.connect(self.path, timeout=10)
        try:
            with db:
                yield db
        finally:
            db.close()

    @staticmethod
    def read(db, run_id):
        row = db.execute('SELECT data FROM dashboard_runs WHERE id = ?', (run_id,)).fetchone()
        if row is None:
            raise StoreError(404, 'Dieser Run wurde nicht gefunden.')
        run = json.loads(row[0])
        if run.get('schema') != 2 or not run['players'][0].get('account_id'):
            admin = db.execute('SELECT id FROM accounts WHERE admin=1').fetchone()
            upgrade(run, admin[0] if admin else None)
            if admin:
                run['players'][0]['account_id'] = admin[0]
        return run

    def all(self, user, device=False):
        with self.connection() as db:
            rows = db.execute('SELECT data FROM dashboard_runs')
            summaries = []
            for row in rows:
                r = json.loads(row[0])
                p = member(r, user)
                if not p:
                    continue
                summaries.append({
                    'id': r['id'], 'name': r['name'], 'phase': r['phase'], 'slots': r['slots'],
                    'player_count': len(r['players']), 'updated_at': r['updated_at'], 'revision': r['revision']
                } if not device else {
                    'run_id': r['id'], 'name': r['name'], 'phase': r['phase'],
                    'player_id': p['id'], 'game': p['game']
                })
        return summaries if device else sorted(summaries, key=lambda r: (r['updated_at'], r['id']), reverse=True)

    def get(self, run_id, user):
        with self.connection() as db:
            db.execute('BEGIN')
            run = self.read(db, run_id)
            own = member(run, user)
            if not own:
                raise StoreError(404, 'Dieser Run wurde nicht gefunden.')
            run.update(is_host=user['admin'], viewer_id=own['id'])
            heartbeats = {pid: (data, received) for pid, data, received in
                          db.execute('SELECT player_id,data,received_ms FROM last_signal WHERE run_id=?', (run_id,))}
            for p in run['players']:
                data, received = heartbeats.get(p['id'], (None, 0))
                p['connection'] = (dict(json.loads(data), online=True) if millis()-received < 6500
                                   else dict(state='offline', message='Tracker offline', online=False))
            return run

    def save(self, db, run):
        reconcile(db, run)
        run['revision'] += 1
        run['updated_at'] = now()
        db.execute("""INSERT OR IGNORE INTO pre_rules_runs
                      SELECT id,data FROM dashboard_runs WHERE id=? AND json_extract(data,'$.schema') IS NULL""",
                   (run['id'],))
        db.execute('UPDATE dashboard_runs SET data = ? WHERE id = ?', (json.dumps(run, ensure_ascii=False), run['id']))

    def mutate(self, run_id, action, preview=False, expected=None):
        with self.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            run = self.read(db, run_id)
            if expected is not None and expected != run['revision']:
                raise StoreError(409, 'Neue Ereignisse eingetroffen. Bitte die Vorschau erneut prüfen.')
            before = deepcopy(run) if preview else None
            action(run, db)
            if preview:
                reconcile(db, run)
                return {'revision': run['revision'], 'changes': describe_changes(before, run)}
            self.save(db, run)
        return run

    def create(self, data, account_id):
        run = {
            'id': identifier(), 'name': data['name'], 'phase': 'lobby', 'slots': data['slots'],
            'players': [{'id': identifier(), 'account_id': account_id, 'name': data['host_name'], 'game': data['game'], 'role': 'host', 'ready': True}],
            'rules': {'dupes': True, 'legendary': True, 'corrections': True, 'surf_separate': True, **data.get('rules', {})},
            'encounters': [], 'log': [], 'created_at': now(), 'updated_at': now(), 'revision': 1,
        }
        upgrade(run, account_id)
        run['rules'].update(data.get('rules', {}))
        record(run, 'run_created', 'Run erstellt. Die lokale Lobby ist bereit.')
        with self.connection() as db:
            db.execute('INSERT INTO dashboard_runs (id, data) VALUES (?, ?)', (run['id'], json.dumps(run, ensure_ascii=False)))
        return run

    def settings(self, run_id, changes):
        def action(run, db):
            if 'rules' in changes:
                run['rules'].update(changes['rules'])
            if 'name' in changes:
                run['name'] = changes['name']
            record(run, 'settings_updated', 'Run-Einstellungen aktualisiert.', changes=changes)
        return self.mutate(run_id, action)

    def add_player(self, run_id, data):
        def action(run, db):
            require_lobby(run)
            if len(run['players']) >= run['slots']:
                raise StoreError(409, 'Alle Spielerplätze sind bereits belegt.')
            if any(p['name'].casefold() == data['name'].casefold() for p in run['players']):
                raise StoreError(409, 'Dieser Trainername ist im Run bereits vergeben.')
            check_account(db, run, data.get('account_id'))
            run['players'].append(dict(id=identifier(), role='player', ready=False, **data))
            record(run, 'player_added', f"{data['name']} wurde vom Host hinzugefügt.")
        return self.mutate(run_id, action)

    def update_player(self, run_id, player_id, data, user):
        def action(run, db):
            if set(data) != {'account_id'}:
                require_lobby(run)
            player = player_for(run, player_id)
            if not user['admin'] and (player.get('account_id') != user['id'] or 'account_id' in data):
                raise StoreError(403, 'Du kannst nur deinen eigenen Platz bearbeiten.')
            if 'account_id' in data:
                if player.get('account_id'):
                    raise StoreError(409, 'Dieser Platz hat bereits ein Konto.')
                check_account(db, run, data['account_id'])
            if 'name' in data and any(p['id'] != player_id and p['name'].casefold() == data['name'].casefold() for p in run['players']):
                raise StoreError(409, 'Dieser Trainername ist im Run bereits vergeben.')
            player.update(data)
            record(run, 'player_updated', f"{player['name']} · Spielerstatus aktualisiert.", actor=user['username'], changes=data)
        return self.mutate(run_id, action)

    def remove_player(self, run_id, player_id):
        def action(run, db):
            require_lobby(run)
            player = player_for(run, player_id)
            if player['role'] == 'host':
                raise StoreError(409, 'Der Host kann nicht aus dem Run entfernt werden.')
            run['players'].remove(player)
            # A device belongs to an account and can still serve other runs.
            # The deleted slot loses access immediately in ingest() and all().
            for table in ('auth_codes', 'last_signal'):
                db.execute(f'DELETE FROM {table} WHERE run_id=? AND player_id=?', (run_id, player_id))
            db.execute('UPDATE auth_devices SET last_seen_ms=NULL WHERE run_id=? AND player_id=?',
                       (run_id, player_id))
            record(run, 'player_removed', f"{player['name']} wurde aus der Lobby entfernt.")
        return self.mutate(run_id, action)

    def start(self, run_id):
        def action(run, db):
            require_lobby(run)
            if len(run['players']) != run['slots'] or not all(p['ready'] for p in run['players']):
                raise StoreError(409, 'Alle Spielerplätze müssen belegt und als bereit bestätigt sein.')
            for p in run['players']:
                if p.get('account_id') and not db.execute(
                    'SELECT 1 FROM accounts WHERE id=? AND verifier IS NOT NULL AND suspended=0',
                    (p['account_id'],)
                ).fetchone():
                    raise StoreError(409, f"{p['name']} · Konto zuerst aktivieren oder freigeben.")
            run['phase'] = 'active'
            record(run, 'run_started', 'Der Host hat den Run gestartet.')
        return self.mutate(run_id, action)

    def add_encounter(self, run_id, data, preview=False):
        expected = data.pop('expected_revision', None)
        def action(run, db):
            require_active(run)
            if not run['rules']['corrections']:
                raise StoreError(409, 'Manuelle Korrekturen sind deaktiviert.')
            eid = str(uuid5(NAMESPACE_URL, f"{run_id}/manual/{run['revision']}"))
            e = dict(id=eid, source='manual', created_at=now(), updated_at=now(), **data)
            e.setdefault('started_ms', millis())
            check_encounter(run, e)
            if e['status'] != 'encountered':
                e['ended_ms'] = e['started_ms']
            run['encounters'].append(e)
            record(run, 'encounter_added', f"{player_for(run,e['player_id'])['name']} · "
                   f"{PLACE_BY_ID[e['place_id']]['name']} · Begegnung manuell erfasst.",
                   encounter_id=e['id'], changes=data)
        return self.mutate(run_id, action, preview, expected)

    def update_encounter(self, run_id, encounter_id, changes, preview=False):
        expected = changes.pop('expected_revision', None)
        def action(run, db):
            require_active(run)
            if not run['rules']['corrections']:
                raise StoreError(409, 'Manuelle Korrekturen sind deaktiviert.')
            e = next((x for x in run['encounters'] if x['id'] == encounter_id), None)
            if not e:
                raise StoreError(404, 'Diese Begegnung gehört nicht zu diesem Run.')
            before = e.copy()
            note = changes.pop('reason', '')
            fainted = changes.pop('fainted', None)
            evolution = changes.pop('evolution_id', None)
            evolution_time = changes.pop('evolution_ms', None)
            e.update(changes)
            check_encounter(run, e)
            if e['status'] != before['status']:
                e['result_override'] = True
                if e['status'] == 'encountered':
                    e.pop('ended_ms', None)
                elif 'ended_ms' not in e:
                    e['ended_ms'] = millis()
            if e['status'] != 'encountered':
                e['ended_ms'] = max(e.get('ended_ms', e['started_ms']), e['started_ms'])
            if e['status'] != 'caught' and fainted:
                raise StoreError(422, 'Nur ein gefangenes Pokémon kann als gefallen markiert werden.')
            if e['status'] != 'caught':
                e.pop('fainted_ms', None)
                e.pop('faint_override', None)
            elif fainted is not None and fainted != bool(before.get('fainted_ms')):
                e['faint_override'] = fainted
                if fainted:
                    e['fainted_ms'] = max(e['ended_ms'], millis())
                else:
                    e.pop('fainted_ms', None)
            if e.get('fainted_ms'):
                e['fainted_ms'] = max(e['fainted_ms'], e['ended_ms'])
            if e['species_id'] != 133 or e['status'] != 'caught' or evolution == 0:
                e.pop('evolution_override', None)
            elif evolution:
                e['evolution_override'] = dict(species_id=evolution, at_ms=max(evolution_time or millis(), e['ended_ms']))
            e['updated_at'] = now()
            diffs = {k: [before.get(k), e.get(k)] for k in sorted(before.keys() | e.keys())
                     if before.get(k) != e.get(k) and k not in ('updated_at','result_override','faint_override')}
            player = player_for(run, e['player_id'])
            description = ', '.join(f'{k} {x} → {y}' for k,(x,y) in diffs.items())
            record(run, 'encounter_updated', f"{player['name']} · Korrektur · {description} {note}".strip(),
                   encounter_id=e['id'], changes=diffs, note=note)
        return self.mutate(run_id, action, preview, expected)

    def ingest(self, auth, token, obs, offset):
        rid, pid, kind = obs['run_id'], obs['player_id'], obs['kind']
        with self.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            account = auth.device(db, token)['account_id']
            row = db.execute('SELECT 1 FROM dashboard_runs WHERE id=?', (rid,)).fetchone()
            run = self.read(db, rid) if row else None
            p = next((p for p in run['players'] if p.get('account_id') == account), None) if run else None
            if not p or p['id'] != pid:
                raise StoreError(403, 'Gerät und Spielerplatz gehören nicht zum selben Konto.')
            ack = {'ok': True, 'server_ms': millis(), 'phase': run['phase']}
            if kind == 'heartbeat':
                auth.touch(db, token, rid, pid)
                db.execute('INSERT OR REPLACE INTO last_signal VALUES (?,?,?,?)',
                           (rid, pid, json.dumps(obs), millis()))
                return ack
            require_active(run)
            key = obs.get('battle_id', obs['pokemon_id'])
            payload = json.dumps(obs, sort_keys=True)
            existing = db.execute("""SELECT payload FROM device_events
                WHERE run_id=? AND player_id=? AND (event_id=? OR (battle=? AND kind=?))""",
                (rid, pid, obs['event_id'], key, kind)).fetchall()
            if existing:
                if len(existing) == 1 and existing[0][0] == payload:
                    return dict(ack, duplicate=True)
                raise StoreError(422, 'Widersprüchliche Wiederholung. Bitte Verlauf prüfen.')
            at = obs['at_ms'] + offset
            if at > millis()+30000 or at < 0:
                raise StoreError(422, 'Zeitstempel unplausibel. Windows-Uhr prüfen.')
            db.execute('INSERT INTO device_events VALUES (?,?,?,?,?,?,?,?)',
                       (rid,pid,obs['event_id'],kind,key,at,payload,millis()))
            if kind in ('start', 'starter'):
                eid = str(uuid5(NAMESPACE_URL, f'{rid}/{pid}/{key}'))
                e = {k:obs[k] for k in ('battle_id','player_id','pokemon_id','place_id','species_id','level','method')}
                e.update(id=eid, started_ms=at, original_pid=e['pokemon_id'], source='lua',
                         status='encountered', created_at=now(), updated_at=now())
                check_encounter(run, e)
                if kind == 'starter':
                    e['ended_ms'] = at
                run['encounters'].append(e)
            label = {'start':'Begegnung', 'starter':'Starterwahl', 'faint':'0 KP',
                     'result':'Kampfende','evolution':'Evoli-Entwicklung'}[kind]
            detail = {'ko':'K. o.', 'caught':'Gefangen', 'run':'Flucht', 'failed':'Fehlgeschlagen'}.get(
                obs.get('status'), f"Nr. {obs.get('species_id', '?')}")
            record(run, 'lua_' + kind, f"{p['name']} · {label} · {detail}", event_id=obs['event_id'])
            self.save(db, run)
            return ack

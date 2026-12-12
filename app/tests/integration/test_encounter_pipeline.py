"""Private, paired replacement for the old name-only JSON/TDD pipeline.

Verify the full contract with real cookies, an unopened user database and
isolated SQLite transactions. No local file or event can select a stranger.
"""
import io
import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from zipfile import ZipFile

import pytest
from fastapi.testclient import TestClient

from app.src.main import create_app
from app.src.services.dashboard_store import millis

PASSWORD = "soul link test phrase"


def package(client, url, player):
    blob = client.post(url+'/players/'+player+'/package').raise_for_status().content
    with ZipFile(io.BytesIO(blob)) as archive:
        profile = json.loads(archive.read("profile.json"))
        for path in archive.namelist():
            assert path == 'profile.json' or profile['code'].encode() not in archive.read(path)
            assert PASSWORD.encode() not in archive.read(path)
    body = dict(code=profile["code"], name='Test')
    response = client.post('/api/pair', json=body).raise_for_status().json()
    assert client.post('/api/pair', json=body).status_code == 403
    return {'Authorization': 'Bearer ' + response['token']}


@pytest.fixture
def players(tmp_path):
    path = tmp_path / 'test.sqlite3'
    app = create_app(path)
    with TestClient(app) as host, TestClient(app) as guest:
        host.post('/api/setup', json=dict(username='Glutpfote', password=PASSWORD, code=app.state.auth.bootstrap())).raise_for_status()
        invitation = host.post('/api/accounts', json={'username':'Sam'}).raise_for_status().json()
        guest.post('/api/join', json=dict(code=invitation['url'].split('=')[-1], password=PASSWORD)).raise_for_status()
        run = host.post('/api/runs', json=dict(name='Johto', slots=2, host_name='Glutpfote')).raise_for_status().json()
        url = '/api/runs/'+run['id']
        account = guest.get('/api/meta').json()['account_id']
        run = host.post(url+'/players', json=dict(name='Sam',account_id=account,game='SoulSilver')).raise_for_status().json()
        a, b = [p['id'] for p in run['players']]
        guest.patch(url+'/players/'+b,json={'ready':True}).raise_for_status()
        host.post(url+'/start').raise_for_status()
        yield host, guest, path, url, a, b, package(host,url,a), package(guest,url,b)


def fight(url, player, at, number, species=25, place='r29', status='caught', method='land'):
    identity = dict(run_id=url.split('/')[-1], player_id=player, pokemon_id=f'{number:08X}',battle_id=f'b{number}')
    return (dict(identity,kind='start',event_id=f's{number}',at_ms=at,species_id=species,level=10,method=method,place_id=place),
            dict(identity,kind='result',event_id=f'r{number}',at_ms=at+15,status=status))


def send(client, headers, *events):
    for event in events:
        response = client.post('/api/events',headers=headers,json=event)
        assert response.status_code == 200 and response.json()['ok'],response.text


def test_repeated_out_of_order_and_reopened(players):
    host,guest,path,url,a,b,ha,hb = players
    first = fight(url,a,500,1,25)
    second = fight(url,b,600,1,172)
    send(guest,hb,*second)
    assert host.get(url).json()['encounters'][0]['decision']=='valid'
    send(host,ha,first[1])
    assert len(guest.get(url).json()['pending']) == 1
    send(host,ha,first[0],*first)
    run = host.get(url).json()
    assert [e['decision'] for e in run['encounters']]==['valid','duplicate']
    assert run['encounters'][1]['remaining']==2
    assert not run['pending']
    with TestClient(create_app(path)) as restarted:
        restarted.post('/api/login',json=dict(username='Glutpfote',password=PASSWORD)).raise_for_status()
        send(restarted,ha,*first)
        assert restarted.get(url).json()==run
        assert restarted.post('/api/events',headers=ha,json=dict(first[0],species_id=30)).status_code==422
        send(restarted,hb,*fight(url,b,700,2,26),*fight(url,b,800,3,25))
        state=restarted.get(url).json()
        assert state['links'][0]['state']=='lost'
        assert [x['attempt'] for x in state['encounters']]==[1,1,2,3]
        assert state['locks'][0]['species_id']==25


def test_corrections_replay_and_faint_first(players):
    host,guest,_,url,a,b,ha,hb = players
    a1,a2=fight(url,a,100,1,25)
    b1,b2=fight(url,b,105,1,26)
    faint=dict(kind='faint',event_id='ko',run_id=a1['run_id'],player_id=a,
               pokemon_id=a1['pokemon_id'],level=10,species_id=25,at_ms=400)
    send(host,ha,faint,a2,a1)
    send(guest,hb,b2,b1)
    state=host.get(url).json()
    assert state['links'][0]['state']=='dead'
    assert not state['pending']
    route=url+'/encounters/'+state['encounters'][0]['id']
    corrected=host.patch(route,json=dict(species_id=27,reason='Art falsch',fainted=False)).raise_for_status().json()
    assert corrected['links'][0]['state']=='active'
    assert corrected['log'][0]['changes']['species_id']==[25,27]
    assert corrected['log'][0]['note']=='Art falsch'
    send(host,ha,a1,a2,faint)
    assert guest.get(url).json()['links'][0]['state']=='active'
    updated=host.patch(route,json={'status':'run'}).raise_for_status().json()
    assert updated['links'][0]['state']=='lost'
    assert updated['encounters'][0]['ended_ms']==115
    assert len(updated['locks'])==2  # other battle already started before failure
    void=host.patch(route,json={'void':True}).raise_for_status().json()
    assert void['links'][0]['state']=='open'
    assert len(void['locks'])==1


def test_parallel_devices_and_same_event_storm(players):
    host,_,path,url,a,b,ha,hb = players
    early=fight(url,a,51,7,236)
    late=fight(url,b,52,7,106)
    def submit(pair):
        headers,event=pair
        with TestClient(host.app) as c:
            send(c,headers,event)
    requests=[(hb,late[0]),(ha,early[1]),(hb,late[1]),(ha,early[0])]*4
    with ThreadPoolExecutor(6) as pool:
        list(pool.map(submit,requests))
    run=host.get(url).json()
    assert len(run['encounters'])==2 and run['encounters'][1]['decision']=='duplicate'
    assert len(run['locks'])==1 and run['locks'][0]['player_id']==a
    with sqlite3.connect(path) as db:
        assert db.execute('SELECT count(*) FROM device_events').fetchone()==(4,)
        assert db.execute('PRAGMA integrity_check').fetchone()==('ok',)


def test_device_boundaries(players):
    host,guest,_,url,a,b,ha,hb = players
    other = host.post('/api/runs',json=dict(name='Fremd',host_name='Glutpfote',slots=2)).json()
    hidden='/api/runs/'+other['id']
    assert guest.get(hidden).status_code==404
    assert guest.post(url+'/players/'+a+'/package').status_code==403
    assert guest.patch(url,json=dict(name='Unbefugt')).status_code==403
    assert guest.post(url+'/start').status_code==403
    assert guest.post('/api/runs',json=dict(name='Unbefugt',host_name='Sam')).status_code==403
    assert len(guest.get('/api/runs').json())==1
    with TestClient(host.app) as anonymous:
        assert anonymous.get('/api/runs',headers=ha).status_code==401
        assert anonymous.get('/api/accounts',headers=hb).status_code==401
        assert anonymous.get(url,headers=hb).status_code==401
        assert anonymous.post('/api/events',json=fight(url,b,55,1)[0]).status_code==401
        assert anonymous.post('/api/events',json=fight(url,a,55,1)[0],headers=hb).status_code==403
        assert anonymous.post('/api/events',json=fight(hidden,b,55,1)[0],headers=hb).status_code==403
        assert len(anonymous.post('/api/device/runs',headers=hb).json()['runs'])==1
    assert not host.get(url).json()['encounters']
    device=guest.get('/api/accounts').json()[0]['devices'][0]['id']
    assert host.delete('/api/devices/'+device).status_code==200
    assert guest.post('/api/events',json=fight(url,b,55,1)[0],headers=hb).status_code==401


def test_first_valid_locks_before_fleeing_legendary_toggle_and_water(players):
    host,guest,_,url,a,b,ha,hb=players
    send(host,ha,*fight(url,a,100,1,25,status='run'),*fight(url,a,135,2,26,place='r30'))
    send(guest,hb,*fight(url,b,150,1,155))
    send(host,ha,*fight(url,a,200,3,249,method='fish'))
    send(guest,hb,*fight(url,b,220,4,249,method='surf'))
    state=host.get(url).json()
    assert [e['decision'] for e in state['encounters']]==['valid','duplicate','closed','valid','valid']
    assert state['links'][0]['state']=='lost' and len(state['links'])==4
    assert len(state['locks'])==1
    joined=host.patch(url,json={'rules':{'surf_separate':False}}).json()
    assert joined['links'][-1]['state']=='active'
    changed=host.patch(url,json={'rules':{'legendary':False}}).json()
    assert not changed['rules']['surf_separate']
    assert changed['links'][-1]['state']=='open'
    assert changed['encounters'][-1]['decision']=='duplicate'


def test_migration_of_the_old_dashboard_keeps_original_json(tmp_path):
    path=tmp_path/'old.sqlite3'
    now='2026-10-23T12:15:23+00:00'
    original=json.dumps(dict(id='old',phase='active',slots=2,name='Archiv',revision=9,
        rules=dict(dupes=False, legendary=True, corrections=True),created_at=now,updated_at=now,
        players=[dict(id='A',role='host',name='Glutpfote'),dict(id='B',role='player',name='Sam')],
        log=[dict(at=now,message='Vorher')],encounters=[
            dict(id=str(i),player_id=p,species_id=s,place_id='r29',level=5,status='caught',
                 created_at=now,updated_at=now,source='manual') for i,(p,s) in enumerate([('A',1),('B',2)])]))
    with sqlite3.connect(path) as db:
        db.execute('CREATE TABLE dashboard_runs(id TEXT PRIMARY KEY, data TEXT NOT NULL)')
        db.execute("INSERT INTO dashboard_runs VALUES('old',?)",(original,))
    app=create_app(path)
    with TestClient(app) as c:
        c.post('/api/setup',json=dict(username='Glutpfote',password=PASSWORD,code=app.state.auth.bootstrap())).raise_for_status()
        migrated=c.get('/api/runs/old').json()
        assert migrated['encounters'][1]['decision']=='duplicate'
        assert migrated['rules']['dupes'] and migrated['rules']['surf_separate']
        assert migrated['viewer_id']=='A'
        assert migrated['players'][1]['account_id'] is None
        with sqlite3.connect(path) as db:
            assert db.execute('SELECT data FROM dashboard_runs').fetchone()==(original,)
        c.patch('/api/runs/old',json={'name':'Neu'}).raise_for_status()
        with sqlite3.connect(path) as db:
            assert db.execute('SELECT data FROM pre_rules_runs').fetchone()==(original,)
        assert c.get('/api/runs/old').json()['log'][-1]['message']=='Vorher'


def test_signal_and_constraints(players):
    host,guest,_,url,a,b,ha,hb=players
    event=fight(url,a,millis(),8)[0]
    assert host.post('/api/events',headers=ha,json=dict(event,method='unknown')).status_code==422
    assert host.post('/api/events',headers=ha,json=dict(event,at_ms=millis()+90000)).status_code==422
    assert host.post('/api/events',headers=ha,json=dict(event,place_id='unknown')).status_code==422
    signal=dict(run_id=event['run_id'],player_id=b,kind='heartbeat',state='ready',message='Aktiv',at_ms=millis())
    send(guest,hb,signal)
    assert host.get(url).json()['players'][1]['connection']['online']
    assert not host.get(url).json()['encounters']
    assert guest.post('/api/join',json={'code':'bad','password':'secret'}).text.find('secret')==-1


def test_preview_is_read_only_and_rejects_stale_followup(players):
    host,guest,path,url,a,b,ha,hb=players
    send(host,ha,*fight(url,a,500,1,25))
    send(guest,hb,*fight(url,b,530,2,172))
    state=host.get(url).json()
    assert state['encounters'][1]['decision']=='duplicate'
    first=state['encounters'][0]['id']
    edit=f'{url}/encounters/{first}'
    correction=dict(void=True, reason='Doppelte Auswertung berichtigt')
    assert guest.post(edit+'/preview',json=correction).status_code==403
    preview=host.post(edit+'/preview',json=correction).raise_for_status().json()
    assert any('Duplikat' in x and 'verbindlich' in x for x in preview['changes'])
    assert any('Sperre' in x for x in preview['changes'])
    assert host.get(url).json()==state
    send(host,ha,*fight(url,a,590,3,155,place='r30'))
    old=dict(correction,expected_revision=preview['revision'])
    assert host.patch(edit,json=old).status_code==409
    assert host.get(url).json()['encounters'][0]['decision']=='valid'
    current=host.post(edit+'/preview',json=correction).json()
    updated=host.patch(edit,json=dict(correction,expected_revision=current['revision'])).raise_for_status().json()
    assert updated['log'][0]['note']==correction['reason']
    assert [e['decision'] for e in updated['encounters']]==['void','valid','valid']
    assert updated['locks'][0]['player_id']==b
    body=dict(player_id=a,place_id='r29',species_id=7,level=5,status='caught',started_ms=640)
    add=url+'/encounters'
    assert guest.post(add+'/preview',json=body).status_code==403
    proposal=host.post(add+'/preview',json=body).raise_for_status().json()
    assert any('einsatzbereit' in change for change in proposal['changes'])
    assert host.get(url).json()==updated
    assert host.post(add,json=dict(body,expected_revision=preview['revision'])).status_code==409
    added=host.post(add,json=dict(body,expected_revision=proposal['revision'])).raise_for_status().json()
    assert added['links'][0]['state']=='active'
    with sqlite3.connect(path) as db:
        assert db.execute('SELECT count(*) FROM device_events').fetchone()==(6,)


def test_lobby_removal_does_not_revoke_device_in_other_assigned_run(players):
    host, guest, _, original, a, b, _, hb = players
    rid = host.post('/api/runs', json=dict(name='Zweite Lobby', slots=2, host_name='Glutpfote')).json()['id']
    url='/api/runs/'+rid
    account=guest.get('/api/meta').json()['account_id']
    player=dict(name='Mooslicht', game='SoulSilver', account_id=account)
    p=host.post(url+'/players',json=player).json()['players'][-1]
    pid=p['id']
    send(guest,hb,dict(kind='heartbeat',run_id=rid,player_id=pid,at_ms=millis(),state='waiting',message='Lobby'))
    host.delete(url+'/players/'+pid).raise_for_status()
    assert guest.get(url).status_code==404
    assert guest.post('/api/events',headers=hb,json=fight(url,pid,40,1)[0]).status_code==403
    assert [r['player_id'] for r in guest.post('/api/device/runs',headers=hb).json()['runs']]==[b]
    send(guest,hb,*fight(original,b,100,1,39))
    assert host.get(original).json()['encounters'][0]['decision']=='valid'


def test_suspended_and_unactivated_accounts_cannot_start(players):
    host, guest, _, _, _, _, _, _ = players
    rid = host.post('/api/runs',json=dict(name='Prüfung',slots=2,host_name='Glutpfote')).json()['id']
    url='/api/runs/'+rid
    invitation=host.post('/api/accounts',json={'username':'Wellenflug'}).json()
    uid=next(x['id'] for x in host.get('/api/accounts').json() if x['username']=='Wellenflug')
    p=host.post(url+'/players',json=dict(name='Test',game='SoulSilver',account_id=uid)).json()['players'][-1]
    host.patch(url+'/players/'+p['id'],json=dict(ready=True)).raise_for_status()
    assert host.post(url+'/start').status_code==409
    with TestClient(host.app) as new:
        new.post('/api/join',json=dict(code=invitation['url'].split('=')[-1],password=PASSWORD)).raise_for_status()
    host.patch('/api/accounts/'+uid,json={'suspended':True}).raise_for_status()
    assert host.post(url+'/start').status_code==409
    host.patch('/api/accounts/'+uid,json={'suspended':False}).raise_for_status()
    assert host.post(url+'/start').json()['phase']=='active'

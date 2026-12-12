"""User-facing contracts for the local dashboard, independent of the emulator."""

import pytest
from fastapi.testclient import TestClient

from app.src.main import create_app

LOGIN = {'username':'Glutpfote', 'password':'temporary private test'}


def setup(session):
    session.post('/api/setup', json=dict(LOGIN, code=session.app.state.auth.bootstrap())).raise_for_status()


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(tmp_path / 'dashboard.sqlite3')) as session:
        setup(session)
        yield session


def create_run(client, name='Johto am Wochenende', slots=2):
    response = client.post('/api/runs', json={
        'name': name, 'host_name': 'Glutpfote', 'slots': slots, 'game': 'HeartGold',
    })
    assert response.status_code == 201, response.text
    return response.json()


def ready_run(client, run):
    response = client.post(f"/api/runs/{run['id']}/players", json={
        'name': 'Sam', 'game': 'SoulSilver',
    })
    assert response.status_code == 201
    player = response.json()['players'][-1]
    client.patch(f"/api/runs/{run['id']}/players/{player['id']}", json={'ready': True})
    response = client.post(f"/api/runs/{run['id']}/start")
    assert response.status_code == 200
    return response.json()


def add_encounter(client, run, player, species=155, status='encountered', place='r31'):
    return client.post(f"/api/runs/{run['id']}/encounters", json={
        'player_id': player['id'], 'place_id': place,
        'species_id': species, 'level': 12, 'status': status,
    })


def test_app_serves_shell_and_starts_without_example_runs(client):
    assert client.get('/').status_code == 200
    assert 'Soul Link' in client.get('/').text
    assert client.get('/api/runs').json() == []
    meta = client.get('/api/meta').json()
    assert any(p['id'] == 'r31' for p in meta['places'])
    assert len(meta['species']) == 493


def test_run_and_settings_survive_a_new_app_instance(tmp_path):
    path = tmp_path / 'persistent.sqlite3'
    with TestClient(create_app(path)) as first:
        setup(first)
        run = create_run(first)
        assert run['phase'] == 'lobby'
        assert run['encounters'] == []
        assert len(run['players']) == 1
        assert run['players'][0]['role'] == 'host'
        response = first.patch(f"/api/runs/{run['id']}", json={
            'name': 'Johto – Abendrunde', 'rules': {'dupes': True, 'legendary': True, 'corrections': False},
        })
        assert response.status_code == 200
    with TestClient(create_app(path)) as second:
        second.post('/api/login', json=LOGIN).raise_for_status()
        stored = second.get(f"/api/runs/{run['id']}").json()
        assert stored['name'] == 'Johto – Abendrunde'
        assert stored['rules']['corrections'] is False
        assert stored['log']


def test_lobby_requires_full_team_and_readiness(client):
    run = create_run(client)
    url = f"/api/runs/{run['id']}"
    assert client.post(url + '/start').status_code == 409
    added = client.post(url + '/players', json={'name': 'Sam', 'game': 'SoulSilver'}).json()
    assert client.post(url + '/start').status_code == 409
    assert client.post(url + '/players', json={'name': 'Robin', 'game': 'HeartGold'}).status_code == 409
    guest = added['players'][-1]
    client.patch(url + f"/players/{guest['id']}", json={'ready': True})
    assert client.post(url + '/start').json()['phase'] == 'active'
    assert client.post(url + '/start').status_code == 409
    assert client.delete(url + f"/players/{guest['id']}").status_code == 409


def test_host_cannot_be_removed_and_names_must_be_distinct(client):
    run = create_run(client, slots=3)
    url = f"/api/runs/{run['id']}"
    assert client.delete(url + f"/players/{run['players'][0]['id']}").status_code == 409
    assert client.post(url + '/players', json={'name': ' glutpfote ', 'game': 'HeartGold'}).status_code == 409
    guest = client.post(url + '/players', json={'name': 'Sam', 'game': 'SoulSilver'}).json()['players'][-1]
    removed = client.delete(url + f"/players/{guest['id']}")
    assert removed.status_code == 200
    assert len(removed.json()['players']) == 1


def test_manual_encounter_correction_is_persistent_and_audited(client):
    run = ready_run(client, create_run(client))
    response = add_encounter(client, run, run['players'][0])
    assert response.status_code == 201
    encounter = response.json()['encounters'][0]
    assert encounter['source'] == 'manual'
    assert encounter['place_id'] == 'r31'
    response = client.patch(f"/api/runs/{run['id']}/encounters/{encounter['id']}", json={'status': 'caught'})
    assert response.status_code == 200
    current = client.get(f"/api/runs/{run['id']}").json()
    assert current['encounters'][0]['status'] == 'caught'
    assert any(item['action'] == 'encounter_updated' for item in current['log'])
    client.patch(f"/api/runs/{run['id']}", json={'rules': {'dupes': True, 'legendary': True, 'corrections': False}})
    assert client.patch(f"/api/runs/{run['id']}/encounters/{encounter['id']}", json={'status': 'run'}).status_code == 409


def test_invalid_or_cross_run_encounters_do_not_change_data(client):
    run = create_run(client)
    assert add_encounter(client, run, run['players'][0]).status_code == 409
    run = ready_run(client, run)
    other = create_run(client, name='Zweiter Run')
    assert add_encounter(client, run, other['players'][0]).status_code == 404
    assert add_encounter(client, run, run['players'][0], place='made-up').status_code == 422
    assert add_encounter(client, run, run['players'][0], species=999).status_code == 422
    assert client.get(f"/api/runs/{run['id']}").json()['encounters'] == []


def test_duplicates_and_legendary_exception_follow_saved_rules(client):
    run = ready_run(client, create_run(client))
    assert add_encounter(client, run, run['players'][0], status='caught').status_code == 201
    duplicate = add_encounter(client, run, run['players'][1], status='caught')
    assert duplicate.status_code == 201
    assert duplicate.json()['encounters'][1]['decision'] == 'duplicate'
    assert duplicate.json()['encounters'][1]['remaining'] == 2
    assert add_encounter(client, run, run['players'][0], species=249, status='caught', place='r30').status_code == 201
    assert add_encounter(client, run, run['players'][1], species=249, status='caught', place='r30').status_code == 201
    current = client.get(f"/api/runs/{run['id']}").json()
    assert len(current['encounters']) == 4
    assert current['links'][1]['state'] == 'active'


def test_validation_and_local_request_boundary(client):
    assert client.post('/api/runs', json={'name': '   ', 'host_name': 'Glutpfote', 'slots': 2, 'game': 'HeartGold'}).status_code == 422
    assert client.post('/api/runs', json={'name': 'Test', 'host_name': 'Glutpfote', 'slots': 9, 'game': 'HeartGold'}).status_code == 422
    response = client.post('/api/runs', json={'name': 'Test', 'host_name': 'Glutpfote', 'slots': 2, 'game': 'HeartGold'}, headers={'Origin': 'https://unrelated.example'})
    assert response.status_code == 403
    assert client.get('/api/runs', headers={'Host': 'unrelated.example'}).status_code == 400

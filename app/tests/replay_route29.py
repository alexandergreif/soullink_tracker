"""Replay the 22 live observations through the ZIP's Windows client on loopback.

No ROM, emulator, prior credentials, or existing database required. The fixture
keeps the original synthetic player and run identifiers, even on redelivery.
"""
import io
from contextlib import closing
import json
from pathlib import Path
import secrets
import sqlite3
import subprocess
import sys
import tempfile
from unittest.mock import patch
from uuid import uuid4
from zipfile import ZipFile

import httpx
from playwright.sync_api import sync_playwright, expect
from browser_check import REPORT, local_server


def send(root, events):
    queue = next((root / 'lokal').glob('*/clock.txt')).parent
    for event in events:
        path = queue / (event['event_id']+'.json')
        path.write_text(json.dumps(event), encoding='utf-8')
    sync(root)
    assert not list(queue.glob('*.json'))


def sync(root):
    command = [str(root/'SoulLink.exe')] if (root/'SoulLink.exe').exists() else [sys.executable,'-X','utf8','tracker.py']
    result = subprocess.run([*command,'--once'],
                            cwd=root, capture_output=True, timeout=60)
    assert result.returncode == 0, (result.stderr,result.stdout)


def replay(tmp, events):
    with local_server(tmp) as (base, code), httpx.Client(base_url=base, trust_env=False) as host:
        login = {'username':'Glutpfote','password':secrets.token_urlsafe(24)}
        host.post('/api/setup',json=dict(login,code=code)).raise_for_status()
        ids = iter([events[0]['run_id'], events[0]['player_id']])
        # Only the ID generator is fixed, to recreate the isolated lab identity.
        with patch('app.src.services.dashboard_store.identifier', side_effect=lambda:next(ids,str(uuid4()))):
            run = host.post('/api/runs', json=dict(name='Route 29 · DeSmuME-Test',slots=2,
                            host_name='Glutpfote',game='SoulSilver')).raise_for_status().json()
        url = '/api/runs/' + run['id']
        p = host.post(url+'/players',json=dict(name='Testplatz',game='SoulSilver')).raise_for_status().json()['players'][-1]
        host.patch(url+'/players/'+p['id'],json={'ready':True}).raise_for_status()
        host.post(url+'/start').raise_for_status()
        blob = host.post(url+'/players/'+run['players'][0]['id']+'/package').raise_for_status().content
        root = tmp/'package'
        with ZipFile(io.BytesIO(blob)) as archive:
            assert all(Path(name).name == name for name in archive.namelist())
            archive.extractall(root)
        sync(root)
        print('OK Kopplung über', 'SoulLink.exe' if (root/'SoulLink.exe').exists() else 'Python-Client')
        send(root,events)
        state = host.get(url).raise_for_status().json()
        enc = state['encounters']
        assert len(enc)==22 and len(set(e['pokemon_id'] for e in enc))==22
        assert [(e['species_id'],e['level']) for e in enc]==[(e['species_id'],e['level']) for e in events[::2]]
        assert [e['status'] for e in enc]==['caught']+['run']*21
        assert [e['decision'] for e in enc]==['valid']+['closed']*21
        assert all(e['place_id']=='r29' and e['method']=='land' for e in enc)
        assert not state['pending'] and len(state['locks'])==1 and state['locks'][0]['species_id']==1
        assert state['links'][0]['state']=='open'
        send(root,events)
        assert state['revision']==host.get(url).json()['revision']
        with closing(sqlite3.connect(tmp/'browser.sqlite3')) as db:
            rows = {e['event_id']:e for e in (json.loads(row[0]) for row in db.execute('SELECT payload FROM device_events'))}
            assert len(rows)==len(events)==44 and all(rows[e['event_id']]==e for e in events)
            assert db.execute('PRAGMA integrity_check').fetchone()==('ok',)
        print('OK 44 Originalmeldungen, 44 Wiederholungen, 22 Kämpfe, 22 verschiedene IDs.')
        print('OK Eine Chance belegt, ein Fang, 21 Fluchten. Keine weitere Sperre für den bereits belegten Platz.')
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel='chrome',headless=True)
            try:
                page = browser.new_page(viewport={'width':1366,'height':920},locale='de-DE',timezone_id='Europe/Berlin')
                page.goto(base)
                form=page.locator('[data-form=login]')
                for key,value in login.items():
                    form.locator(f'[name={key}]').fill(value)
                form.locator('button[type=submit]').click()
                page.locator('.nav [data-action=history]').click()
                expect(page.locator('.record')).to_have_count(22)
                expect(page.locator('.record').first).to_contain_text('Hunduster')
                page.locator('[data-search=recordSearch]').fill('Hunduster')
                expect(page.locator('.record')).to_have_count(1)
                page.mouse.move(0,0)
                page.screenshot(path=REPORT/'hunduster-verlauf.png')
                print('OK Sichtprüfung im Browser vorbereitet. Hunduster ist Eintrag 22.')
            finally:
                browser.close()


if __name__ == '__main__':
    data = json.loads((REPORT/'route29.json').read_text(encoding='utf-8'))
    with tempfile.TemporaryDirectory(prefix='sl-de-') as tmp:
        replay(Path(tmp),data)

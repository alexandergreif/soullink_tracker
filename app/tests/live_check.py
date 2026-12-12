"""Manual live check. Load the indicated SoulLink.lua in an isolated emulator.

The web server and database are disposable. No input emulation, ROM access,
existing credentials or instrumented game state are required by this test.
"""
from contextlib import closing
import io
import json
from pathlib import Path
import secrets
import sqlite3
import subprocess
import tempfile
import time
from zipfile import ZipFile

import httpx
from playwright.sync_api import sync_playwright, expect
from browser_check import REPORT, local_server


def check(tmp):
    with local_server(tmp) as (base, code), httpx.Client(base_url=base, trust_env=False) as host:
        login = dict(username='Spieltest',password=secrets.token_urlsafe(24))
        host.post('/api/setup',json=dict(login,code=code)).raise_for_status()
        run = host.post('/api/runs',json=dict(name='Live · DeSmuME',host_name='Glutpfote',
                                              slots=2,game='SoulSilver')).raise_for_status().json()
        url = '/api/runs/'+run['id']
        p = host.post(url+'/players',json=dict(name='Testplatz',game='SoulSilver')).json()['players'][-1]
        host.patch(url+'/players/'+p['id'],json=dict(ready=True)).raise_for_status()
        host.post(url+'/start').raise_for_status()
        player = run['players'][0]['id']
        blob = host.post(url+'/players/'+player+'/package').raise_for_status().content
        root = tmp/'Spieler'
        with ZipFile(io.BytesIO(blob)) as archive:
            assert set(archive.namelist()) == {'START.txt','SoulLink.exe','profile.json','hgss_encounter_tracker.lua'}
            archive.extractall(root)
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel='chrome',headless=True)
            page = browser.new_page(viewport={'width':1440,'height':920},locale='de-DE',timezone_id='Europe/Berlin')
            page.goto(base)
            form=page.locator('[data-form=login]')
            for name,value in login.items():
                form.locator(f'[name={name}]').fill(value)
            form.locator('button[type=submit]').click()
            expect(page.locator('.player')).to_have_count(2)
            process = subprocess.Popen([str(root/'SoulLink.exe')],cwd=root)
            try:
                started = time.monotonic()
                connected = battle = ended = False
                while process.poll() is None:
                    if time.monotonic()-started>900:
                        raise TimeoutError('Liveprüfung nach 15 Minuten beendet.')
                    info=host.get(url).raise_for_status().json()
                    signal=info['players'][0]['connection']
                    if not connected and signal['state']=='ready':
                        connected=True
                        print('Verbunden.',signal['message'],flush=True)
                    if info['encounters']:
                        e=info['encounters'][0]
                        assert e['source']=='lua' and e['player_id']==player and e['decision']=='valid'
                        if not battle:
                            print('Beginn',e['place_id'],e['method'],e['species_id'],'Level',e['level'],flush=True)
                            expect(page.locator('.players')).to_contain_text('Jetzt fangen',timeout=12000)
                            page.screenshot(path=REPORT/'live-emulator-beginn.png',full_page=True)
                            print('OK Browser reagiert vor Kampfausgang.',flush=True)
                            battle=True
                        if not ended and e['status']!='encountered':
                            print('Ergebnis',e['status'],info['links'][0]['state'],flush=True)
                            with closing(sqlite3.connect(tmp/'browser.sqlite3')) as db:
                                assert db.execute('PRAGMA integrity_check').fetchone()==('ok',)
                                rows = [json.loads(row[0]) for row in db.execute(
                                    'SELECT payload FROM device_events WHERE battle=?',(e["battle_id"],))]
                                assert {row['kind'] for row in rows}=={'start','result'} and len(rows)==2
                                assert all(row['player_id']==player and row['pokemon_id']==e['pokemon_id'] for row in rows)
                                assert next(row['status'] for row in rows if row['kind']=='result')==e['status']
                            expect(page.locator('.players')).not_to_contain_text('Jetzt fangen',timeout=12000)
                            page.screenshot(path=REPORT/'live-emulator-ergebnis.png',full_page=True)
                            print('OK Ergebnis im Browser und Datenbank, zwei zugeordnete Ereignisse. Lua und Client beenden.',flush=True)
                            ended=True
                    time.sleep(.25)
                assert connected and battle and ended and process.returncode==0
                print('OK Liveprüfung beendet.')
            finally:
                browser.close()
                if process.poll() is None:
                    process.terminate()
                    process.wait(15)


if __name__=='__main__':
    REPORT.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='sl-live-') as name:
        tmp=Path(name)
        print('Testordner',tmp.name,'· Spieler / SoulLink.lua',flush=True)
        check(tmp)

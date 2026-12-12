"""Manual visual acceptance using the real ZIP and a disposable loopback host.

Run with Python on Windows. The GUI closes through its normal Schließen button.
No input automation, real ROM, user settings or real accounts are involved.
"""
import io
import json
from pathlib import Path
import secrets
import subprocess
import tempfile
import time
from zipfile import ZipFile

import httpx
from browser_check import local_server, REPORT


def check(tmp):
    with local_server(tmp) as (base, code), httpx.Client(base_url=base, trust_env=False) as host:
        host.post('/api/setup',json=dict(username='Spieltest',password=secrets.token_urlsafe(),
                                        code=code)).raise_for_status()
        for title in ('Zweite Lobby', 'Johto · Abendrunde'):
            run=host.post('/api/runs',json=dict(host_name='Trainer',name=title,slots=2,game='SoulSilver')).raise_for_status().json()
        url='/api/runs/'+run['id']
        p=host.post(url+'/players',json=dict(name='Partner',game='SoulSilver')).json()['players'][-1]
        host.patch(url+'/players/'+p['id'],json={'ready':True}).raise_for_status()
        host.post(url+'/start').raise_for_status()
        blob=host.post(url+'/players/'+run['players'][0]['id']+'/package').raise_for_status().content
        root=tmp/'Paket'
        with ZipFile(io.BytesIO(blob)) as archive:
            assert set(archive.namelist())=={'START.txt','SoulLink.exe','profile.json','hgss_encounter_tracker.lua'}
            archive.extractall(root)
        process=subprocess.Popen([str(root/'SoulLink.exe')],cwd=root)
        print('GUI-Test gestartet. Für Abschluss im Programm Schließen wählen.',flush=True)
        started=time.monotonic()
        observed=False
        while process.poll() is None:
            if not observed:
                devices=host.get('/api/accounts').json()[0]['devices']
                if devices and devices[0]['online']:
                    observed=True
                    print('OK Erstkopplung, aktiver Run und serverseitiger Kontakt.',flush=True)
            if time.monotonic()-started>600:
                process.terminate()
                raise RuntimeError('Testfenster nicht geschlossen')
            time.sleep(0.5)
        assert process.returncode==0 and observed
        print('OK Windows-Client beendet.',flush=True)


if __name__=='__main__':
    with tempfile.TemporaryDirectory(prefix='sl-desktop-') as tmp:
        check(Path(tmp))

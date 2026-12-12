"""Private dashboard. Importing the module never opens a database."""

import io
import json
from zipfile import ZipFile, ZIP_DEFLATED, ZIP_STORED
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlsplit

from fastapi import FastAPI, Request, Response, Depends, Header
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .dashboard_locations import PLACES, MAP_IDS
from .models.species_reference import SPECIES_NAMES, LEGENDARY_SPECIES
from .services.auth import Auth
from .services.rules_engine import family_id, lock_id
from .services.dashboard_store import DashboardStore, StoreError

APP_DIR = Path(__file__).resolve().parents[1]
WEB_DIR = APP_DIR / 'web'
NATIVE = APP_DIR / 'client' / 'dist' / 'SoulLink.exe'
GERMAN_NAMES = json.loads((WEB_DIR / 'species-de.json').read_text(encoding='utf-8'))
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
Trainer = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=24)]
Game = Literal['HeartGold', 'SoulSilver']
Status = Literal['encountered', 'caught', 'ko', 'run', 'failed']
Method = Literal['land', 'fish', 'surf', 'starter']
Moment = Annotated[int, Field(strict=True, ge=0, le=32503680000000)]
Key = Annotated[str, StringConstraints(pattern=r'^[A-Za-z0-9._:-]{1,120}$')]
PokemonId = Annotated[str, StringConstraints(pattern=r'^[A-Fa-f0-9]{8}$', to_upper=True)]


class Payload(BaseModel):
    model_config = ConfigDict(extra='forbid')


class Rules(Payload):
    dupes: Literal[True] = True
    surf_separate: bool = True
    legendary: bool = True
    corrections: bool = True


class RunCreate(Payload):
    name: Name
    host_name: Trainer
    slots: Literal[2, 3] = 3
    game: Game = 'SoulSilver'
    rules: Rules | None = None


class RunUpdate(Payload):
    name: Name | None = None
    rules: Rules | None = None


class PlayerCreate(Payload):
    account_id: Key | None = None
    name: Trainer
    game: Game


class PlayerUpdate(Payload):
    account_id: Key | None = None
    name: Trainer | None = None
    game: Game | None = None
    ready: bool | None = None


class EncounterCreate(Payload):
    expected_revision: int | None = Field(None, ge=1)
    player_id: str = Field(min_length=1, max_length=50)
    place_id: str = Field(min_length=1, max_length=50)
    species_id: int = Field(ge=1, le=493)
    level: int = Field(ge=1, le=100)
    status: Status = 'encountered'
    method: Method = 'land'
    started_ms: Moment | None = None
    pokemon_id: PokemonId | None = None


class EncounterUpdate(Payload):
    expected_revision: int | None = Field(None, ge=1)
    place_id: str | None = Field(None, min_length=1, max_length=50)
    species_id: int | None = Field(None, ge=1, le=493)
    level: int | None = Field(None, ge=1, le=100)
    status: Status | None = None
    method: Method | None = None
    started_ms: Moment | None = None
    pokemon_id: PokemonId | None = None
    void: bool | None = None
    fainted: bool | None = None
    evolution_id: Literal[0,133,134,135,136,196,197,470,471] | None = None
    evolution_ms: Moment | None = None
    reason: str | None = Field(None, max_length=150)


class Signal(Payload):
    player_id: Key
    run_id: Key
    at_ms: Moment


class Heartbeat(Signal):
    kind: Literal['heartbeat']
    state: Literal['ready', 'waiting', 'error', 'battle', 'warning']
    message: str = Field(max_length=220)
    place_id: Key | None = None


class Event(Signal):
    event_id: Key
    pokemon_id: PokemonId


class Observation(Event):
    species_id: int = Field(ge=1, le=493)
    level: int = Field(ge=1, le=100)


class Encounter(Observation):
    kind: Literal['start']
    battle_id: Key
    place_id: Key
    method: Literal['land', 'fish', 'surf']


class Starter(Observation):
    kind: Literal['starter']
    battle_id: Key
    place_id: Literal['newbark'] = 'newbark'
    method: Literal['starter'] = 'starter'


class Result(Event):
    kind: Literal['result']
    battle_id: Key
    status: Literal['caught','ko','run','failed']


class Team(Observation):
    kind: Literal['faint', 'evolution']


Packet = Annotated[Heartbeat | Encounter | Starter | Result | Team, Field(discriminator='kind')]


def bearer(request: Request):
    scheme, _, token = request.headers.get('authorization', '').partition(' ')
    if scheme.lower() != 'bearer' or not token or len(token) > 160:
        raise StoreError(401, 'Bitte erst das Gerät koppeln.')
    return token


def create_app(db_path=None, base_url='http://127.0.0.1:8765'):
    store = DashboardStore(db_path or APP_DIR / 'data' / 'dashboard.sqlite3')
    application = FastAPI(title='Soul Link Tracker', docs_url=None, redoc_url=None, openapi_url=None)
    application.state.store = store
    auth = application.state.auth = Auth(store, base_url)
    auth.install(application)
    host = urlsplit(base_url).hostname
    local = host in ('localhost','127.0.0.1','::1')
    allowed = ['127.0.0.1','localhost','[::1]','testserver'] if local else [host]
    application.add_middleware(TrustedHostMiddleware, allowed_hosts=allowed)

    @application.middleware('http')
    async def browser_boundary(request: Request, call_next):
        if request.url.path.startswith('/api/'):
            origin = request.headers.get('origin')
            if request.method not in ('GET','HEAD'):
                if (request.headers.get('sec-fetch-site') in ('cross-site','same-site')
                        or (origin and origin != f"{request.url.scheme}://{request.headers.get('host')}")):
                    return JSONResponse({'detail':'Ungültiger Ursprung der Anfrage.'}, status_code=403)
                length = request.headers.get('content-length','0')
                if not length.isdecimal() or len(length)>8 or int(length)>16384 or 'transfer-encoding' in request.headers:
                    return JSONResponse({'detail':'Anfrage zu groß.'}, status_code=413)
        response = await call_next(request)
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['Referrer-Policy'] = 'no-referrer'
        response.headers['Content-Security-Policy'] = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'; object-src 'none'")
        response.headers['Cache-Control'] = 'no-store' if request.url.path.startswith('/api/') else 'no-cache'
        return response

    @application.exception_handler(StoreError)
    async def store_error(_request, error):
        headers = {'Retry-After': str(error.retry_after)} if error.retry_after is not None else None
        return JSONResponse({'detail': error.message}, status_code=error.status, headers=headers)

    @application.exception_handler(RequestValidationError)
    async def invalid(_request, _error):
        return JSONResponse({'detail':'Bitte prüfe Eingaben, Länge und Format.'}, status_code=422)

    def signed_in(request: Request):
        user = auth.viewer(request)
        if not user:
            raise StoreError(401, 'Bitte anmelden.')
        return user

    def admin(user=Depends(signed_in)):
        if not user['admin']:
            raise StoreError(403, 'Nur der Host darf diese Änderung vornehmen.')
        return user

    @application.get('/')
    def index():
        return FileResponse(WEB_DIR / 'index.html')

    @application.get('/api/meta')
    def meta(request: Request):
        user = auth.viewer(request) or {}
        return {'places': PLACES, 'species': [
            {'id': key, 'name': GERMAN_NAMES.get(str(key), value), 'family_id': family_id(key),
             'lock_id': lock_id(key), 'legendary': key in LEGENDARY_SPECIES} for key,value in SPECIES_NAMES.items()],
            'mode': 'https' if auth.secure else ('local' if local else 'private'),
            'invitations_available': True, 'setup_required': auth.setup_required(), 'native_client': NATIVE.is_file(),
            'viewer': ('host' if user['admin'] else 'guest') if user else 'anonymous',
            'username': user.get('username'), 'account_id': user.get('id')}

    @application.get('/api/runs')
    def list_runs(user=Depends(signed_in)):
        return store.all(user)

    @application.post('/api/runs', status_code=201)
    def add_run(data: RunCreate, user=Depends(admin)):
        run = store.create(data.model_dump(exclude_none=True), user['id'])
        return store.get(run['id'], user)

    @application.get('/api/runs/{run_id}')
    def get_run(run_id: str, user=Depends(signed_in)):
        return store.get(run_id, user)

    @application.patch('/api/runs/{run_id}')
    def edit_run(run_id: str, data: RunUpdate, user=Depends(admin)):
        store.settings(run_id, data.model_dump(exclude_none=True, exclude_unset=True))
        return store.get(run_id, user)

    @application.post('/api/runs/{run_id}/players', status_code=201)
    def add_player(run_id: str, data: PlayerCreate, user=Depends(admin)):
        store.add_player(run_id, data.model_dump())
        return store.get(run_id, user)

    @application.patch('/api/runs/{run_id}/players/{player_id}')
    def edit_player(run_id: str, player_id: str, data: PlayerUpdate, user=Depends(signed_in)):
        store.get(run_id, user)
        store.update_player(run_id, player_id, data.model_dump(exclude_none=True), user)
        return store.get(run_id, user)

    @application.delete('/api/runs/{run_id}/players/{player_id}')
    def remove_player(run_id: str, player_id: str, user=Depends(admin)):
        store.remove_player(run_id, player_id)
        return store.get(run_id, user)

    @application.post('/api/runs/{run_id}/start')
    def start_run(run_id: str, user=Depends(admin)):
        store.start(run_id)
        return store.get(run_id, user)

    @application.post('/api/runs/{run_id}/encounters', status_code=201)
    def add_encounter(run_id: str, data: EncounterCreate, user=Depends(admin)):
        store.add_encounter(run_id, data.model_dump(exclude_none=True))
        return store.get(run_id, user)

    @application.post('/api/runs/{run_id}/encounters/preview')
    def preview_add(run_id: str, data: EncounterCreate, user=Depends(admin)):
        return store.add_encounter(run_id, data.model_dump(exclude_none=True), preview=True)

    @application.post('/api/runs/{run_id}/encounters/{encounter_id}/preview')
    def preview_edit(run_id: str, encounter_id: str, data: EncounterUpdate, user=Depends(admin)):
        return store.update_encounter(run_id, encounter_id, data.model_dump(exclude_none=True), preview=True)

    @application.patch('/api/runs/{run_id}/encounters/{encounter_id}')
    def edit_encounter(run_id: str, encounter_id: str, data: EncounterUpdate, user=Depends(admin)):
        store.update_encounter(run_id, encounter_id, data.model_dump(exclude_none=True))
        return store.get(run_id, user)

    @application.post('/api/runs/{run_id}/players/{player_id}/package')
    def player_package(run_id: str, player_id: str, user=Depends(signed_in)):
        run = store.get(run_id, user)
        if run['viewer_id'] != player_id:
            raise StoreError(403, 'Das Spielerpaket gehört einem anderen Konto.')
        player = next(p for p in run['players'] if p['id']==player_id)
        profile = {'code': auth.pair_code(user['id'],run_id,player_id), 'base_url': base_url,
                   'run_id': run_id, 'player_id':player_id, 'game':player['game'], 'places':MAP_IDS,
                   'username':user['username'], 'run_name':run['name'], 'player_name':player['name'],
                   'name':f"{player['name']} – {run['name']}"[:60]}
        data = io.BytesIO()
        with ZipFile(data, 'w', compression=ZIP_DEFLATED) as archive:
            if NATIVE.is_file():
                archive.write(NATIVE, 'SoulLink.exe', compress_type=ZIP_STORED)
                instructions = 'SoulLink.exe per Doppelklick starten. Python ist enthalten.'
                switch = 'Im Programm den neuen Run auswählen.'
            else:
                for name in ('tracker.py','start_spieler.bat','run_wechseln.bat'):
                    archive.write(APP_DIR / 'client' / name, name)
                instructions = 'Python 3.12 für Windows installieren und start_spieler.bat starten.'
                switch = 'Client stoppen und run_wechseln.bat starten.'
            archive.write(APP_DIR / 'emulator' / 'hgss_encounter_tracker.lua', 'hgss_encounter_tracker.lua')
            archive.writestr('profile.json', json.dumps(profile))
            archive.writestr('START.txt', '\r\n'.join([
                'Soul Link für Windows · Persönlich, bitte nicht weitergeben.',
                '1. ZIP vollständig in einen eigenen Ordner entpacken. Erster Start innerhalb von 15 Minuten.',
                '2. ' + instructions + ' Bei der ersten Verbindung wird dein Gerät gekoppelt.',
                '3. Auf den gemeinsamen Start warten. Erst dann das Spiel beginnen.',
                '4. DeSmuME → Tools → Lua Scripting → New Lua Script Window → erzeugte SoulLink.lua öffnen.',
                '5. Skript und Tracker geöffnet lassen. Bei einer Störung vor dem nächsten Fang warten.',
                'Automatisch unterstützt wird die deutsche SoulSilver-Edition IPGD, Revision 0.',
                'Neuer Run? Lua anhalten und alle ausstehenden Meldungen übertragen. ' + switch,
                'Anschließend die neue SoulLink.lua laden. Das Paket im selben Ordner behalten.',
                'Abgelaufener Code? Im Dashboard in deiner Lobby ein neues Paket laden.']))
        return Response(data.getvalue(), media_type='application/zip',
                        headers={'Content-Disposition':'attachment; filename="SoulLink-Spieler.zip"'})

    @application.post('/api/device/runs')
    def assigned_runs(request: Request):
        with store.connection() as db:
            account = auth.device(db, bearer(request))['account_id']
        return {'runs': store.all({'id':account,'admin':False}, device=True)}

    @application.post('/api/events')
    def receive(packet: Packet, request: Request,
                x_clock_offset_ms: int = Header(0, ge=-86400000, le=86400000)):
        if packet.kind=='evolution' and packet.species_id not in (134,135,136,196,197,470,471):
            raise StoreError(422,'Unbekannte Evoli-Entwicklung.')
        return store.ingest(auth, bearer(request), packet.model_dump(exclude_none=True), x_clock_offset_ms)

    application.mount('/assets', StaticFiles(directory=WEB_DIR), name='assets')
    return application

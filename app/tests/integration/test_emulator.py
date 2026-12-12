"""Read-only tracker tests with a tiny, synthetic DS memory model.

Optional test dependency: python -m pip install lupa==2.8
The observer itself is run by a Lua 5.1 VM, including its Windows file protocol.
"""

from itertools import permutations
import json
from pathlib import Path
import struct

import pytest

lua51 = pytest.importorskip("lupa.lua51", reason="Install lupa==2.8 for DeSmuME observer tests")
SCRIPT = Path(__file__).resolve().parents[2] / "emulator" / "hgss_encounter_tracker.lua"

BASE = 0x0226F248
FIELD, PROCESS, CHILD, TASK, PARENT = [0x022A4000 + 0x100 * i for i in range(5)]
SETUP, SYSTEM, PARTY, LIVE, ENEMY, OTHER, EXTRA = [0x022A5000 + 0x1000 * i for i in range(7)]
MAP, SAVE, TEAM = BASE + 0xE224, BASE + 0xCFE0, BASE + 0xD080
ENEMY_PID = 0xE2B6D7AF
OWN_PID = 0xCAFEF00D
T0 = 1788707659000


def crypt(words, seed):
    encrypted = bytearray()
    for word in words:
        seed = (0x41C64E6D * seed + 0x6073) & 0xFFFFFFFF
        encrypted.extend(struct.pack("<H", word ^ (seed >> 16)))
    return encrypted


def pk4(pid, species, hp=10, *, level=5, egg=False):
    """Build a full encrypted record independently of the observer."""
    blocks = [[(i * 43 + j * 17411) % 65536 for j in range(16)] for i in range(4)]
    blocks[0][0] = species
    blocks[1][9] = 0x4000 if egg else 0
    order = list(permutations(range(4)))[(pid >> 13 & 31) % 24]
    data = [word for index in order for word in blocks[index]]
    checksum = sum(data) & 0xFFFF
    header = struct.pack("<IHH", pid, 0, checksum)
    stats = [0, 0, 0xFC00 | level, hp, 23] + [0] * 44
    return header + crypt(data, checksum) + crypt(stats, pid)


class Game:
    """Expose just enough of the DeSmuME API to run the real after-frame callback."""

    def __init__(self, path, *, code=b"IPGD", version=0, game="SoulSilver", **config):
        self.path = path
        self.ram = bytearray(4194304)
        self.config = dict(
            player_id="user-1", run_id="run-1", out_dir=str(path),
            game=game, **config,
        )
        self.set_bytes(0x02FFFE0C, code)
        self.set_bytes(0x02FFFE1E, bytes([version]))
        self.set(0x0211184C, BASE)
        self.set(0x0211186C, BASE)
        self.set(BASE + 0x1C, FIELD)
        self.set(FIELD, PROCESS)
        self.set(FIELD + 0x0C, SAVE)
        self.set(FIELD + 0x20, MAP)
        self.set(MAP, 33)
        self.team = pk4(OWN_PID, 155)
        self.party(TEAM, self.team)
        self.start_script()

    def set_bytes(self, addr, data):
        offset = addr % len(self.ram)
        self.ram[offset:offset+len(data)] = data

    def set(self, addr, value):
        self.set_bytes(addr, struct.pack("<I", value))

    def get(self, addr):
        return struct.unpack_from("<I", self.ram, addr % len(self.ram))[0]

    def party(self, addr, *team):
        self.set(addr, 6)
        self.set(addr+4, len(team))
        for i, member in enumerate(team):
            self.set_bytes(addr+8+236*i, member)

    def start_script(self):
        lua = lua51.LuaRuntime()
        self.api = lua.globals()
        self.api.memory = lua.table(
            readbyte=lambda p: self.ram[p % len(self.ram)],
            readword=lambda p: self.get(p) & 0xFFFF,
            readdwordunsigned=self.get,
        )
        self.api.bit = lua.table(bxor=lambda a, b: a ^ b)
        self.api.SOULLINK_CONFIG = lua.table(
            places=lua.table_from({33: "r29", 34: "r30", 67: "cherry"}), **self.config
        )
        lua.execute("emu={registerafter=function(fn) frame=fn end}; print=function() end")
        self.api.epoch = T0 // 1000
        lua.execute("os.time=function() return epoch end")
        lua.execute(SCRIPT.read_text(encoding="utf-8"))

    def battle(self, *, kind=0, pokemon=None, location=33, terrain=2, fishing=0, vehicle=0):
        self.set(MAP, location)
        self.set(FIELD+0x10, TASK)
        self.set(TASK, PARENT)
        self.set(TASK+0x18, FIELD)
        self.set(TASK+0x0C, SETUP)
        self.set(PARENT+0x18, FIELD)
        self.set(PARENT+0x0C, FIELD+0x60)
        self.set(FIELD+0x70, SETUP)
        self.set(PROCESS+4, CHILD)
        self.set(CHILD+0x0C, 12)
        self.set(CHILD+0x18, SETUP)
        self.set(CHILD+0x1C, SYSTEM)
        self.set(SYSTEM+0x2C, kind)
        self.set(SYSTEM+0x68, LIVE)
        self.set(SETUP, kind)
        self.set(SETUP+0x14, 0)
        self.set(SETUP+0x158, location)
        self.set(SETUP+0x1C0, SAVE)
        self.set(SETUP+0x1D0, fishing)
        self.set(SETUP+0x150, terrain)
        self.set(BASE+0xE294, vehicle)
        for i, addr in enumerate((PARTY, ENEMY, OTHER, EXTRA)):
            self.set(SETUP+4+i*4, addr)
        self.party(PARTY, self.team)
        self.party(LIVE, self.team)
        self.party(OTHER)
        self.party(EXTRA)
        self.party(ENEMY, pokemon or pk4(ENEMY_PID, 315, level=8))

    def finish(self):
        self.set(PROCESS+4, 0)
        self.set(FIELD+0x10, 0)

    def frame(self, ms=50):
        self.api.epoch = (T0+ms) // 1000
        (self.path/"clock.txt").write_text(str(T0+ms), encoding="ascii")
        self.api.frame()

    def events(self):
        entries = [json.loads(p.read_text(encoding="utf-8")) for p in self.path.glob("*.json")
                   if p.name != "heartbeat.json"]
        return sorted(entries, key=lambda e: e["at_ms"])

    def beat(self):
        return json.loads((self.path/"heartbeat.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("order", range(32))
def test_decrypt_all_shuffle_codes(tmp_path, order):
    game = Game(tmp_path)
    pid = 0xF0000001 | order << 13
    game.battle(pokemon=pk4(pid, 493, level=99))
    game.frame()
    event, = game.events()
    assert (event["pokemon_id"], event["species_id"], event["level"]) == (f"{pid:08X}", 493, 99)
    assert event["at_ms"] == T0 + 50
    assert (event["run_id"], event["player_id"]) == ("run-1", "user-1")


@pytest.mark.parametrize("terrain,rod,vehicle,expected", [
    (2, 0, 0, "land"), (5, 0, 1, "land"), (7, 1, 0, "fish"),
    (7, 1, 2, "fish"), (7, 0, 2, "surf"), (2, 1, 0, None),
    (7, 0, 0, None), (7, 2, 2, None),
])
def test_methods(tmp_path, terrain, rod, vehicle, expected):
    game = Game(tmp_path)
    game.battle(location=67, terrain=terrain, fishing=rod, vehicle=vehicle)
    game.frame()
    if expected:
        event, = game.events()
        assert (event["place_id"], event["method"]) == ("cherry", expected)
    else:
        assert not game.events()
        assert game.beat()["state"] == "warning"


@pytest.mark.parametrize("flag,expected", enumerate(["ko", "failed", "failed", "caught", "run", "run"], 1))
def test_late_result_and_reload(tmp_path, flag, expected):
    game = Game(tmp_path)
    game.battle()
    game.set(PROCESS+4, 0)
    game.frame(15)
    assert not game.events()
    game.set(PROCESS+4, CHILD)
    game.frame(250)
    game.frame(251)
    first, = game.events()
    assert first["at_ms"] == T0+15  # time of owning task, before overlay
    # The spool may have already been consumed before Lua restarts.
    (tmp_path/(first["event_id"]+".json")).unlink()
    game.start_script()
    game.frame(450)
    assert not game.events()
    game.set(PROCESS+4, 0)
    game.set(FIELD+0x10, PARENT)
    game.set(SETUP+0x14, flag)
    game.start_script()  # only the owning parent task remains at restart
    game.frame(833)
    game.frame(884)
    result, = game.events()
    assert result["kind"] == "result" and result["status"] == expected
    assert result["battle_id"] == first["battle_id"]
    assert result["at_ms"] == T0+833
    game.finish()
    game.frame(950)
    game.battle()
    game.frame(1044)
    assert game.events()[1]["battle_id"] != first["battle_id"]
    assert not list(tmp_path.glob("*.tmp"))


def test_starter_only_on_first_selection(tmp_path):
    game = Game(tmp_path)
    game.set(MAP, 61)
    game.frame()
    assert not game.events()
    game.party(TEAM)
    game.frame()
    game.party(TEAM, pk4(0xCAFED00D, 131))
    game.frame()
    game.frame()
    event, = game.events()
    assert event["kind"] == "starter" and event["method"] == "starter"
    assert event["species_id"] == 131
    assert event["place_id"] == "newbark"


def test_party_change_outside_lab_is_not_starter(tmp_path):
    game = Game(tmp_path)
    game.party(TEAM)
    game.frame()
    game.party(TEAM, game.team)
    game.frame(150)
    assert not game.events()


@pytest.mark.parametrize("kind", [1, 2049])
def test_ko_before_healing_even_in_trainer_battle(tmp_path, kind):
    game = Game(tmp_path)
    game.battle(kind=kind)
    game.frame()
    game.party(LIVE, pk4(0x1234, 39, hp=0))  # foreign participant
    game.frame()
    assert not game.events()
    # Evolution does not change the PID. Capture 0 HP before the party heals.
    game.party(LIVE, pk4(OWN_PID, 156, hp=0))
    game.frame(513)
    game.party(LIVE, game.team)
    game.frame(600)
    game.party(TEAM, pk4(OWN_PID, 156, hp=0))
    game.frame(800)
    event, = game.events()
    assert (event["kind"], event["pokemon_id"], event["species_id"]) == ("faint", f"{OWN_PID:08X}", 156)
    assert event["at_ms"] == T0 + 513


@pytest.mark.parametrize("options", [
    dict(version=1), dict(code=b"ABCD"), dict(code=b"IPGE"),
    dict(code=b"IPKD", game="HeartGold"), dict(game="HeartGold"),
])
def test_reject_rom(tmp_path, options):
    game = Game(tmp_path, **options)
    game.battle()
    game.frame()
    assert game.beat()["state"] == "error"
    assert not game.events()


@pytest.mark.parametrize("address,value", [
    (FIELD+0x0C, SAVE+4), (SETUP+0x1C0, SAVE+4), (SETUP+0x158, 67),
    (TASK+0x18, 0), (CHILD+0x18, TASK), (PROCESS+4, 0),
    (PARENT, TASK), (SETUP, 1024), (SETUP, 65536), (ENEMY+4, 5),
])
def test_ignore_foreign_or_invalid_candidates(tmp_path, address, value):
    game = Game(tmp_path)
    game.battle()
    game.set(address, value)
    game.frame()
    assert not game.events()


def test_no_guessing_on_unknown_map_or_damaged_records(tmp_path):
    game = Game(tmp_path)
    game.battle(location=511)
    game.frame()
    assert game.beat()["state"] == "warning"
    game.battle(pokemon=pk4(ENEMY_PID, 151, egg=True))
    game.frame()
    game.battle()
    game.set(ENEMY+8+0x24, 0)
    game.frame()
    assert not game.events()


def test_failed_write_retains_original_start_time(tmp_path):
    game = Game(tmp_path)
    game.battle()
    blocked = tmp_path / "battle.state.tmp"
    blocked.mkdir()
    game.frame(100)
    assert not game.events() and game.beat()["state"] == "error"
    blocked.rmdir()
    game.frame(1304)
    event, = game.events()
    assert event["at_ms"] == T0+100
    assert game.beat()["state"] == "battle"



def test_generated_wrapper_forwards_safely_and_stops_after_switch(tmp_path):
    from app.client.tracker import Tracker
    from test_client import package

    t = Tracker(package(tmp_path))
    t.prepare()
    game = Game(t.out_dir)
    game.api.dofile((tmp_path / "SoulLink.lua").as_posix())
    game.battle()
    game.frame()
    first, = game.events()
    assert first["place_id"] == "r29"
    assert first["run_id"] == "run-1"
    t.active_file.write_text("new-profile")
    game.set(SETUP + 0x14, 4)
    game.frame(1304)
    assert game.events() == [first]
    assert game.beat()["state"] == "error"


@pytest.mark.parametrize("species", [134, 135, 136, 196, 197, 470, 471])
def test_eevee_evolution_observed_on_first_load_once_per_pid(tmp_path, species):
    game = Game(tmp_path)
    game.party(TEAM, pk4(OWN_PID, species))
    game.frame()
    game.frame()
    first, = game.events()
    assert first["kind"] == "evolution"
    assert (first["species_id"], first["level"], first["pokemon_id"]) == (species, 5, f"{OWN_PID:08X}")
    (tmp_path/(first["event_id"]+".json")).unlink()
    game.start_script()
    game.frame(2333)
    assert not game.events()


def test_evolution_after_catching_eevee_and_two_members(tmp_path):
    game = Game(tmp_path)
    game.party(TEAM, pk4(OWN_PID, 133))
    game.frame()
    assert not game.events()
    game.party(TEAM, pk4(OWN_PID, 136), pk4(0x0000FACE, 470))
    game.frame(500)
    first, second = game.events()
    assert first["kind"] == second["kind"] == "evolution"
    assert first["event_id"] != second["event_id"]
    assert {first["species_id"], second["species_id"]} == {136, 470}

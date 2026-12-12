"""Replay archived local diagnostic captures without copying party data or identifiers.

Run from lua-restart:
    python app/tests/integration/replay_hgss.py <capture-directory>

Requires pytest and lupa 2.8. No ROM, emulator, network or live database.
Only aggregate observations are printed. Outputs are isolated per sample.
"""
from collections import Counter
import json
from pathlib import Path
import sys
import tempfile

from test_emulator import Game, CHILD, SETUP, PROCESS, LIVE, PARTY, MAP, TEAM


def observations(game):
    for event in game.events():
        if event["kind"] == "start":
            yield "start:" + event["place_id"] + ":" + event["method"]
        elif event["kind"] == "result":
            yield "result:" + event["status"]
        else:
            yield event["kind"]


def snapshots(folder):
    counts = Counter()
    for path in folder.glob("ram-*.bin"):
        if path.stat().st_size != 0x400000:
            continue
        with tempfile.TemporaryDirectory() as working:
            game = Game(Path(working))
            game.ram[:] = path.read_bytes()
            game.frame()
            counts["heartbeat:" + game.beat()["state"]] += 1
            counts.update(observations(game))
    return counts


def members(hex_team):
    data = bytes.fromhex(hex_team)
    assert len(data) % 236 == 0
    return [data[i:i+236] for i in range(0, len(data), 236)]


def replay_battle(frames):
    """The diagnostic JSONL did not include complete memory images.

    Restore only recorded PK4 bytes, map IDs, battle types, outcome flags and
    (v0.5 only) terrain/rod. Provide synthetic ownership pointers and use the
    land fixture when terrain was not logged. Never infer method evidence from
    those v0.3/v0.4 fixtures.
    """
    first = frames[0]
    context = first.get("battle_context_raw", {})
    known = context.get("terrain_raw") is not None
    kind = first["resolution"]["selected"]["battle_type_raw"]
    result = Counter()
    with tempfile.TemporaryDirectory() as working:
        game = Game(Path(working))
        enemy = members(first["battle_enemy"])[0]
        game.battle(
            kind=kind, location=first["field_map"], pokemon=enemy,
            terrain=context.get("terrain_raw", 2),
            fishing=context.get("fishing_marker_candidate_raw", 0),
            vehicle=first.get("candidate_vehicle", 0),
        )
        for index, row in enumerate(frames):
            team = members(row["party"])
            game.party(TEAM, *team)
            game.party(PARTY, *members(row["battle_player"]))
            player = row.get("current_battle_party", {}).get("player")
            game.party(LIVE, *members(player["raw"]) if player else team)
            game.set(PROCESS+4, CHILD if row["resolver_status"] == "candidate_in_active_chain" else 0)
            game.set(SETUP + 0x14, row["outcome_raw"])
            game.frame(index*50 + 10)
        for label in observations(game):
            if label.startswith("start:") and not known:
                label = "start:method_not_recorded"
            result[label] += 1
        events = game.events()
        starts = [event for event in events if event["kind"] == "start"]
        ends = [event for event in events if event["kind"] == "result"]
        if kind != 0:
            assert not starts and not ends
            result["excluded:trainer_or_tutorial"] += 1
        else:
            assert len(starts) == 1, (game.beat()["state"], len(starts))
            observed = frames[-1]["outcome_raw"]
            assert len(ends) == int(observed > 0)
            if ends:
                assert starts[0]["battle_id"] == ends[0]["battle_id"]
                assert ends[0]["status"] == (None, "ko", "failed", "failed", "caught", "run", "run")[observed]
            else:
                result["pending:no_recorded_outcome"] += 1
    return result


def traces(path):
    selected, previous, counts, last = [], None, Counter(), None
    with path.open(encoding="utf-8") as file:
        for line in file:
            item = json.loads(line)
            if (last and last["session"] == item["session"] and last.get("field_map") == 61
                    and item.get("field_map") == 61 and last.get("candidate_count") == 0
                    and item.get("candidate_count") == 1):
                with tempfile.TemporaryDirectory() as working:
                    game = Game(Path(working))
                    game.set(MAP, 61)
                    for row in (last, item):
                        game.party(TEAM, *members(row["party"]))
                        game.frame()
                    assert list(observations(game)) == ["starter"]
                    counts["starter"] += 1
            last = item
            if item.get("outcome_raw", -1) < 0:
                continue
            identity = item["session"], item["resolution"]["instance"]
            if previous != identity:
                if selected:
                    counts.update(replay_battle(selected))
                previous, selected = identity, []
            # Reduce repeated identical snapshots. Keep each changed party and outcome.
            if selected and all(selected[-1].get(k) == item.get(k) for k in (
                "outcome_raw", "party", "battle_player", "current_battle_party",
                "battle_enemy", "resolver_status", "battle_context_raw",
            )):
                continue
            selected.append(item)
    if selected:
        counts.update(replay_battle(selected))
    return counts


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    summary = {"recorded_ram": snapshots(folder)}
    for filename in ("probe-v3.jsonl", "probe-v4.jsonl"):
        if (folder/filename).is_file():
            summary[filename] = traces(folder / filename)
    print(json.dumps(summary, indent=2, sort_keys=True))

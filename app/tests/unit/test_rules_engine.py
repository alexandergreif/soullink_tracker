"""Executable examples for the authoritative rules. No emulator or network required."""
from copy import deepcopy
from hashlib import sha256
from itertools import permutations

import pytest

from app.src.services.rules_engine import family_id, lock_id, project


def encounter(t, pid, species, status='caught', place='r29', method='land', **extra):
    return {
        'id': f'{t}-{pid}', 'player_id': pid, 'species_id': species,
        'place_id': 'newbark' if method == 'starter' else place, 'method': method,
        'started_ms': t, 'status': status, 'level': 5, **extra,
    }


def game(*events, slots=2, **rules):
    return project({
        'players': [{'id': p, 'name': p.upper()} for p in 'abc'[:slots]],
        'slots': slots, 'rules': rules, 'encounters': list(events),
    })


def test_dex_matches_all_verified_families():
    ids = [family_id(i) for i in range(1, 494)]
    assert len(set(ids)) == 247
    # From python -m app.tests.verify_families, see FAMILIEN.md
    expected = '61cbca7f79aca92abebe7836620c5d74fb1de82817cb2ea92d5881f7d9d91091'
    assert sha256(','.join(map(str, ids)).encode()).hexdigest() == expected
    assert family_id(489) != family_id(490)
    assert family_id(29) != family_id(32)
    assert family_id(313) != family_id(314)
    with pytest.raises(KeyError):
        family_id(494)


@pytest.mark.parametrize('ids', (
    [106, 107, 236, 237], [133, 134, 135, 136, 196, 197, 470, 471],
    [172, 25, 26], [265, 266, 267, 268, 269], [280, 281, 282, 475],
    [290, 291, 292], [361, 362, 478], [43, 44, 45, 182], [60, 61, 62, 186],
))
def test_babies_and_every_branch_share_the_family(ids):
    assert set(filter(lambda i: family_id(i) == family_id(ids[0]), range(1, 494))) == set(ids)


def test_only_eevee_species_have_separate_lock_keys():
    eevee = [133, 134, 135, 136, 196, 197, 470, 471]
    assert {family_id(i) for i in eevee} == {133}
    assert lock_id(133) is None
    for i in range(1, 494):
        if i != 133:
            assert lock_id(i) == (i if i in eevee else family_id(i))
    run = game(*(encounter(i, 'a', species, place=f'r{29+i}') for i, species in enumerate(eevee)))
    assert all(e['decision'] == 'valid' for e in run['encounters'])
    assert [l['lock_id'] for l in run['locks']] == eevee[1:]
    assert {l['family_id'] for l in run['locks']} == {133}


def test_eevee_is_not_a_blanket_exception_for_other_branches():
    run = game(encounter(1, 'a', 134), encounter(2, 'b', 133),
               encounter(3, 'b', 106, place='r30'), encounter(4, 'a', 107, place='r30'))
    assert [e['decision'] for e in run['encounters']] == ['valid', 'valid', 'valid', 'duplicate']
    assert run['links'][0]['state'] == 'active'


@pytest.mark.parametrize('species', [134, 135, 136, 196, 197, 470, 471])
def test_same_species_of_eevee_line(species):
    a, b = encounter(1, 'a', species), encounter(2, 'b', species)
    game(a, b)
    assert b['decision'] == 'duplicate'
    assert 'Art' in b['reason']


def test_eevee_repeats_even_in_same_link_evolution_locks_one_species():
    a = encounter(1, 'a', 133, evolutions=[dict(at_ms=3, species_id=134)])
    b = encounter(2, 'b', 133, evolutions=[dict(at_ms=5, species_id=135)])
    again = encounter(6, 'a', 133, place='r30')
    illegal = encounter(7, 'b', 134, place='r30')
    other = encounter(8, 'b', 136, place='r30')
    run = game(a, b, again, illegal, other)
    assert a['species_id'] == b['species_id'] == 133
    assert [e['current_species_id'] for e in run['encounters']] == [134, 135, 133, 134, 136]
    assert [e['decision'] for e in run['encounters']] == ['valid', 'valid', 'valid', 'duplicate', 'valid']
    assert [l['lock_id'] for l in run['locks']] == [134, 135, 136]
    assert [l['state'] for l in run['links']] == ['active', 'active']


def test_eevee_conflict_with_battle_already_in_progress_and_correction():
    a = encounter(1, 'a', 133, evolutions=[dict(at_ms=9, species_id=197)])
    b = encounter(2, 'b', 25)
    wild = encounter(8, 'b', 197, status='encountered', place='r30')
    run = game(wild, b, a)
    assert a['evolution_conflict'] and 'Nachtara' in a['evolution_reason']
    assert a['link_state'] == b['link_state'] == 'blocked'
    assert wild['decision'] == 'valid' and wild['link_state'] == 'open'
    assert next(l for l in run['locks'] if l['lock_id'] == 197)['encounter_id'] == wild['id']
    # A late observation places the evolution before the wild start.
    a['evolutions'][0]['at_ms'] = 7
    project(run)
    assert not a['evolution_conflict'] and not a['evolution_reason']
    assert a['link_state'] == b['link_state'] == 'active'
    assert wild['decision'] == 'duplicate' and wild['remaining'] == 2
    assert next(l for l in run['locks'] if l['lock_id'] == 197)['encounter_id'] == a['id']


def test_duplicate_evolution_blocks_only_the_later_link_and_keeps_real_death():
    first = encounter(1, 'a', 133, evolutions=[dict(at_ms=6, species_id=470)])
    later = encounter(3, 'a', 133, place='r30', evolutions=[dict(at_ms=7, species_id=470)])
    run = game(first, encounter(2, 'b', 7), later, encounter(4, 'b', 19, place='r30'))
    assert first['link_state'] == 'active' and not first['evolution_conflict']
    assert later['link_state'] == 'blocked' and later['evolution_conflict']
    later['fainted_ms'] = 10
    project(run)
    assert later['link_state'] == 'dead' and later['evolution_conflict']
    assert [l['lock_id'] for l in run['locks']].count(470) == 1


def test_ordinary_evolution_updates_current_form_without_an_extra_lock():
    event = encounter(1, 'a', 172, evolutions=[dict(at_ms=4, species_id=26), dict(at_ms=2, species_id=25)])
    run = game(event)
    assert event['current_species_id'] == 26 and not event['evolution_conflict']
    assert [l['lock_id'] for l in run['locks']] == [25]


def test_empty():
    run = game()
    assert run['links'] == run['locks'] == []


def test_lock_at_start_no_cherry_picking_and_no_charge_for_closed_chance():
    first = encounter(1, 'a', 26, 'encountered')
    blocked = encounter(2, 'b', 172, 'ko')
    illegal = encounter(3, 'a', 1)
    same_player = encounter(4, 'a', 25, 'run', place='r30')
    run = game(first, blocked, illegal, same_player)
    assert [e['decision'] for e in run['encounters']] == ['valid', 'duplicate', 'closed', 'duplicate']
    assert first['remaining'] == illegal['attempt'] == 0
    assert blocked['remaining'] == same_player['remaining'] == 2
    assert run['locks'] == [dict(lock_id=25, family_id=25, species_id=26, player_id='a', encounter_id=first['id'])]
    assert run['links'][0]['members'][0]['state'] == 'battle'
    assert run['links'][0]['members'][1]['state'] == 'search'
    assert game(encounter(1, 'a', 25))['encounters'][0]['decision'] == 'valid'


def test_third_duplicate_loses_only_this_slot_for_the_whole_team():
    events = [
        encounter(1, 'a', 280, place='r30'),
        encounter(2, 'a', 1), encounter(3, 'b', 281, 'run'),
        encounter(4, 'c', 282, 'failed'), encounter(5, 'b', 475, 'ko'),
        encounter(6, 'b', 475, 'caught', fainted_ms=7),
        encounter(8, 'c', 25), encounter(9, 'c', 26, method='fish'),
    ]
    run = game(*events, slots=3)
    assert [e['attempt'] for e in events] == [1, 1, 1, 1, 2, 3, 0, 1]
    assert [e['remaining'] for e in events] == [0, 0, 2, 2, 1, 0, 0, 0]
    assert [e['decision'] for e in events[5:]] == ['duplicate', 'closed', 'valid']
    _, land, fish = run['links']
    assert land['state'] == 'lost'
    assert [m['attempts'] for m in land['members']] == [1, 3, 1]
    assert all(m['remaining'] == 0 and m['state'] == 'lost' for m in land['members'])
    assert fish['state'] == 'open'


def test_third_encounter_can_be_valid_and_no_partial_link():
    run = game(
        encounter(1, 'a', 152), encounter(2, 'b', 153), encounter(3, 'b', 154),
        encounter(4, 'b', 155), slots=3,
    )
    link = run['links'][0]
    assert link['state'] == 'open'
    assert [m['attempts'] for m in link['members']] == [1, 3, 0]
    assert [m['remaining'] for m in link['members']] == [0, 0, 3]
    assert [m['state'] for m in link['members']] == ['caught', 'caught', 'search']
    run['encounters'].append(encounter(5, 'c', 158))
    assert project(run)['links'][0]['state'] == 'active'


@pytest.mark.parametrize('status', ['ko', 'failed', 'run'])
def test_failing_ends_group_chance_only_when_it_happened(status):
    loser = encounter(10, 'a', 172, status, ended_ms=30)
    simultaneous = encounter(20, 'b', 280, ended_ms=40)
    late = encounter(30, 'c', 155)
    run = game(late, simultaneous, loser, encounter(50, 'a', 475, place='r31'),
               encounter(51, 'b', 26, place='r31'), slots=3)
    assert [e['decision'] for e in run['encounters']] == ['valid', 'valid', 'closed', 'duplicate', 'duplicate']
    assert run['links'][0]['state'] == 'lost'
    assert {lock['family_id'] for lock in run['locks']} == {25, 280}
    assert simultaneous['status'] == 'caught' and simultaneous['link_state'] == 'lost'


def test_fishing_in_a_town_and_surf_sharing_can_be_recomputed():
    run = game(
        encounter(1, 'a', 1, 'ko', place='cherry'),
        encounter(2, 'a', 4, place='cherry', method='fish'),
        encounter(3, 'b', 7, place='cherry', method='surf'),
        encounter(4, 'a', 25, place='cherry', method='surf'),
        encounter(5, 'a', 37, place='cherry', method='fish'),
    )
    assert [l['state'] for l in run['links']] == ['lost', 'open', 'active']
    run['rules']['surf_separate'] = False
    project(run)
    assert [l['state'] for l in run['links']] == ['lost', 'active']
    assert run['encounters'][2]['method'] == 'surf'
    assert run['encounters'][2]['category'] == 'fish'
    assert [e['decision'] for e in run['encounters'][-2:]] == ['closed', 'closed']
    assert {l['species_id'] for l in run['locks']} == {1, 4, 7}


@pytest.mark.parametrize('method', ['starter', 'fish', 'surf', 'land'])
def test_faint_kills_entire_link_and_keeps_locks(method):
    run = game(
        encounter(1, 'a', 25, method=method, fainted_ms=5), encounter(2, 'b', 4, method=method),
        encounter(3, 'c', 7, method=method), encounter(6, 'b', 26, place='r32'), slots=3,
    )
    link = run['links'][0]
    assert link['state'] == 'dead'
    assert all(m['state'] == 'dead' for m in link['members'])
    assert run['encounters'][3]['decision'] == 'duplicate'
    assert len(run['locks']) == 3
    assert all(e['status'] == 'caught' for e in run['encounters'])


def test_faint_in_pending_link_cannot_be_undone_by_later_catch():
    run = game(encounter(1, 'a', 155, fainted_ms=4), encounter(2, 'b', 4, ended_ms=5))
    assert run['links'][0]['state'] == 'dead'


def test_legendary_exemption_is_optional_but_starters_must_always_differ():
    a, b = encounter(1, 'a', 249), encounter(2, 'b', 249)
    assert game(a, b)['links'][0]['state'] == 'active'
    assert game(a, b, legendary=False)['links'][0]['state'] == 'open'
    assert b['decision'] == 'duplicate'
    a.update(method='starter', place_id='newbark')
    b.update(method='starter', place_id='newbark')
    run = game(a, b, encounter(3, 'c', 155, method='starter'), slots=3)
    assert b['decision'] == 'conflict'
    assert run['links'][0]['state'] == 'lost'
    assert [lock['species_id'] for lock in run['locks']] == [155]
    b['species_id'] = 7
    assert project(run)['links'][0]['state'] == 'active'


def test_starter_conflict_correction_does_not_consume_wild_slot():
    a = encounter(1, 'a', 236, method='starter')
    b = encounter(2, 'b', 107, method='starter')
    c = encounter(3, 'b', 237, place='newbark')
    run = game(a, b, c)
    assert [e['decision'] for e in run['encounters']] == ['valid', 'conflict', 'duplicate']
    assert [link['method'] for link in run['links']] == ['starter', 'land']
    b['species_id'] = 7
    project(run)
    assert run['links'][0]['state'] == 'active'
    assert c['remaining'] == 2


def test_ties_and_reversed_delivery_replay_in_one_canonical_order():
    events = [
        encounter(11, 'c', 475, 'ko', place='r31', ended_ms=12),
        encounter(10, 'b', 282, 'failed', ended_ms=25),
        encounter(10, 'a', 280, ended_ms=20),
        encounter(13, 'b', 155),
        encounter(21, 'c', 7),
    ]
    expected = game(*deepcopy(events), slots=3)
    assert expected['links'][0]['state'] == 'active'
    assert [e['decision'] for e in expected['encounters']] == [
        'valid', 'duplicate', 'duplicate', 'valid', 'valid',
    ]
    for ordering in permutations(events):
        assert game(*deepcopy(ordering), slots=3) == expected
    replayed = deepcopy(expected)
    assert project(replayed) == expected


def test_voiding_first_encounter_recomputes_all_effects_without_erasing_facts():
    a, b = encounter(1, 'a', 25), encounter(2, 'b', 172, 'run')
    c = encounter(3, 'b', 155)
    run = game(a, b, c)
    assert run['links'][0]['state'] == 'active'
    a['void'] = True
    project(run)
    assert [e['decision'] for e in run['encounters']] == ['void', 'valid', 'closed']
    assert run['links'][0]['state'] == 'lost'
    assert run['locks'][0]['player_id'] == 'b'
    assert c['status'] == 'caught' and c['attempt'] == 0
    a['void'] = False
    assert project(run)['links'][0]['state'] == 'active'

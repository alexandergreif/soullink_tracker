"""Deterministic run projection. Call inside the same transaction as the input change.

The store supplies validated, uniquely identified observations. Only the observations
are authoritative. Old projections are disposable, even after an admin correction.
"""
from ..models.families import family_id
from ..models.species_reference import LEGENDARY_SPECIES


_FAILURE = {'ko': 'Das wilde Pokémon ist K. o.', 'run': 'Flucht.', 'failed': 'Fang gescheitert.'}
_EEVEE_FORMS = {
    134: 'Aquana', 135: 'Blitza', 136: 'Flamara', 196: 'Psiana', 197: 'Nachtara',
    470: 'Folipurba', 471: 'Glaziola',
}


def lock_id(species_id: int) -> int | None:
    """Eevee itself repeats. Each of its evolutions can be claimed exactly once."""
    if species_id == 133:
        return None
    return species_id if species_id in _EEVEE_FORMS else family_id(species_id)


def _lock(e, species_id):
    return {
        'lock_id': lock_id(species_id), 'family_id': family_id(species_id), 'player_id': e['player_id'],
        'encounter_id': e['id'], 'species_id': species_id,
    }


def _evolve(e, species_id, players, locks):
    e['current_species_id'] = species_id
    if e['species_id'] != 133 or species_id not in _EEVEE_FORMS:
        return
    owner = locks.setdefault(species_id, _lock(e, species_id))
    if owner['encounter_id'] != e['id']:
        reason = (f"{players[e['player_id']]} · {_EEVEE_FORMS[species_id]} ist schon durch "
                  f"{players[owner['player_id']]} gesperrt. Link nicht einsetzen. Host muss Verlauf prüfen.")
        e.update(evolution_conflict=True, evolution_reason=reason)


def _new_link(place, category, players):
    return {
        'place_id': place, 'method': category, 'state': 'open',
        'reason': 'Noch nicht vollständig. Nicht einsetzen.',
        'members': [
            {'player_id': pid, 'encounter_id': None, 'state': 'search',
             'attempts': 0, 'remaining': 1 if category == 'starter' else 3}
            for pid in players
        ],
    }


def _close(link, state, reason):
    if link['state'] in ('open', 'active'):
        link.update(state=state, reason=reason)


def _begin(e, link, member, players, locks, starters, legendary):
    pid, family = e['player_id'], e['family_id']
    starter = e['category'] == 'starter'
    # Even a late third starter is a binding choice if the first two conflict.
    if not starter and link['state'] != 'open':
        e.update(decision='closed', reason='Diese Chance ist für das Team beendet.')
        return
    if member['encounter_id'] is not None or (starter and member['attempts']):
        reason = 'Starter bereits gewählt. Bei einem Fehler die erste Wahl korrigieren.' if starter else (
            'Die erste gültige Begegnung war bereits verbindlich. Nicht fangen.'
        )
        e.update(decision='closed', reason=reason)
        return

    member['attempts'] += 1
    e['attempt'] = member['attempts']
    exempt = legendary and e['species_id'] in LEGENDARY_SPECIES
    owner = locks.get(e['lock_id'])
    if starter:
        member['remaining'] = 0
        # The starter family constraint also applies to exempt legendary species.
        if family in starters or owner:
            reason = 'Starter brauchen verschiedene, freie Familien. Wahl prüfen und korrigieren.'
            e.update(decision='conflict', reason=reason)
            _close(link, 'lost', reason)
            return
        starters.add(family)
    elif owner:
        member['remaining'] -= 1
        e.update(decision='duplicate', remaining=member['remaining'])
        if member['remaining']:
            scope = 'Art' if family == 133 else 'Familie'
            e['reason'] = f"{players[owner['player_id']]} hat die {scope} gesperrt. Weitersuchen."
        else:
            e['reason'] = 'Drittes Duplikat. Chance für alle verloren.'
            _close(link, 'lost', f"{players[pid]} hatte drei Duplikate. Nicht einsetzen.")
        return

    if not exempt and e['lock_id'] is not None:
        locks[e['lock_id']] = _lock(e, e['species_id'])
    e.update(decision='valid', reason='Starter gewählt.' if starter else 'Verbindlich. Jetzt fangen.')
    member.update(encounter_id=e['id'], state='battle', remaining=0)


def _finish(e, link, member, player_name, slots):
    if e['status'] == 'caught':
        member['state'] = 'caught'
        e['reason'] = 'Starter gewählt.' if e['category'] == 'starter' else 'Gefangen.'
        if (link['state'] == 'open' and len(link['members']) == slots
                and all(m['state'] == 'caught' for m in link['members'])):
            link.update(state='active', reason='Alle haben gefangen. Link einsatzbereit.')
    else:
        e['reason'] = _FAILURE[e['status']]
        _close(link, 'lost', f"{player_name} · {e['reason']} Für alle verloren.")


def _key(e):
    category = e['category']
    return ('newbark' if category == 'starter' else e['place_id'], category)


def project(run):
    """Rebuild locks, decisions, individual attempts and entire links in event time.

    Use a total order independent of delivery. At a timestamp, close older battles
    before processing new starts. Same-ms starts tie-break by stable encounter ID.
    Same-ms results of new starts run afterwards, then team faints and evolutions.
    """
    rules = run['rules']
    players = {p['id']: p['name'] for p in run['players']}
    links, locks, starters = {}, {}, set()
    timeline = []
    encounters = run['encounters']
    encounters.sort(key=lambda e: (e['started_ms'], e['id']))
    for e in encounters:
        category = e['method']
        if category == 'surf' and not rules.get('surf_separate', True):
            category = 'fish'
        e.update(category=category, family_id=family_id(e['species_id']), lock_id=lock_id(e['species_id']),
                 current_species_id=e['species_id'], evolution_conflict=False, evolution_reason='',
                 attempt=0, remaining=0,
                 decision='void', reason='Storniert.', link_state=None)
        if e.get('void'):
            continue
        if e['player_id'] not in players:
            e.update(decision='conflict', reason='Spieler gehört nicht zum Run.')
            continue
        start = e['started_ms']
        timeline.append((start, 1, e['id'], 0, e))
        if e['status'] != 'encountered':
            end = max(start, e.get('ended_ms') or start)
            timeline.append((end, 0 if end > start else 2, e['id'], 0, e))
            if e['status'] == 'caught':
                if e.get('fainted_ms') is not None:
                    timeline.append((max(end, e['fainted_ms']), 3, e['id'], 0, e))
                for step in e.get('evolutions', []):
                    timeline.append((max(end, step['at_ms']), 4, e['id'], step['species_id'], e))

    for _, phase, _, evolution, e in sorted(timeline, key=lambda row: row[:4]):
        key, pid = _key(e), e['player_id']
        if key not in links:
            links[key] = _new_link(*key, players)
        link = links[key]
        member = next(m for m in link['members'] if m['player_id'] == pid)
        if phase == 1:
            _begin(e, link, member, players, locks, starters, rules.get('legendary', True))
        elif e['decision'] != 'valid':
            # Fleeing from a duplicate or losing an illegal capture cannot kill a link.
            continue
        elif phase == 3:
            _close(link, 'dead', f"{players[pid]} · 0 KP. Der gesamte Link ist tot.")
        elif phase == 4:
            _evolve(e, evolution, players, locks)
        else:
            _finish(e, link, member, players[pid], run['slots'])

    # A conflict prevents use, but leaves pending attempts and permanent deaths intact.
    for e in encounters:
        if e['evolution_conflict']:
            _close(links[_key(e)], 'blocked', e['evolution_reason'])
    for link in links.values():
        if link['state'] in ('lost', 'dead'):
            for member in link['members']:
                member.update(state=link['state'], remaining=0)
    for e in encounters:
        if e['decision'] != 'void' and _key(e) in links:
            e['link_state'] = links[_key(e)]['state']
    run['links'] = sorted(links.values(), key=lambda link: link['method'] != 'starter')
    run['locks'] = list(locks.values())
    return run

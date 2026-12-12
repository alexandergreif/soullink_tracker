"""Opt-in online check. Run from the repository root with python -m app.tests.verify_families."""
import csv
import hashlib
import io
import json
import re
from collections import defaultdict
from urllib.request import urlopen

from app.src.models.families import family_id
from app.src.models.species_reference import SPECIES_NAMES


POKE_API = 'https://raw.githubusercontent.com/PokeAPI/pokeapi/master/data/v2/csv/pokemon_species.csv'
HGSS = 'https://raw.githubusercontent.com/pret/pokeheartgold/master/files/poketool/personal/evo.json'


def _normalize(name):
    name = name.removeprefix('SPECIES_').replace('♀', 'f').replace('♂', 'm')
    return re.sub('[^a-z0-9]', '', name.lower())


def verify(species_csv, evo_json):
    """Match the two direct evolution graphs, then check every runtime family ID."""
    names = {_normalize(name): number for number, name in SPECIES_NAMES.items()}
    direct = {}
    seen = set()
    for row in csv.DictReader(io.StringIO(species_csv)):
        i = int(row['id'])
        if i > 493:
            continue
        if names[_normalize(row['identifier'])] != i or i in seen:
            raise ValueError(f'Abweichende Art bei Nr. {i}')
        seen.add(i)
        if row['evolves_from_species_id']:
            direct[i] = int(row['evolves_from_species_id'])
    if seen != set(range(1, 494)):
        raise ValueError('Unvollständiger Nationaldex')

    hgss = {}
    for entry in json.loads(evo_json)['evoTable']:
        origin = names[_normalize(entry['baseSpecies'])]
        for evolution in entry['evos']:
            target = names[_normalize(evolution['target'])]
            if hgss.setdefault(target, origin) != origin:
                raise ValueError(f'Widersprüchliche Vorentwicklung bei Nr. {target}')
    if direct != hgss or len(direct) != 246:
        raise ValueError(f'Entwicklungen prüfen: {direct.items() ^ hgss.items()}')

    groups = defaultdict(list)
    for i in sorted(seen):
        root, path = i, set()
        while root in direct:
            if root in path:
                raise ValueError(f'Zyklus bei Nr. {root}')
            path.add(root)
            root = direct[root]
        groups[root].append(i)
    keys = {i: min(group) for group in groups.values() for i in group}
    errors = [i for i in sorted(keys) if family_id(i) != keys[i]]
    if errors:
        raise ValueError(f'Falsche Familien für die IDs {errors}')
    digest = hashlib.sha256(','.join(str(keys[i]) for i in sorted(keys)).encode()).hexdigest()
    print(f'{len(keys)} Arten, {len(direct)} Entwicklungen, {len(groups)} Familien, keine Abweichung')
    print(f'SHA-256 der Familien-IDs: {digest}')


if __name__ == '__main__':
    with urlopen(POKE_API, timeout=30) as data:
        species = data.read().decode('utf-8-sig')
    with urlopen(HGSS, timeout=30) as data:
        verify(species, data.read().decode('utf-8-sig'))

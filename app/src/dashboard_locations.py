"""Classic Johto overview; IDs are UI locations, not emulator memory/map IDs.

Landmarks adapted from https://github.com/pret/pokecrystal/blob/master/data/maps/landmarks.asm
Other regular HG/SS locations are selectable without invented map coordinates.
"""
import json
from pathlib import Path

CITIES = [
    ('newbark', 'Neuborkia', 140, 100), ('cherry', 'Rosalia City', 100, 100),
    ('violet', 'Viola City', 84, 60), ('azalea', 'Azalea City', 68, 124),
    ('goldenrod', 'Dukatia City', 52, 92), ('ecruteak', 'Teak City', 68, 44),
    ('olivine', 'Oliviana City', 36, 60), ('cianwood', 'Anemonia City', 20, 100),
    ('mahogany', 'Mahagonia City', 108, 44), ('blackthorn', 'Ebenholz City', 132, 44),
]
ROUTES = [
    (29, 128, 100, [[100, 100], [140, 100]]), (30, 100, 80, [[100, 100], [100, 60]]),
    (31, 96, 60, [[100, 60], [84, 60]]), (32, 84, 92, [[84, 60], [84, 124]]),
    (33, 78, 124, [[84, 124], [68, 124]]), (34, 52, 112, [[68, 124], [52, 124], [52, 92]]),
    (35, 52, 76, [[52, 92], [52, 60]]), (36, 64, 60, [[52, 60], [84, 60]]),
    (37, 68, 52, [[68, 60], [68, 44]]), (38, 52, 44, [[68, 44], [36, 44]]),
    (39, 36, 50, [[36, 44], [36, 60]]), (40, 28, 72, [[36, 60], [28, 60], [28, 84]]),
    (41, 28, 100, [[28, 84], [28, 100], [20, 100]]), (42, 92, 44, [[68, 44], [108, 44]]),
    (43, 108, 34, [[108, 44], [108, 28]]), (44, 120, 44, [[108, 44], [132, 44]]),
    (45, 132, 64, [[132, 44], [132, 84], [124, 84]]), (46, 124, 90, [[124, 84], [124, 100]]),
]
PLACES = [dict(id=i, name=n, x=x, y=y, kind='Stadt') for i, n, x, y in CITIES]
PLACES += [dict(id=f'r{n}', name=f'Route {n}', x=x, y=y, kind='Route', path=p) for n, x, y, p in ROUTES]
PLACES += [dict(id='lake', name='See des Zorns', x=108, y=28, kind='Gebiet')]
PLACE_BY_ID = {place['id']: place for place in PLACES}

AREAS = json.loads(Path(__file__).with_name('hgss_places.json').read_text(encoding='utf-8'))
MAP_IDS = {}
for key, area in AREAS.items():
    if key not in PLACE_BY_ID:
        place = dict(id=key, name=area['name'], kind='Route' if key.startswith('r') else 'Gebiet')
        PLACE_BY_ID[key] = place
        PLACES.append(place)
    PLACE_BY_ID[key]['methods'] = area['methods']
    for number in area['maps']:
        if number in MAP_IDS:
            raise ValueError(f'Doppelte Karte {number}')
        MAP_IDS[number] = key
MAP_IDS.update({61: 'newbark', 74: 'azalea', 76: 'goldenrod', 87: 'mahogany'})

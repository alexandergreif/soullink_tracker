# Entwicklungsfamilien in HeartGold und SoulSilver

Für die Nationaldex-Nummern 1–493 gelten die regulären Entwicklungsbeziehungen der vierten Generation. Die Zufallsauswahl von Startern und Wildbegegnungen verändert diese Tabelle nicht. Ein Randomizer, der auch die Entwicklungswege verändert, bräuchte eine eigene Zuordnung.

## Nachweis vom 12. Dezember 2026

Der Abgleich von [HG/SS-Entwicklungsdaten aus pret/pokeheartgold](https://raw.githubusercontent.com/pret/pokeheartgold/master/files/poketool/personal/evo.json) mit [PokéAPI, Feld `evolves_from_species_id`](https://raw.githubusercontent.com/PokeAPI/pokeapi/master/data/v2/csv/pokemon_species.csv) bestätigte alle 246 direkten Entwicklungen. Jede Art gehört zu genau einer der 247 Familien. Auch Einzelarten zählen als eigene Familie.

Die kleinste Nationaldex-Nummer einer Gruppe ist ihr Schlüssel. Das schließt Verzweigungen und später hinzugekommene Baby-Pokémon ein. Rabauz, Kicklee, Nockchan und Kapoera haben gemeinsam den Schlüssel 106. Diese Zusammengehörigkeit war in der alten `source/data/species.csv` unvollständig. Eine reine Zuchtbeziehung begründet keine Entwicklung. So bleiben etwa [Phione und Manaphy](https://bulbapedia.bulbagarden.net/wiki/Phione_(Pok%C3%A9mon)#Evolution_data) getrennt.

## Sperren im Spiel

Bei Evoli trennt der Tracker die biologische Familie (`family_id`) vom Sperrschlüssel (`lock_id`). Evoli, Aquana, Blitza, Flamara, Psiana, Nachtara, Folipurba und Glaziola gehören alle zur Familie 133. **Die Basisform Evoli darf wiederholt vorkommen. Jede Entwicklung ist im gesamten Run nur einmal erlaubt.** Für andere verzweigte Linien bleibt die gemeinsame Familiensperre bestehen.

Ein wildes Evoli blockiert also kein Aquana, ein Aquana kein Blitza. Bei einem zulässigen wilden Aquana gilt die Sperre schon mit Kampfbeginn. Auch ein Team-Evoli, das sich zuerst zu Aquana entwickelt, sperrt Aquana für alle. Treffen zwei Ansprüche zusammen, entscheidet der frühere Zeitpunkt. In derselben Millisekunde zählt ein Kampfbeginn vor der beobachteten Entwicklung. Führt eine spätere Entwicklung zu einem Konflikt, bleibt der betroffene Link bis zur Prüfung durch den Host gesperrt. Er gilt dadurch weder als tot noch als verloren. Eine Korrektur berechnet alle Sperren aus dem Verlauf neu.

Die bisherige Ausnahme für legendäre Pokémon verwendet weiterhin die 18 Nummern aus `LEGENDARY_SPECIES` in `app/src/models/species_reference.py`. Sie ist standardmäßig aktiv. Auch dann müssen alle Starter verschiedenen Familien angehören.

## Prüfung wiederholen

Der Tracker nutzt die mitgelieferte Tabelle in `app/src/models/families.py` offline. Im Ordner `lua-restart` prüft `python -m pytest -q app/tests/unit/test_rules_engine.py` alle 493 Schlüssel anhand der gespeicherten Prüfsumme und testet die Spielregeln.

Optional lädt `python -m app.tests.verify_families` die beiden oben genannten Tabellen zum Vergleich in den Arbeitsspeicher. Es gleicht Namen, Nummern und direkte Entwicklungsschritte ab, verfolgt jede Kette bis zum Ursprung und vergleicht alle errechneten Familien mit der Anwendung. Die Quellen können sich ändern. Der Test meldet Abweichungen und ändert die lokale Tabelle nicht.

Prüfsumme der 493 Familien-IDs in Nationaldex-Reihenfolge, dezimal durch Kommas getrennt, ohne Zeilenumbruch, SHA-256

```text
61cbca7f79aca92abebe7836620c5d74fb1de82817cb2ea92d5881f7d9d91091
```

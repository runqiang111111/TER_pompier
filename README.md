# Robots pompiers — simulateur (TER mini-projet)

Prototype Python d'un simulateur d'équipe de robots pompiers, accompagné de son modèle UML.

* Un **manager** centralise l'attribution des feux selon le protocole *proposition → offres (plus court chemin) → stratégie de répartition*, rejoué à chaque tick.
* Les **robots** (chenilles, pattes, roues) ont une **machine à états** (`IDLE`, `EN_ROUTE`, `EXTINGUISHING`, `RETURNING`), calculent leur chemin avec **A\*** ou **Dijkstra**, et remplissent leur réservoir à la base.
* La carte est lue depuis une **image en niveaux de gris** (blanc = facile, gris = difficile, noir = obstacle).

## Installation et lancement

Prérequis : Python ≥ 3.10 et Pillow (`pip install -r requirements.txt`). L'interface graphique utilise Tkinter (fourni avec Python sous Windows/macOS ; sous Debian/Ubuntu : `sudo apt install python3-tk`).

```bash
python -m firesim                          # scénario de démonstration, interface graphique
python -m firesim scenarios/demo.json      # un scénario donné
python -m firesim scenarios/ville.json --nogui            # console, sans fenêtre
python -m firesim scenarios/demo.json --gif sortie.gif    # enregistre la simulation en GIF animé
python -m firesim scenarios/demo.json --snapshot fin.png  # image finale
python -m firesim --help
```

Tests : `python -m pytest -q tests` (39 tests).

### Utiliser l'interface graphique

1. **Charger une carte…** (image) ou **Carte aléatoire**, ou **Ouvrir un scénario…** (JSON).
2. **Ajouter un robot…** (nom, type, vitesse, capacité, débit, icône) ; clic gauche sur la carte pour **placer un feu** (intensité réglable), ou choisir le mode « déplacer la base » / « retirer un feu » ; clic droit = informations sur la case.
3. **Lancer**, puis **Pause**, **Pas** (un tick), **Arrêter**, **Réinitialiser** ; le curseur *Vitesse* accélère l'horloge ; la liste déroulante choisit la **stratégie** du manager.
4. La simulation s'arrête quand tous les feux sont éteints. Les robots peuvent être ajoutés en cours de simulation.

Légende : anneau du robot = état (vert prêt, jaune en route, cyan extinction, gris retour), jauge bleue = réservoir, trait en pointillé = trajet restant.

### Format de scénario (`scenarios/*.json`)

```json
{
  "map": {"image": "../maps/demo.png"},
  "base": [2, 2], "strategy": "coverage", "pathfinder": "astar", "frequency": 8,
  "robots": [{"name": "R1", "robot_type": "wheeled"},
             {"name": "R2", "robot_type": "tracked", "speed": 1.2, "tank_capacity": 150}],
  "fires": [{"x": 55, "y": 12, "intensity": 160}]
}
```
`map` accepte aussi `{"generate": {"width":60,"height":40,"seed":7}}` ou `{"ascii": [...]}`. Types : `tracked|legged|wheeled` (alias français `chenilles|pattes|roues`). Stratégies : `nearest`, `coverage`.

## Modèle de simulation

| Élément | Règle |
|---|---|
| Carte | 1 pixel = 1 case ; difficulté `d = 1 − gris/255` ; `d ≥ 0,95` = obstacle ; images > 100 px réduites |
| Déplacement | 8 voisins ; coût d'un pas `1 + facteur·d` (×√2 en diagonale, pas de coupe de coin) |
| Vitesse | un robot dépense `vitesse` de « budget » par tick ; une case coûte son coût de pas |
| Robot à chenilles | vitesse 1, réservoir 120 L, peu gêné par le relief |
| Robot à pattes | vitesse 1,3, réservoir 70 L, très peu gêné par le relief |
| Robot à roues | vitesse 2,2, réservoir 40 L, mal à l'aise sur terrain difficile (infranchissable au-delà de 0,6) |
| Feu | intensité = litres à projeter ; un robot adjacent projette `débit` L/tick |
| Réservoir vide | le robot rentre, se remplit, et peut être réaffecté (le feu reste actif) |
| Retour à la base | le robot reste disponible : une nouvelle offre peut le dérouter (`RETURNING → EN_ROUTE`) |
| Égalités | départagées au hasard, de façon reproductible (graine) |

Stratégies : **`nearest`** (un robot par feu, le plus rapide à arriver) ; **`coverage`** (plusieurs robots par feu tant que l'eau transportée ne couvre pas ce qui reste).

## Architecture du code

```
firesim/
  geometry.py     Cell, distance octile
  terrain.py      carte (image / ascii / génération)
  pathfinding.py  PathFinder -> AStar, Dijkstra
  fire.py         Fire
  robot.py        Robot (abstrait) -> Tracked/Legged/Wheeled, RobotFactory, machine à états, Bid/Refusal
  manager.py      Manager + AssignmentStrategy (Nearest, Coverage)
  clock.py        Clock (ticks, fréquence)
  simulation.py   Simulation : assemble le tout, abonnée à l'horloge
  scenario.py     lecture/écriture JSON
  events.py       journal d'évènements
  render.py       rendu Pillow (carte, feux, robots) + export GIF
  gui.py / cli.py / __main__.py
maps/ scenarios/ tests/ uml/ docs/
```
Patrons : *Strategy* (répartition, pathfinding), *Factory* (robots), *Observer* (horloge, journal, vue), machine à états explicite avec table de transitions autorisées.

## Ce qui est couvert / non couvert

Couvert : toute la spécification fonctionnelle (carte image, robots de 3 types avec profils, feux, protocole complet, réaffectation pendant le retour, remplissage à la base, lancement / pause / pas à pas / arrêt / réinitialisation / accélération, ajout de robots, visualisation, fin automatique, scénarios JSON, mode console, export GIF).

Limites et choix de simplification :
* **Interface Tkinter non testée automatiquement** : l'environnement de développement n'avait pas Tkinter. Le moteur et le rendu sont testés (39 tests) ; la fenêtre elle-même n'a pas été exécutée et peut demander de petits ajustements. Le mode `--nogui` est entièrement vérifié.
* Terrain statique : les feux ne se propagent pas, les robots ne se gênent pas (pas de collision), aucun obstacle mobile.
* Le **drone** n'est pas simulé : la carte vient d'un fichier image.
* Pas de modèle de consommation d'énergie, pas d'eau à recharger ailleurs qu'à la base unique.
* Le manager n'optimise pas globalement : stratégies gloutonnes.


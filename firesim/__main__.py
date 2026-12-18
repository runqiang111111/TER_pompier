"""Point d'entrée : ``python -m firesim``."""

from __future__ import annotations

import argparse
import sys

from .cli import run_console
from .scenario import ScenarioError, load_scenario, scenario_from_dict
from .simulation import SimulationError
from .terrain import TerrainError

DEFAULT_SCENARIO = {
    "map": {"generate": {"width": 60, "height": 40, "seed": 7}},
    "base": [2, 2],
    "strategy": "coverage",
    "robots": [
        {"name": "Chenille", "robot_type": "tracked"},
        {"name": "Pattes", "robot_type": "legged"},
        {"name": "Roues", "robot_type": "wheeled"},
    ],
    "fires": [
        {"x": 40, "y": 15, "intensity": 150},
        {"x": 20, "y": 30, "intensity": 90},
        {"x": 52, "y": 34, "intensity": 60},
    ],
}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="firesim", description="Simulateur de robots pompiers")
    p.add_argument("scenario", nargs="?", help="fichier de scénario JSON (sinon : scénario de démonstration)")
    p.add_argument("--nogui", action="store_true", help="exécute en console, sans fenêtre")
    p.add_argument("--max-ticks", type=int, default=5000)
    p.add_argument("--verbose", action="store_true", help="affiche aussi le détail du protocole")
    p.add_argument("--realtime", action="store_true", help="(console) respecte la fréquence de l'horloge")
    p.add_argument("--gif", metavar="FICHIER", help="(console) enregistre la simulation en GIF animé")
    p.add_argument("--snapshot", metavar="FICHIER", help="(console) enregistre l'image finale en PNG")
    args = p.parse_args(argv)

    try:
        sim = load_scenario(args.scenario) if args.scenario else scenario_from_dict(DEFAULT_SCENARIO)
    except (ScenarioError, TerrainError, SimulationError) as exc:
        print(f"Erreur : {exc}", file=sys.stderr)
        return 2

    if args.nogui or args.gif or args.snapshot:
        return run_console(sim, args.max_ticks, args.verbose, args.realtime, args.gif, args.snapshot)

    try:
        from .gui import run_gui
    except ImportError:
        print("Tkinter n'est pas disponible : utilisez --nogui (ou installez python3-tk).", file=sys.stderr)
        return 3
    run_gui(sim)
    return 0


if __name__ == "__main__":
    sys.exit(main())

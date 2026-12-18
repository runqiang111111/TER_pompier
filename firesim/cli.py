"""Mode console / sans fenêtre du simulateur."""

from __future__ import annotations

import sys

from .events import PROTOCOL, Event
from .simulation import Simulation


def run_console(
    sim: Simulation,
    max_ticks: int = 5000,
    verbose: bool = False,
    realtime: bool = False,
    gif: str | None = None,
    snapshot: str | None = None,
    out=sys.stdout,
) -> int:
    """Lance la simulation et affiche le journal. Retourne 0 si tous les feux
    sont éteints, 1 sinon (limite de ticks atteinte)."""

    def show(event: Event) -> None:
        if verbose or event.category != PROTOCOL or "affecte" in event.message:
            print(event, file=out)

    sim.log.subscribe(show)

    if gif:
        from .render import record_gif
        record_gif(sim, gif, max_ticks=max_ticks)
        print(f"GIF enregistré : {gif}", file=out)
    else:
        sim.start()
        sim.clock.run(max_ticks, realtime=realtime)

    if snapshot:
        from .render import save_snapshot
        save_snapshot(sim, snapshot)
        print(f"Image finale enregistrée : {snapshot}", file=out)

    s = sim.statistics()
    print("-" * 60, file=out)
    print(f"Ticks simulés        : {s.ticks}", file=out)
    print(f"Feux éteints         : {s.fires_out}/{s.fires_total}", file=out)
    print(f"Eau projetée         : {s.water_delivered:.0f} L", file=out)
    print(f"Distance parcourue   : {s.distance_travelled:.0f} (coût cumulé)", file=out)
    print(f"Affectations         : {s.assignments}", file=out)
    for r in sim.robots:
        print(f"  {r.name:<8} {r.TYPE_LABEL:<18} missions={r.missions_done} "
              f"eau={r.water_delivered:.0f} L  dist={r.distance_travelled:.0f}", file=out)
    return 0 if sim.is_finished and s.fires_out == s.fires_total else 1

"""Manager : centralise la décision d'affectation des feux aux robots.

Protocole (exécuté en boucle, à chaque tick ou toutes les ``period`` ticks) :

1. le manager *propose* chaque feu à traiter à tous les robots ;
2. les robots occupés refusent, les autres renvoient leur plus court chemin
   (une ``Bid`` portant le coût et la durée estimée) ;
3. le manager applique une *stratégie de répartition* aux offres reçues et
   *accepte* les offres retenues.
"""

from __future__ import annotations

import random
from abc import ABC, abstractmethod
from typing import Optional

from .events import PROTOCOL, EventLog
from .fire import Fire
from .robot import Bid, Proposal, Refusal, Robot


class AssignmentStrategy(ABC):
    """Stratégie de répartition des robots libres aux incendies (patron Strategy)."""

    key = "abstract"
    label = "Stratégie"

    def __init__(self, seed: int = 0):
        self.rng = random.Random(seed)

    @abstractmethod
    def needs_robots(self, fire: Fire) -> bool:
        """Faut-il (encore) chercher des robots pour ce feu ?"""

    @abstractmethod
    def assign(self, bids: list[Bid]) -> list[Bid]:
        """Choisit, parmi toutes les offres, celles à accepter.
        Un robot ne peut être retenu qu'une seule fois."""

    def _sorted_bids(self, bids: list[Bid]) -> list[Bid]:
        """Tri par durée estimée croissante ; les égalités sont départagées
        arbitrairement (mais de façon reproductible grâce à la graine)."""
        shuffled = list(bids)
        self.rng.shuffle(shuffled)
        return sorted(shuffled, key=lambda b: b.eta)  # tri stable : ordre aléatoire conservé


class NearestRobotStrategy(AssignmentStrategy):
    """Stratégie simple : un seul robot par feu, le plus proche.

    On retient les couples (robot, feu) par durée de trajet croissante, ce qui
    revient à « pour chaque feu, le robot libre le plus proche » sans qu'un
    robot soit réclamé par deux feux."""

    key = "nearest"
    label = "Robot le plus proche (1 robot par feu)"

    def needs_robots(self, fire: Fire) -> bool:
        return not fire.is_out and not fire.assigned_robots

    def assign(self, bids: list[Bid]) -> list[Bid]:
        used_robots: set[str] = set()
        served_fires: set[int] = set()
        chosen: list[Bid] = []
        for bid in self._sorted_bids(bids):
            if bid.robot.name in used_robots or bid.fire.id in served_fires:
                continue
            used_robots.add(bid.robot.name)
            served_fires.add(bid.fire.id)
            chosen.append(bid)
        return chosen


class CoverageStrategy(AssignmentStrategy):
    """Plusieurs robots par feu tant que l'eau transportée ne couvre pas le feu."""

    key = "coverage"
    label = "Couverture en eau (plusieurs robots par feu)"

    def needs_robots(self, fire: Fire) -> bool:
        return not fire.is_out and fire.committed_water + Fire.EPSILON < fire.remaining

    def assign(self, bids: list[Bid]) -> list[Bid]:
        demand: dict[int, float] = {}
        used_robots: set[str] = set()
        chosen: list[Bid] = []
        for bid in self._sorted_bids(bids):
            fire = bid.fire
            left = demand.setdefault(fire.id, fire.remaining - fire.committed_water)
            if bid.robot.name in used_robots or left <= Fire.EPSILON:
                continue
            used_robots.add(bid.robot.name)
            demand[fire.id] = left - bid.robot.tank_level
            chosen.append(bid)
        return chosen


STRATEGIES: dict[str, type[AssignmentStrategy]] = {
    NearestRobotStrategy.key: NearestRobotStrategy,
    CoverageStrategy.key: CoverageStrategy,
}


class Manager:
    """Objet décisionnel unique de la simulation."""

    def __init__(
        self,
        strategy: Optional[AssignmentStrategy] = None,
        log: Optional[EventLog] = None,
        period: int = 1,
    ):
        self.strategy = strategy or NearestRobotStrategy()
        self.log = log or EventLog()
        self.period = max(1, int(period))
        self.robots: list[Robot] = []
        self.rounds = 0        # nombre de tours de protocole effectués
        self.assignments = 0   # nombre d'affectations décidées

    # ---------------------------------------------------------------- #
    def register_robot(self, robot: Robot) -> None:
        self.robots.append(robot)

    def set_strategy(self, strategy: AssignmentStrategy) -> None:
        self.strategy = strategy

    # ---------------------------------------------------------------- #
    def step(self, now: int, fires: list[Fire]) -> list[Bid]:
        """Un tour de protocole. Retourne les offres acceptées."""
        if now % self.period != 0:
            return []
        pending = [f for f in fires if self.strategy.needs_robots(f)]
        if not pending or not self.robots:
            return []

        self.rounds += 1
        bids: list[Bid] = []
        for fire in pending:
            proposal = Proposal(fire, now)
            for robot in self.robots:
                self.log.log(now, "Manager", f"propose {fire.name} à {robot.name}", PROTOCOL)
                response = robot.propose(proposal)
                if isinstance(response, Refusal):
                    self.log.log(now, robot.name, f"refuse {fire.name} : {response.reason}", PROTOCOL)
                else:
                    bids.append(response)
                    self.log.log(
                        now, robot.name,
                        f"offre pour {fire.name} : coût {response.cost:.1f}, durée {response.eta:.1f} ticks",
                        PROTOCOL,
                    )

        chosen = self.strategy.assign(bids)
        for bid in chosen:
            self.log.log(now, "Manager", f"affecte {bid.fire.name} à {bid.robot.name}", PROTOCOL)
            bid.robot.accept(bid, now)
            self.assignments += 1
        return chosen

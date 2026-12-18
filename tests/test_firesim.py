import json
import math
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from firesim.clock import Clock
from firesim.fire import Fire
from firesim.geometry import Cell
from firesim.manager import CoverageStrategy, Manager, NearestRobotStrategy
from firesim.pathfinding import AStarPathFinder, DijkstraPathFinder
from firesim.robot import (Bid, LeggedRobot, Proposal, Refusal, Robot, RobotError, RobotFactory,
                           RobotProfile, RobotState, TrackedRobot, WheeledRobot)
from firesim.scenario import ScenarioError, scenario_from_dict, scenario_to_dict
from firesim.simulation import Simulation, SimulationError, SimulationStatus
from firesim.terrain import Terrain


def flat(w=12, h=8):
    return Terrain.from_ascii(["." * w] * h)


def make_sim(terrain=None, strategy=None, base=(0, 0)):
    return Simulation(terrain or flat(), Cell(*base), strategy=strategy)


# ---------------------------------------------------------------- terrain
def test_ascii_and_obstacles():
    t = Terrain.from_ascii(["..#", "5.."])
    assert t.width == 3 and t.height == 2
    assert t.is_obstacle(Cell(2, 0)) and not t.is_obstacle(Cell(0, 1))
    assert t.difficulty_at(Cell(0, 1)) == pytest.approx(0.5)


def test_ragged_map_rejected():
    with pytest.raises(ValueError):
        Terrain([[0, 0], [0]])


def test_image_roundtrip(tmp_path):
    t = Terrain.from_ascii(["..#", "5.."])
    p = tmp_path / "m.png"
    t.save_image(str(p))
    t2 = Terrain.from_image(str(p))
    assert (t2.width, t2.height) == (3, 2)
    assert t2.is_obstacle(Cell(2, 0))
    assert t2.difficulty_at(Cell(0, 1)) == pytest.approx(0.5, abs=0.01)


def test_image_downscaled(tmp_path):
    Terrain.generate(300, 50, 1).save_image(str(tmp_path / "big.png"))
    t = Terrain.from_image(str(tmp_path / "big.png"), max_size=100)
    assert max(t.width, t.height) == 100


# ------------------------------------------------------------- pathfinding
@pytest.mark.parametrize("finder", [AStarPathFinder, DijkstraPathFinder])
def test_path_on_flat_map_uses_diagonals(finder):
    t = flat()
    r = TrackedRobot(RobotProfile("r"), t, Cell(0, 0), finder())
    p = r.shortest_path(Cell(0, 0), [Cell(5, 5)])
    assert len(p) == 5 and p.cost == pytest.approx(5 * math.sqrt(2))


def test_path_goes_around_wall_and_no_corner_cutting():
    t = Terrain.from_ascii(["..#..", "..#..", "..#..", ".....", "....."])
    r = TrackedRobot(RobotProfile("r"), t, Cell(0, 0), AStarPathFinder())
    p = r.shortest_path(Cell(0, 0), [Cell(4, 0)])
    assert p is not None and all(not t.is_obstacle(c) for c in p.cells)
    # un mur diagonal ne peut pas être traversé
    t2 = Terrain.from_ascii([".#", "#."])
    r2 = TrackedRobot(RobotProfile("r"), t2, Cell(0, 0), AStarPathFinder())
    assert r2.shortest_path(Cell(0, 0), [Cell(1, 1)]) is None


def test_astar_and_dijkstra_agree():
    t = Terrain.generate(40, 30, seed=5)
    for ctor in (TrackedRobot, WheeledRobot, LeggedRobot):
        a = ctor(RobotProfile("a"), t, Cell(0, 0), AStarPathFinder())
        d = ctor(RobotProfile("d"), t, Cell(0, 0), DijkstraPathFinder())
        for goal in (Cell(39, 29), Cell(20, 10), Cell(5, 25)):
            pa, pd = a.shortest_path(Cell(0, 0), [goal]), d.shortest_path(Cell(0, 0), [goal])
            assert (pa is None) == (pd is None)
            if pa:
                assert pa.cost == pytest.approx(pd.cost)


def test_multi_goal_and_start_is_goal():
    t = flat()
    r = TrackedRobot(RobotProfile("r"), t, Cell(0, 0), AStarPathFinder())
    p = r.shortest_path(Cell(0, 0), [Cell(9, 0), Cell(2, 0)])
    assert p.goal == Cell(2, 0)
    assert r.shortest_path(Cell(3, 3), [Cell(3, 3)]).cost == 0


def test_wheeled_cannot_cross_rough_terrain():
    t = Terrain.from_ascii(["..8..", "..8..", "..8.."])
    w = WheeledRobot(RobotProfile("w"), t, Cell(0, 0), AStarPathFinder())
    c = TrackedRobot(RobotProfile("c"), t, Cell(0, 0), AStarPathFinder())
    assert w.shortest_path(Cell(0, 0), [Cell(4, 0)]) is None
    assert c.shortest_path(Cell(0, 0), [Cell(4, 0)]) is not None


# ------------------------------------------------------------------- robots
def test_factory_types_and_aliases():
    assert RobotFactory.normalize("Roues") == "wheeled"
    with pytest.raises(ValueError):
        RobotFactory.normalize("hélicoptère")
    r = RobotFactory.create(RobotProfile("x", "legged", speed=9), flat(), Cell(0, 0), AStarPathFinder())
    assert isinstance(r, LeggedRobot) and r.speed == 9 and r.tank_capacity == LeggedRobot.DEFAULT_CAPACITY


def test_invalid_profile_rejected():
    with pytest.raises(ValueError):
        TrackedRobot(RobotProfile("x", speed=0), flat(), Cell(0, 0), AStarPathFinder())


def test_illegal_transition_raises():
    r = TrackedRobot(RobotProfile("r"), flat(), Cell(0, 0), AStarPathFinder())
    with pytest.raises(RobotError):
        r._set_state(RobotState.EXTINGUISHING)  # IDLE -> EXTINGUISHING interdit


def test_busy_robot_refuses():
    sim = make_sim()
    r = sim.add_robot(RobotProfile("r"))
    f1, f2 = sim.add_fire(Cell(8, 5), 50), sim.add_fire(Cell(9, 1), 50)
    bid = r.propose(Proposal(f1, 1))
    assert isinstance(bid, Bid)
    r.accept(bid)
    assert isinstance(r.propose(Proposal(f2, 2)), Refusal)
    with pytest.raises(RobotError):
        r.accept(Bid(r, f2, bid.path))


def test_robot_mission_full_cycle():
    sim = make_sim()
    r = sim.add_robot(RobotProfile("r", "tracked", tank_capacity=100, flow_rate=10))
    sim.add_fire(Cell(6, 0), 30)
    seen = set()
    sim.start()
    for _ in range(200):
        sim.clock.advance()
        seen.add(r.state)
        if sim.is_finished and r.state is RobotState.IDLE:
            break
    assert {RobotState.EN_ROUTE, RobotState.EXTINGUISHING, RobotState.RETURNING} <= seen
    assert sim.fires[0].is_out and r.water_delivered == pytest.approx(30)
    assert r.tank_level == pytest.approx(100 - 30) or r.at_base


def test_tank_refilled_at_base_and_second_trip():
    sim = make_sim()
    r = sim.add_robot(RobotProfile("r", "tracked", tank_capacity=20, flow_rate=10))
    sim.add_fire(Cell(5, 0), 50)
    sim.run_until_finished(1000)
    assert sim.fires[0].is_out and r.missions_done == 1
    assert sim.manager.assignments == 3  # 20 + 20 + 10 litres : trois voyages


def test_reassignment_while_returning():
    sim = make_sim(flat(30, 3))
    r = sim.add_robot(RobotProfile("r", "tracked", tank_capacity=100, flow_rate=50))
    f1 = sim.add_fire(Cell(10, 0), 50)
    sim.start()
    while f1.remaining > 0:
        sim.clock.advance()
    sim.clock.advance()
    assert r.state is RobotState.RETURNING
    f2 = sim.add_fire(Cell(20, 0), 50)
    sim.clock.advance()
    assert r.state is RobotState.EN_ROUTE and r.target is f2  # mission reçue pendant le retour


def test_cancel_when_fire_extinguished_by_other():
    sim = make_sim(strategy=CoverageStrategy())
    a = sim.add_robot(RobotProfile("a", "wheeled", tank_capacity=100, flow_rate=100))
    b = sim.add_robot(RobotProfile("b", "tracked", tank_capacity=100, flow_rate=100))
    f = sim.add_fire(Cell(3, 0), 10)
    sim.start()
    sim.run_until_finished(200)
    assert f.is_out and sim.is_finished


# ------------------------------------------------------------------ manager
def test_nearest_strategy_picks_closest_and_one_robot_per_fire():
    sim = make_sim(flat(40, 5), strategy=NearestRobotStrategy())
    sim.add_robot(RobotProfile("slow", "tracked"))
    sim.add_robot(RobotProfile("fast", "wheeled"))
    f = sim.add_fire(Cell(30, 2), 40)
    sim.start()
    sim.clock.advance()
    assert f.assigned_robots == [sim.robots[1]]  # le plus rapide arrive en premier


def test_each_robot_assigned_at_most_once():
    sim = make_sim()
    sim.add_robot(RobotProfile("r1"))
    sim.add_fire(Cell(8, 0), 40)
    sim.add_fire(Cell(8, 6), 40)
    sim.start()
    sim.clock.advance()
    assert sim.manager.assignments == 1


def test_coverage_sends_several_robots_to_big_fire():
    sim = make_sim(strategy=CoverageStrategy())
    for i in range(3):
        sim.add_robot(RobotProfile(f"r{i}", "wheeled", tank_capacity=40))
    f = sim.add_fire(Cell(8, 4), 90)
    sim.start()
    sim.clock.advance()
    assert len(f.assigned_robots) == 3
    sim.run_until_finished(500)
    assert f.is_out


def test_ties_broken_reproducibly():
    def winner(seed):
        sim = make_sim(strategy=NearestRobotStrategy(seed=seed))
        for n in "abcd":
            sim.add_robot(RobotProfile(n, "tracked"))
        f = sim.add_fire(Cell(6, 4), 10)
        sim.start()
        sim.clock.advance()
        return f.assigned_robots[0].name
    assert winner(3) == winner(3)


def test_unreachable_fire_is_refused_and_sim_does_not_crash():
    t = Terrain.from_ascii(["..#..", "..#..", "..#.."])
    sim = Simulation(t, Cell(0, 0))
    sim.add_robot(RobotProfile("r"))
    sim.add_fire(Cell(4, 1), 10)
    sim.start()
    sim.clock.run(20)
    assert sim.manager.assignments == 0 and not sim.is_finished
    refusals = [e for e in sim.log.events if "aucun chemin" in e.message]
    assert refusals


def test_manager_protocol_logged():
    sim = make_sim()
    sim.add_robot(RobotProfile("r1"))
    sim.add_fire(Cell(5, 5), 10)
    sim.run_until_finished(300)
    msgs = [e.message for e in sim.log.filter("protocole")]
    assert any("propose F1 à r1" in m for m in msgs)
    assert any("offre pour F1" in m for m in msgs)
    assert any("affecte F1 à r1" in m for m in msgs)


# -------------------------------------------------------------- simulation
def test_start_needs_robot_and_fire():
    sim = make_sim()
    with pytest.raises(SimulationError):
        sim.start()
    sim.add_robot(RobotProfile("r"))
    with pytest.raises(SimulationError):
        sim.start()


def test_two_robots_two_fires_scenario():
    sim = make_sim(flat(30, 20))
    sim.add_robot(RobotProfile("R1", "wheeled"))
    sim.add_robot(RobotProfile("R2", "tracked"))
    sim.add_fire(Cell(20, 3), 30)
    sim.add_fire(Cell(5, 15), 30)
    sim.run_until_finished(1000)
    assert sim.is_finished and sim.statistics().fires_out == 2


def test_pause_stop_reset():
    sim = make_sim()
    sim.add_robot(RobotProfile("r"))
    sim.add_fire(Cell(8, 5), 40)
    sim.start()
    sim.clock.advance()
    sim.pause()
    assert sim.status is SimulationStatus.PAUSED and not sim.clock.running
    sim.step()
    assert sim.clock.tick_count == 2
    sim.stop()
    assert sim.is_finished
    with pytest.raises(SimulationError):
        sim.start()
    sim.reset()
    assert sim.status is SimulationStatus.READY and sim.clock.tick_count == 0
    assert len(sim.robots) == 1 and sim.fires[0].remaining == 40
    assert sim.robots[0].position == sim.base
    sim.run_until_finished(500)
    assert sim.is_finished


def test_edit_forbidden_while_running_but_add_robot_ok():
    sim = make_sim()
    sim.add_robot(RobotProfile("r"))
    sim.add_fire(Cell(8, 5), 400)
    sim.start()
    with pytest.raises(SimulationError):
        sim.set_base(Cell(1, 1))
    sim.add_robot(RobotProfile("late", "legged"))  # ajout à chaud autorisé
    with pytest.raises(SimulationError):
        sim.add_robot(RobotProfile("late"))  # nom déjà pris


def test_fire_placement_rules():
    sim = make_sim()
    sim.add_fire(Cell(3, 3), 10)
    with pytest.raises(SimulationError):
        sim.add_fire(Cell(3, 3), 10)
    with pytest.raises(SimulationError):
        sim.add_fire(Cell(99, 99), 10)
    with pytest.raises(ValueError):
        Fire(1, Cell(0, 0), 0)


def test_base_on_obstacle_is_relocated():
    sim = Simulation(Terrain.from_ascii(["#..", "..."]), Cell(0, 0))
    assert not sim.terrain.is_obstacle(sim.base)


def test_speed_change_affects_frequency():
    sim = make_sim()
    base = sim.clock.frequency
    sim.set_speed(4)
    assert sim.clock.frequency == pytest.approx(4 * base)
    sim.set_speed(10_000)
    assert sim.clock.speed == Clock.MAX_SPEED


# -------------------------------------------------------------------- clock
def test_clock_notifies_listeners_in_order():
    class L:
        def __init__(self):
            self.ticks = []

        def on_tick(self, t):
            self.ticks.append(t)

    c, l = Clock(), L()
    c.subscribe(l)
    c.run(5)
    assert l.ticks == [1, 2, 3, 4, 5]
    c.reset()
    assert c.tick_count == 0


# ----------------------------------------------------------------- scenario
SCEN = {
    "map": {"ascii": ["." * 20] * 10}, "base": [0, 0], "strategy": "coverage", "pathfinder": "dijkstra",
    "robots": [{"name": "A", "robot_type": "roues"}, {"name": "B", "robot_type": "pattes", "speed": 2}],
    "fires": [{"x": 15, "y": 5, "intensity": 60}],
}


def test_scenario_load_and_roundtrip():
    sim = scenario_from_dict(SCEN)
    assert [r.TYPE_KEY for r in sim.robots] == ["wheeled", "legged"]
    assert sim.robots[1].speed == 2 and isinstance(sim.manager.strategy, CoverageStrategy)
    again = scenario_from_dict(json.loads(json.dumps(scenario_to_dict(sim))))
    assert len(again.robots) == 2 and again.fires[0].intensity == 60
    again.run_until_finished(1000)
    assert again.is_finished


@pytest.mark.parametrize("patch", [{"strategy": "zzz"}, {"pathfinder": "zzz"}, {"map": {}},
                                   {"robots": [{"name": "x", "robot_type": "ovni"}]}])
def test_scenario_errors(patch):
    with pytest.raises((ScenarioError, ValueError)):
        scenario_from_dict({**SCEN, **patch})


def test_sample_scenarios_run_to_completion():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    from firesim.scenario import load_scenario
    for name in ("demo", "ville"):
        sim = load_scenario(os.path.join(root, "scenarios", f"{name}.json"))
        sim.run_until_finished(3000)
        assert sim.is_finished, name


def test_render_headless(tmp_path):
    from firesim.render import Renderer, save_snapshot
    sim = scenario_from_dict(SCEN)
    img = Renderer(sim, 8).render()
    assert img.size == (160, 80)
    save_snapshot(sim, str(tmp_path / "s.png"))
    assert (tmp_path / "s.png").exists()

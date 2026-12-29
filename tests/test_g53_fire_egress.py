"""Independent path, clear opening, equipment and life safety controls."""

import csv
import io
import json
import math
import random
from copy import deepcopy
from xml.etree import ElementTree as ET

import pytest

from archlux import (
    audit_fire_egress, demo_fire_egress_spec, lint_fire_egress_ubbl_qa, render_fire_egress_csv, render_fire_egress_svg,
)
from archlux.lint_gate import ArchLuxGateError, G53_FIRE_EGRESS_UBBL_QA


def codes(s):
    r = audit_fire_egress(s)
    json.dumps(r, allow_nan=False)
    return {row["code"] for row in r["violations"]}


def straight(half=9000):
    s = demo_fire_egress_spec("office")
    s.update(nodes_mm=[[0, 0], [half, 0], [2*half, 0]], links=[[0, 1], [1, 2]],
             stairs=[0, 2], keluar_signs=[0, 2], emergency_lights=[0, 2])
    s["exits"][1]["node"] = 2
    s["extinguishers"][0]["node"] = 1
    for room in s["rooms"]:
        room["node"] = 1
    return s


@pytest.mark.parametrize("use,people,required,limit", [
    ("office", 20, 2, 45000), ("landed", 6, 1, 30000), ("homestay", 6, 2, 30000),
])
def test_waypoint_paths_and_area_loads_are_deterministic(use, people, required, limit):
    s = demo_fire_egress_spec(use)
    original = deepcopy(s)
    r = audit_fire_egress(s)
    assert r == audit_fire_egress(s) and original == s
    assert r["gate"] == "G53" and r["passed"] and r["status"] == "PASS"
    assert r["metrics"] == dict(occupants=people, required_exits=required, independent_exits=2, usable_exits=2,
                                travel_mm=20000, travel_limit_mm=limit, dead_end_mm=11000, dead_end_limit_mm=15000,
                                abc_reach_mm=11000, required_stations=6)
    assert r["rooms"][1]["travel_mm"] == 9000+4000+4000+3000
    assert r["rooms"][1]["travel_mm"] > math.dist(s["nodes_mm"][4], s["nodes_mm"][7])
    assert r["common_mm"][6] == 8000 and r["common_mm"][8] == 4500
    assert lint_fire_egress_ubbl_qa(s).checks_run == [G53_FIRE_EGRESS_UBBL_QA]
    s["links"] = [pair[::-1] for pair in reversed(s["links"])]
    assert audit_fire_egress(s) == r


def test_load_rounds_up_each_room_and_preserves_a_declared_higher_count():
    s = demo_fire_egress_spec("office")
    s["rooms"][1].update(people=0, area_m2=150.01)
    s["rooms"][2]["people"] = 11
    assert audit_fire_egress(s)["metrics"]["occupants"] == 27
    s = demo_fire_egress_spec()
    s["rooms"][1]["people"] = 0
    assert audit_fire_egress(s)["rooms"][1]["occupants"] == 2


def test_level_three_office_does_not_inherit_small_dwelling_single_exit_exception():
    s = straight(5000)
    s["exits"].pop()
    assert codes(s) == {"INDEPENDENT_EXITS"}
    s.update(use="landed", level=2)
    assert not codes(s)
    s["rooms"][1]["people"] = 25
    assert "INDEPENDENT_EXITS" in codes(s)
    s["rooms"][1]["people"] = 24
    s["level"] = 3
    assert "INDEPENDENT_EXITS" in codes(s)


@pytest.mark.parametrize("use,threshold", [("landed", 850), ("homestay", 900), ("office", 900)])
def test_door_width_is_checked_at_the_net_clear_dimension(use, threshold):
    s = demo_fire_egress_spec(use)
    s["exits"][1]["clear_mm"] = threshold
    assert not codes(s)
    s["exits"][1]["clear_mm"] -= .001
    assert "EXIT_WIDTH" in codes(s)
    assert audit_fire_egress(s)["metrics"]["usable_exits"] == 1


def test_outward_swing_at_fifty_and_aggregate_capacity_are_separate_checks():
    s = demo_fire_egress_spec("office")
    s["exits"][0]["swing"] = "in"
    s["rooms"][1]["people"] = 44
    assert not codes(s)
    s["rooms"][1]["people"] = 45
    assert {"EXIT_SWING", "INDEPENDENT_EXITS"} <= codes(s)
    s["exits"][0]["swing"] = "out"
    s["rooms"][1]["people"] = 296
    assert codes(s) == {"AGGREGATE_WIDTH"}


def test_only_accessible_protected_independent_and_separated_exits_count():
    s = straight(3000)
    assert not codes(s)
    s["nodes_mm"][2][0] -= .1
    assert codes(s) == {"INDEPENDENT_EXITS"}
    s["nodes_mm"][2][0] = 6000
    s["exits"][1]["route_group"] = 1
    assert codes(s) == {"INDEPENDENT_EXITS"}
    s["exits"][1].update(route_group=2, protected=False)
    assert {"INDEPENDENT_EXITS", "EXIT_AVAILABLE"} <= codes(s)
    s["exits"][0]["available"] = False
    r = audit_fire_egress(s)
    assert r["metrics"]["travel_mm"] is None and r["metrics"]["usable_exits"] == 0
    assert {"TRAVEL_DISTANCE", "DEAD_END", "AGGREGATE_WIDTH"} <= codes(s)
    assert "N/A" in render_fire_egress_csv(s)
    assert "HOLD" in render_fire_egress_svg(s)
    with pytest.raises(ArchLuxGateError):
        lint_fire_egress_ubbl_qa(s)


def test_third_separated_route_does_not_mask_two_adjacent_doors():
    s = straight()
    s["nodes_mm"].append([9000, 7500])
    s["links"].append([1, 3])
    s["exits"].append(dict(s["exits"][1], node=3, route_group=3))
    assert audit_fire_egress(s)["metrics"]["independent_exits"] == 3
    s["exits"][2]["route_group"] = 2
    assert audit_fire_egress(s)["metrics"]["independent_exits"] == 2


@pytest.mark.parametrize("use,sprinklered,limit", [
    ("office", False, 45000), ("office", True, 60000), ("homestay", False, 30000),
    ("homestay", True, 45000), ("landed", False, 30000), ("landed", True, 45000),
])
def test_exact_walk_limit_and_sprinkler_credit(use, sprinklered, limit):
    s = straight(limit)
    s.update(use=use, sprinklered=sprinklered)
    assert "TRAVEL_DISTANCE" not in codes(s)
    s["nodes_mm"][2][0] += .01
    assert "TRAVEL_DISTANCE" in codes(s)


@pytest.mark.parametrize("sprinklers", [True, False])
def test_adding_detour_without_moving_exit_catches_a_long_single_direction_path(sprinklers):
    s = demo_fire_egress_spec()
    s["sprinklered"] = sprinklers
    s["nodes_mm"][7][1] = 11000
    assert "DEAD_END" not in codes(s)
    s["nodes_mm"][7][1] += .1
    assert "DEAD_END" in codes(s)
    assert "TRAVEL_DISTANCE" not in codes(s)


def test_worst_equipment_reach_and_travel_can_be_between_vertices():
    s = straight(2000)
    s["nodes_mm"][2][0] = 31000
    s["extinguishers"] = [dict(node=n, kind="ABC", serviced=True) for n in (0, 2)]
    r = audit_fire_egress(s)
    assert r["metrics"]["travel_mm"] == r["metrics"]["abc_reach_mm"] == 15500
    assert r["travel_witness"] == r["abc_witness"] == [1, 2, 13500]
    assert codes(s) == {"ABC_REACH"}
    s["nodes_mm"][2][0] = 30000
    assert not codes(s)


def test_no_credit_for_reconverging_paths_or_a_loop_back_to_the_same_stair():
    s = straight()
    s["nodes_mm"].extend([[9000, 5000], [4000, 5000], [4000, 10000],
                          [14000, 5000], [14000, 10000], [9000, 10000]])
    s["links"].extend([[1, 3], [3, 4], [4, 5], [5, 8], [3, 6], [6, 7], [7, 8]])
    r = audit_fire_egress(s)
    assert r["common_mm"][8] == 20000
    assert "DEAD_END" in codes(s)
    assert r["metrics"]["travel_mm"] == 29000


def test_floyd_warshall_independent_seeded_witness_and_centerline_oracle():
    rng = random.Random(53)
    for _ in range(80):
        x = rng.randint(7600, 58000)
        y, z = rng.randint(750, 12000), rng.randint(500, 12000)
        s = demo_fire_egress_spec()
        s["nodes_mm"] = [[0, 0], [3000, 0], [x, 0], [2*x-3000, 0], [2*x, 0],
                         [x, y], [x+4000, y], [x+4000, y+z], [3000, 4500]]
        sources = rng.sample(range(9), 2)
        s["extinguishers"] = [dict(node=j, kind="ABC", serviced=True) for j in sources]
        r = audit_fire_egress(s)
        n = len(s["nodes_mm"])
        dist = [[math.inf if a != b else 0 for a in range(n)] for b in range(n)]
        for i, j in s["links"]:
            dist[i][j] = dist[j][i] = math.dist(s["nodes_mm"][i], s["nodes_mm"][j])
        for k in range(n):
            for i in range(n):
                for j in range(n):
                    dist[i][j] = min(dist[i][j], dist[i][k]+dist[k][j])
        for room in r["rooms"]:
            row = dist[room["node"]]
            assert room["travel_mm"] == min(row[0], row[4])
            assert room["abc_mm"] == min(row[j] for j in sources)
        for key, witness, targets in (("travel_mm", "travel_witness", [0, 4]), ("abc_reach_mm", "abc_witness", sources)):
            a, b, u = r[witness]
            assert 0 <= u <= dist[a][b]
            assert r["metrics"][key] == min(min(dist[a][j]+u, dist[b][j]+dist[a][b]-u) for j in targets)
        assert r["metrics"]["dead_end_mm"] == max(y+z+4000, 4500)


@pytest.mark.parametrize("patch,expected", [
    (dict(clear_width_mm=449.9, clear_height_mm=900), {"WINDOW_WIDTH"}),
    (dict(clear_height_mm=449.9, clear_width_mm=900), {"WINDOW_HEIGHT"}),
    (dict(clear_height_mm=600, clear_width_mm=550), set()),
    (dict(clear_height_mm=600, clear_width_mm=549.99), {"WINDOW_AREA"}),
    (dict(clear_height_mm=450, clear_width_mm=450), {"WINDOW_AREA"}),
    (dict(sill_mm=1100), set()), (dict(sill_mm=1100.1), {"WINDOW_SILL"}),
    (dict(operable=False), {"WINDOW_ACCESS"}), (dict(safe_landing=False), {"WINDOW_ACCESS"}),
])
def test_bedroom_rescue_window_constraints_are_conjunctive(patch, expected):
    s = demo_fire_egress_spec()
    s["rooms"][1]["window"].update(patch)
    assert codes(s) == expected
    s["rooms"][1]["window"] = None
    assert codes(s) == {"BEDROOM_ESCAPE"}
    assert audit_fire_egress(s)["rooms"][1]["status"] == "HOLD"


@pytest.mark.parametrize("room,wrong", [(0, "heat"), (1, "heat"), (2, "photoelectric"), (3, "none")])
def test_detector_type_count_and_interconnection_are_separate(room, wrong):
    s = demo_fire_egress_spec()
    s["rooms"][room].update(detector=wrong, interconnected=False, detectors=0)
    assert codes(s) == {"DETECTOR_TYPE", "DETECTOR_COVERAGE", "INTERCONNECTION"}
    s = demo_fire_egress_spec("office")
    s["rooms"][1]["detectors"] = 2
    assert codes(s) == {"DETECTOR_COVERAGE"}


@pytest.mark.parametrize("device,code", [("keluar_signs", "KELUAR"), ("emergency_lights", "EMERGENCY_LIGHT")])
def test_turns_junctions_stairs_and_exit_equipment(device, code):
    s = demo_fire_egress_spec()
    s[device].remove(6)
    s["stairs"].append(3)
    other = "emergency_lights" if device == "keluar_signs" else "keluar_signs"
    s[other].append(3)
    r = audit_fire_egress(s)
    assert codes(s) == {code}
    assert r["violations"][0]["observed"] == [3, 6]
    assert set(r["needed_nodes"]) == {0, 1, 2, 3, 4, 5, 6}


@pytest.mark.parametrize("patch", [dict(serviced=False), dict(kind="water"), dict(kind="CO2")])
def test_non_abc_or_unserviced_units_cannot_mask_missing_protection(patch):
    s = demo_fire_egress_spec()
    s["extinguishers"][0].update(patch)
    assert codes(s) == {"ABC_REACH"}
    assert audit_fire_egress(s)["metrics"]["abc_reach_mm"] is None


@pytest.mark.parametrize("key,change", [
    ("nodes_mm", [[0, 0], [0, 0]]), ("exits", [dict(node=0)]), ("sprinklered", 1), ("level", 0),
    ("links", [[0, 1]]), ("links", [[0, 1], [1, 0]]), ("links", [[0, 0]]), ("links", [[0, 9]]),
    ("links", [[1, 5]]), ("links", [[0, 1], [0, 2]]), ("keluar_signs", [0, 0]), ("emergency_lights", [99]),
    ("rooms", []), ("use", "<unknown>"), ("stairs", [False]), ("extinguishers", [{"kind": "<marker>"}]),
])
def test_invalid_topology_fails_closed_and_never_echoes_free_text(key, change):
    s = demo_fire_egress_spec()
    s[key] = change
    r = audit_fire_egress(s)
    assert r["status"] == "INVALID_SPEC" and "<unknown>" not in json.dumps(r) and "<marker>" not in json.dumps(r)
    with pytest.raises(ValueError):
        render_fire_egress_csv(s)


def test_a_crossing_requires_a_real_junction():
    s = demo_fire_egress_spec()
    s["nodes_mm"].extend([[13500, 3500], [5000, 3500]])
    s["links"].append([9, 10])
    r = audit_fire_egress(s)
    assert "junction" in r["violations"][0]["message"]


def test_svg_and_csv_preserve_each_edge_and_individual_room_lengths():
    s = demo_fire_egress_spec()
    root = ET.fromstring(render_fire_egress_svg(s))
    lines = root.findall('{*}path[@class="walk"]')
    assert len(lines) == 8 and len(root.findall('{*}rect[@class="node"]')) == 9
    links = {tuple(map(int, path.get("data-nodes").split())): float(path.get("data-mm")) for path in lines}
    for i, j in s["links"]:
        assert links[i, j] == math.dist(s["nodes_mm"][i], s["nodes_mm"][j])
    rows = list(csv.DictReader(io.StringIO(render_fire_egress_csv(s))))
    assert [row["Purpose"] for row in rows] == ["hallway", "bedroom", "kitchen", "bedroom"]
    assert [float(row["Travel_m"]) for row in rows] == [9, 20, 7.5, 13]
    assert sum(int(row["Occupants"]) for row in rows) == 6
    assert rows[1]["Window_m2"] == "0.63" and rows[2]["Detector"] == "heat"
    s["keluar_signs"].pop()
    assert all(row["Gate"] == "HOLD" for row in csv.DictReader(io.StringIO(render_fire_egress_csv(s))))

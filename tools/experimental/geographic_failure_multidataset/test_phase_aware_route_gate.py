from __future__ import annotations

import copy
import math
import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from phase_aware_route_gate import PhaseGateError, verify_phase_route  # noqa: E402


def packet() -> dict:
    graph = {101: [], 102: [103], 103: [104], 104: []}
    return {
        "start_lane": 101,
        "goal_lane": 104,
        "source_route": [101, 102, 103, 104],
        "successor_graph": graph,
        "phase_edge": (101, 102),
        "lanelet2": {
            "from_lane": 101, "to_lane": 102, "directly_shared_boundary": True,
            "source_role": "left", "target_role": "right",
            "source_one_way": "yes", "target_one_way": "yes",
            "source_subtype": "highway", "target_subtype": "highway",
            "boundary_way_type": "line_thin", "boundary_way_subtype": "dashed",
            "native_left_neighbor": 102, "germany_vehicle_can_change_lane": True,
            "loader_error_count": 0, "access_restrictions": [],
        },
        "opendrive": {
            "same_lane_section": True, "adjacent_lanes": True, "same_direction": True,
            "road_mark_type": "broken", "lane_change": "both",
            "source_centerline_match_error_m": 0.21,
            "target_centerline_match_error_m": 0.31,
            "shared_boundary_match_error_m": 0.18,
        },
        "physical_blockers": ["converter_goal_sample85_route_unreachable",
                              "converter_native_scope_excluded"],
    }


def run(data: dict):
    return verify_phase_route(**data)


class PhaseAwareRouteGateTests(unittest.TestCase):
    def test_exact_one_edge_overlay_preserves_graph_and_false_history(self):
        data = packet()
        original = copy.deepcopy(data["successor_graph"])
        result = run(data)
        self.assertFalse(result["historic_successor_only_reachable"])
        self.assertTrue(result["temporary_phase_overlay_reachable"])
        self.assertFalse(result["exit_lanes_changed"])
        self.assertEqual(result["temporary_overlay_shortest_path"], data["source_route"])
        self.assertEqual(data["successor_graph"], original)

    def test_forbidden_or_missing_lanelet_permission_fails_closed(self):
        for field, bad in (("boundary_way_subtype", "solid"),
                           ("germany_vehicle_can_change_lane", False),
                           ("to_lane", 999)):
            with self.subTest(field=field):
                data = packet()
                data["lanelet2"][field] = bad
                with self.assertRaises(PhaseGateError):
                    run(data)

    def test_incorrect_opendrive_mark_or_registration_fails_closed(self):
        for field, bad in (("lane_change", "none"), ("same_direction", False),
                           ("shared_boundary_match_error_m", 0.5)):
            with self.subTest(field=field):
                data = packet()
                data["opendrive"][field] = bad
                with self.assertRaises(PhaseGateError):
                    run(data)

    def test_registration_errors_must_be_finite_nonnegative_and_below_limit(self):
        for bad in (math.nan, math.inf, -0.01, 0.5):
            with self.subTest(error=bad):
                data = packet()
                data["opendrive"]["source_centerline_match_error_m"] = bad
                with self.assertRaises(PhaseGateError):
                    run(data)

    def test_unrelated_physical_blocker_or_missing_successor_fails_closed(self):
        data = packet()
        data["physical_blockers"].append("ego_box_outside_supported_drivable_union")
        with self.assertRaises(PhaseGateError):
            run(data)

    def test_missing_fixed_goal_or_phase_vertex_fails_closed(self):
        for graph in (
            {101: [], 102: [103], 103: []},
            {101: [], 103: [104], 104: []},
        ):
            with self.subTest(graph=graph):
                data = packet()
                data["successor_graph"] = graph
                with self.assertRaises(PhaseGateError):
                    run(data)
        data = packet()
        data["successor_graph"][102] = []
        with self.assertRaises(PhaseGateError):
            run(data)


if __name__ == "__main__":
    unittest.main()

"""Physical audit v2 ("pedestrian option A"): synthetic geometry plus a v1 byte-identity check."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from geotransfer_gap.config import PROJECT_ROOT
from geotransfer_gap.validation import audit_physical_source as aps

STEPS = 3
INDEX = "runs/german_200_overnight/v1_final/primary_candidate_index.json"


def actor(track_id, kind, x, y, length, width, imputed=False, heading=0.0):
    return {
        "id": track_id,
        "type": kind,
        "length": length,
        "width": width,
        "dimension_imputed": imputed,
        "position": [{"x": x, "y": y}] * STEPS,
        "heading": [heading] * STEPS,
        "valid": [True] * STEPS,
    }


def car(track_id=2, x=0.0, y=0.0):
    return actor(track_id, "vehicle", x, y, 4.0, 1.8)


def ped(y, x=0.0, track_id=3):
    return actor(track_id, "pedestrian", x, y, 0.6, 0.6, imputed=True)


def detail(a, b, gap, reviewable=False):
    return {
        "track_ids": [a["id"], b["id"]],
        "minimum_ego_box_gap_m": gap,
        "reviewable_annotation_overlap": reviewable,
    }


def classify(a, b, gap, reviewable=False):
    return aps.classify_overlap_pair_v2(a, b, detail(a, b, gap, reviewable))


class ClassificationTests(unittest.TestCase):
    def test_centre_outside_is_logged_only(self):
        # Ped box spans y 0.7..1.3 and touches the car (half width 0.9); centre y=1.0 is outside.
        rec = classify(car(), ped(1.0), gap=10.0)
        self.assertEqual(rec["class"], "imputed_box_contact")
        self.assertFalse(rec["blocks"] or rec["needs_review"])
        self.assertEqual(rec["centre_inside_steps"], [])
        self.assertAlmostEqual(rec["closest_centre_distance_m"], 0.1)
        self.assertEqual(rec["closest_centre_step"], 0)
        self.assertEqual(rec["dimension_imputed"], [False, True])
        self.assertEqual(rec["types"], ["vehicle", "pedestrian"])

    def test_centre_inside_far_from_ego_goes_to_review(self):
        rec = classify(car(), ped(0.5), gap=10.0)
        self.assertEqual(rec["class"], "review_imputed_vru")
        self.assertTrue(rec["needs_review"] and not rec["blocks"])
        self.assertEqual(rec["centre_inside_steps"], [0, 1, 2])
        self.assertEqual(rec["closest_centre_distance_m"], 0.0)

    def test_near_ego_is_rejected_inside_or_outside(self):
        for y in (0.5, 1.0):
            rec = classify(car(), ped(y), gap=2.99)
            self.assertEqual(rec["class"], "rejected_near_ego")
            self.assertTrue(rec["blocks"] and not rec["needs_review"])
        # The 3.0 m threshold itself is not "near".
        self.assertEqual(classify(car(), ped(0.5), gap=3.0)["class"], "review_imputed_vru")

    def test_inside_at_only_some_steps(self):
        p = ped(1.0)
        p["position"][1] = {"x": 0.0, "y": 0.5}
        rec = classify(car(), p, gap=5.0)
        self.assertEqual(rec["class"], "review_imputed_vru")
        self.assertEqual(rec["centre_inside_steps"], [1])

    def test_imputed_cyclist_same_rule(self):
        cyclist = actor(3, "cyclist", 0.0, 1.0, 1.8, 0.6, imputed=True)
        self.assertEqual(classify(car(), cyclist, gap=8.0)["class"], "imputed_box_contact")
        cyclist["position"] = [{"x": 0.0, "y": 0.3}] * STEPS
        self.assertEqual(classify(car(), cyclist, gap=8.0)["class"], "review_imputed_vru")
        self.assertEqual(classify(car(), cyclist, gap=1.0)["class"], "rejected_near_ego")

    def test_vehicle_vehicle_unchanged(self):
        b = car(3, y=1.0)
        rec = classify(car(), b, gap=10.0)
        self.assertEqual(rec["class"], "v1_rule")
        self.assertTrue(rec["blocks"] and not rec["needs_review"])
        self.assertEqual(rec["centre_inside_steps"], [])

    def test_real_dimension_pedestrian_unchanged(self):
        real = actor(3, "pedestrian", 0.0, 0.5, 0.5, 0.5, imputed=False)
        rec = classify(car(), real, gap=10.0)
        self.assertEqual(rec["class"], "v1_rule")
        self.assertTrue(rec["blocks"])

    def test_gap_none_keeps_v1_outcome(self):
        rec = classify(car(), ped(0.5), gap=None)
        self.assertEqual(rec["class"], "v1_rule_gap_none")
        self.assertTrue(rec["blocks"] and not rec["needs_review"])

    def test_v1_reviewable_keeps_status(self):
        rec = classify(car(), car(3, y=1.0), gap=10.0, reviewable=True)
        self.assertEqual(rec["class"], "v1_reviewable")
        self.assertTrue(rec["needs_review"] and not rec["blocks"])

    def test_point_box_distance_rotated(self):
        box = actor(1, "vehicle", 1.0, 2.0, 4.0, 2.0, heading=3.141592653589793 / 2)
        # Heading +y: half length 2 along y, half width 1 along x.
        self.assertEqual(aps.point_box_distance((1.0, 3.5), box, 0), 0.0)
        self.assertAlmostEqual(aps.point_box_distance((3.0, 2.0), box, 0), 1.0)
        self.assertAlmostEqual(aps.point_box_distance((1.0, 5.0), box, 0), 1.0)


class ReportTests(unittest.TestCase):
    @staticmethod
    def report(others, gap, ego_contact=False, reviewable=False):
        ego = car(1, x=50.0)
        objects = [ego, car(2)] + others
        v1 = {
            "source_box_boundary_contacts": {"1": {"count": 1}} if ego_contact else {},
            "source_box_actor_overlap_details": {
                f"2-{o['id']}": detail(objects[1], o, gap, reviewable) for o in others
            },
        }
        return aps.physical_v2_report(objects, v1, 1)

    def test_status_levels(self):
        clear = self.report([ped(1.0)], gap=9.0)
        self.assertEqual((clear["physical_v2_status"], clear["blocking_reasons"]), ("clear", []))
        self.assertEqual(clear["protocol_version"], "v2")
        review = self.report([ped(1.0), ped(0.5, track_id=4)], gap=9.0)
        self.assertEqual(review["physical_v2_status"], "review")
        near = self.report([ped(0.5)], gap=1.0)
        self.assertEqual(near["physical_v2_status"], "rejected")
        self.assertEqual(near["blocking_reasons"], ["rejected_near_ego"])

    def test_blocker_beats_review_and_ego_contact_rejects(self):
        both = self.report([ped(0.5), car(4, y=1.0)], gap=9.0)
        self.assertEqual(both["physical_v2_status"], "rejected")
        self.assertEqual(both["blocking_reasons"], ["unreviewable_source_box_overlap"])
        contact = self.report([ped(1.0)], gap=9.0, ego_contact=True)
        self.assertEqual(contact["physical_v2_status"], "rejected")
        self.assertEqual(contact["blocking_reasons"], ["source_ego_box_boundary_contact"])

    def test_v1_reviewable_pair_is_review(self):
        rep = self.report([car(4, y=1.0)], gap=9.0, reviewable=True)
        self.assertEqual(rep["physical_v2_status"], "review")


def real_scene():
    root = Path(os.environ.get("GEOTRANSFER_PROJECT", PROJECT_ROOT))
    index = root / INDEX
    if not index.is_file():
        return None
    for cand in json.loads(index.read_text())["candidates"]:
        testing = Path(cand["output_root"]) / "testing"
        if cand["primary_status"] == "source_physical_rejection" and (
            testing / "physical_source_audit.json"
        ).is_file():
            return testing
    return None


class V1ByteIdentityTests(unittest.TestCase):
    def setUp(self):
        source = real_scene()
        if source is None:
            self.skipTest("German-200 v1 evidence not available")
        self.saved = (source / "physical_source_audit.json").read_bytes()
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.root / "testing").mkdir()
        for name in ("validation.json", "map_000000.bin", *(p.name for p in source.glob("ind_*.json"))):
            shutil.copy(source / name, self.root / "testing" / name)

    def run_cli(self, *args):
        env = dict(os.environ, PYTHONPATH=os.pathsep.join(sys.path))
        subprocess.run(
            [sys.executable, "-m", "geotransfer_gap.validation.audit_physical_source", "--root", str(self.root), *args],
            check=True, env=env, stdout=subprocess.DEVNULL,
        )

    def test_default_cli_is_v1_and_byte_identical(self):
        self.run_cli()
        testing = self.root / "testing"
        self.assertEqual((testing / "physical_source_audit.json").read_bytes(), self.saved)
        self.assertFalse((testing / "physical_source_audit_v2.json").exists())

    def test_v2_writes_extra_file_and_keeps_v1_bytes(self):
        self.run_cli("--protocol", "v2")
        testing = self.root / "testing"
        self.assertEqual((testing / "physical_source_audit.json").read_bytes(), self.saved)
        v2 = json.loads((testing / "physical_source_audit_v2.json").read_text())
        self.assertEqual(v2["protocol_version"], "v2")
        self.assertIn(v2["physical_v2_status"], {"rejected", "review", "clear"})
        override = self.root / "elsewhere.json"
        self.run_cli("--protocol", "v2", "--v2-output", str(override))
        self.assertEqual(json.loads(override.read_text()), v2)


if __name__ == "__main__":
    unittest.main()

# SPDX-License-Identifier: Apache-2.0
"""Tests for chainkinetics_ref.py: one complete squat with a known answer, and one case per refusal.

    python3 -m pip install -r reference-impl/requirements.txt 'jsonschema>=4'
    python3 reference-impl/test_chainkinetics_ref.py

All inputs are synthetic. They test what the script does, not its accuracy on athletes.
"""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import yaml
from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "reference-impl" / "chainkinetics_ref.py"
BACK_SQUAT = ROOT / "movement-standards" / "back_squat.yaml"
WALL_BALL = ROOT / "movement-standards" / "wall_ball.yaml"
SCHEMA = Draft202012Validator(json.loads((ROOT / "schema" / "result.schema.json").read_text()))

# One squat at 100 Hz: 1 s standing, knee flexion 0 -> 120 -> 0 deg over 2 s, 1 s standing.
T = np.arange(401) / 100
FLEX = 60 * (1 - np.cos(np.pi * np.clip(T - 1, 0, 2)))
# joint: (excursion relative to the knee, constant moment in N*m)
JOINTS = {"hip_flexion_r": (0.8, 100), "hip_flexion_l": (0.8, 90),
          "knee_angle_r": (1.0, 80), "knee_angle_l": (1.0, 70),
          "ankle_angle_r": (0.2, 60), "ankle_angle_l": (0.2, 50)}
# The top state ends when flexion passes 18 deg (165 - 3 hysteresis), last at t = 1.25 s, and
# starts again when flexion is back to 15 deg, first at t = 2.77 s.
START, END = 1.25, 2.77
CTT = 450 * (END - START)                                             # sum of moments x time
SWEEP = 240 - 60 * (1 - np.cos(np.pi * 0.25)) - 60 * (1 - np.cos(np.pi * 1.77))    # deg, knee
CWM = np.deg2rad(SWEEP) * sum(scale * moment for scale, moment in JOINTS.values())

# Hip joint centers drop from 0.93 m to 0.47 m; the knees stay at 0.50 m. Depth margin 0.03 m.
HIP = 0.93 - 0.46 * FLEX / 120
KNEE = np.full_like(T, 0.50)
MARKERS = {"RHJC_study": HIP, "LHJC_study": HIP, "r_knee_study": KNEE, "L_knee_study": KNEE}


def write_storage(path, columns, degrees=False):
    rows = np.column_stack(list(columns.values()))
    path.write_text(f"synthetic\ninDegrees={'yes' if degrees else 'no'}\nendheader\n"
                    + "\t".join(columns) + "\n"
                    + "\n".join("\t".join(f"{x:.8f}" for x in row) for row in rows) + "\n")


def write_trc(path, time, heights, units="m"):
    lines = ["PathFileType\t4\t(X/Y/Z)\tsynthetic.trc",
             "DataRate\tCameraRate\tNumFrames\tNumMarkers\tUnits",
             f"100\t100\t{len(time)}\t{len(heights)}\t{units}",
             "Frame#\tTime\t" + "\t\t\t".join(heights),
             "\t\t" + "\t".join(f"{c}{i + 1}" for i in range(len(heights)) for c in "XYZ"), ""]
    for k, t in enumerate(time):
        cells = [str(k + 1), f"{t:.8f}"]
        for y in heights.values():
            cells += ["", "", ""] if np.isnan(y[k]) else ["0", f"{y[k]:.6f}", "0"]
        lines.append("\t".join(cells))
    path.write_text("\n".join(lines) + "\n")


class Case(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir = Path(temp.name)
        self.angles = {"time": T, **{j: s * FLEX for j, (s, _) in JOINTS.items()}}
        self.moments = {"time": T, **{j + "_moment": np.full_like(T, m)
                                      for j, (_, m) in JOINTS.items()}}
        self.marker_time, self.markers, self.units = T, dict(MARKERS), "m"
        self.confidence = {"time": T, **{m: np.full_like(T, 0.95) for m in MARKERS}}
        self.args = {"--mass-kg": "80", "--load-kg": "60", "--tier": "2", "--grf-input": "modeled",
                     "--depth-uncertainty-m": "0.01", "--markers": "markers.trc",
                     "--marker-confidence": "confidence.sto"}

    def run_script(self, *extra):
        write_storage(self.dir / "angles.mot", self.angles, degrees=True)
        write_storage(self.dir / "moments.sto", self.moments)
        write_trc(self.dir / "markers.trc", self.marker_time, self.markers, self.units)
        write_storage(self.dir / "confidence.sto", self.confidence)
        cmd = [sys.executable, "-B", str(SCRIPT), "--kinematics", "angles.mot",
               "--kinetics", "moments.sto", "--out", "result.json", *extra]
        for option, value in self.args.items():
            cmd += [option, value]
        return subprocess.run(cmd, cwd=self.dir, capture_output=True, text=True)

    def score(self, *extra):
        proc = self.run_script(*extra)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        result = json.loads((self.dir / "result.json").read_text())
        SCHEMA.validate(result)
        return result

    def refuse(self, *expected, extra=()):
        proc = self.run_script(*extra)
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        self.assertIn("Refused:", proc.stderr)
        for text in expected:
            self.assertIn(text, proc.stderr)
        self.assertFalse((self.dir / "result.json").exists())

    def use_standard(self, change, base=BACK_SQUAT):
        std = yaml.safe_load(base.read_text())
        change(std)
        (self.dir / "standard.yaml").write_text(yaml.safe_dump(std))
        self.args["--standard"] = "standard.yaml"


class CompleteSquat(Case):
    def test_known_answer(self):
        result = self.score()
        effort, = result["efforts"]
        self.assertTrue(effort["valid"])
        self.assertFalse(effort["review_flag"])
        self.assertEqual(effort["window"], {"t_start": START, "t_end": END})
        self.assertAlmostEqual(effort["metrics"]["ctt"]["value"], CTT, places=3)
        self.assertAlmostEqual(effort["metrics"]["cwm"]["value"] / CWM, 1, delta=0.001)
        self.assertAlmostEqual(effort["validity_detail"]["measured"]["depth_margin_m"], 0.03, places=3)
        self.assertEqual(result["aggregate"]["cwm_total"], effort["metrics"]["cwm"])
        self.assertEqual(result["movement_standard"]["ref"], "back_squat@1")
        self.assertEqual(result["dynamics_model"]["chain_joints"], list(JOINTS))

    def test_millimeter_markers_give_the_same_depth(self):
        self.markers = {name: 1000 * y for name, y in MARKERS.items()}
        self.units = "mm"
        measured = self.score()["efforts"][0]["validity_detail"]["measured"]
        self.assertAlmostEqual(measured["depth_margin_m"], 0.03, places=3)

    def test_wobble_at_lockout_is_not_a_rep(self):
        # Flexion of 14 to 17 deg crosses the 15 deg threshold but stays inside the hysteresis.
        still = (T > 3.2) & (T < 3.8)
        for joint in ("knee_angle_r", "knee_angle_l"):
            self.angles[joint] = np.where(still, 15.5 + 1.5 * np.sin(20 * T), self.angles[joint])
        self.assertEqual(len(self.score()["efforts"]), 1)


class InvalidInputs(Case):
    def test_load_must_be_zero_or_more(self):
        for load in ("-1", "nan", "inf"):
            with self.subTest(load):
                self.args["--load-kg"] = load
                self.refuse("--load-kg is")
        self.args["--load-kg"] = "0"
        load = self.score()["external_load"]
        self.assertEqual((load["type"], load["mass_kg"]), ("bodyweight", 0))

    def test_a_blank_confidence_file_is_refused_in_every_profile(self):
        self.args["--marker-confidence"] = ""
        for profile in ("training", "reference", "sanctioned"):
            with self.subTest(profile):
                self.args["--profile"] = profile
                self.refuse("--marker-confidence is blank")

    def test_other_numbers_and_blanks(self):
        for option, value in (("--mass-kg", "0"), ("--mass-kg", "-80"), ("--mass-kg", "nan"),
                              ("--height-m", "0"), ("--height-m", "inf"), ("--devices", "0"),
                              ("--depth-uncertainty-m", "0"), ("--markers", " "), ("--fiducial", "")):
            with self.subTest(option=option, value=value):
                before = dict(self.args)
                self.args[option] = value
                self.refuse(f"{option} is")
                self.args = before


class MissingJoints(Case):
    def test_each_missing_moment(self):
        for joint in JOINTS:
            with self.subTest(joint):
                column = self.moments.pop(joint + "_moment")
                self.refuse(joint + "_moment")
                self.moments[joint + "_moment"] = column

    def test_missing_angle(self):
        del self.angles["ankle_angle_l"]
        self.refuse("ankle_angle_l (angle)")


class UnreadRules(Case):
    def test_wall_ball(self):
        self.args["--standard"] = str(WALL_BALL)
        self.refuse("load_contact is not implemented", "target is not implemented",
                    "validity_requires is not implemented")

    def test_unknown_missing_and_changed_rules(self):
        def change(std):
            std["states"]["bottom"]["pause_s"] = 1
            std["kinematic_envelope"]["out_of_plane_velocity_cap"] = 2.0
            std["confidence_aggregation"] = "mean"
            del std["uncertainty_to_passfail"]
        self.use_standard(change)
        self.refuse("states.bottom.pause_s is not implemented", "out_of_plane_velocity_cap: 2.0",
                    "confidence_aggregation: 'mean'", "uncertainty_to_passfail is missing")

    def test_depth_inputs_are_required(self):
        for option in ("--markers", "--depth-uncertainty-m"):
            with self.subTest(option):
                value = self.args.pop(option)
                self.refuse("back_squat@1 cannot be checked", option)
                self.args[option] = value


class Depth(Case):
    def judged(self):
        result = self.score()
        self.assertEqual(result["aggregate"]["valid_effort_count"], 0)
        self.assertEqual(result["aggregate"]["cwm_total"]["value"], 0)
        effort, = result["efforts"]
        self.assertFalse(effort["valid"])
        return effort["review_flag"], effort["uncounted_reason"]

    def test_too_high_is_a_no_rep(self):
        self.markers["RHJC_study"] = self.markers["LHJC_study"] = HIP + 0.05
        self.assertEqual(self.judged(), (False, "did not reach required depth"))

    def test_one_high_side_is_a_no_rep(self):
        self.markers["LHJC_study"] = HIP + 0.05
        self.assertEqual(self.judged(), (False, "did not reach required depth"))

    def test_margin_inside_uncertainty_is_reviewed(self):
        self.args["--depth-uncertainty-m"] = "0.04"
        self.assertEqual(self.judged(), (True, "held for review: depth is within its uncertainty"))

    def test_low_confidence_at_the_bottom_is_reviewed(self):
        self.confidence["L_knee_study"] = np.where((T > 1.6) & (T < 2.4), 0.79, 0.95)
        flag, reason = self.judged()
        self.assertTrue(flag)
        self.assertIn("confidence", reason)

    def test_a_hip_is_never_paired_with_the_other_knee(self):
        del self.markers["LHJC_study"], self.markers["r_knee_study"]
        self.refuse("L hip_crease", "R knee_top")

    def test_confidence_must_be_a_fraction_for_every_marker(self):
        self.confidence["RHJC_study"] = np.full_like(T, 95.0)
        self.refuse("between 0 and 1")
        del self.confidence["RHJC_study"]
        self.refuse("No confidence column for: RHJC_study")


class ConfidenceNotRecorded(Case):
    def setUp(self):
        super().setUp()
        del self.args["--marker-confidence"]

    def test_training_scores_and_says_so(self):
        result = self.score()
        self.assertEqual(result["movement_standard"]["rules_not_checked"],
                         ["keypoints.confidence_min"])
        effort, = result["efforts"]
        self.assertTrue(effort["valid"])
        self.assertAlmostEqual(effort["metrics"]["ctt"]["value"], CTT, places=3)
        measured = effort["validity_detail"]["measured"]
        self.assertEqual(measured["marker_confidence"], "not_recorded")
        self.assertNotIn("all_frames_confident", measured)
        self.assertNotIn("confidence.sto", result["generated_by"]["source_files"])
        self.assertIn("NOT RECORDED", self.run_script().stdout)

    def test_the_other_depth_rules_still_apply(self):
        self.markers["LHJC_study"] = HIP + 0.05
        self.assertEqual(self.score()["efforts"][0]["uncounted_reason"], "did not reach required depth")
        self.markers["LHJC_study"] = HIP
        self.args["--depth-uncertainty-m"] = "0.04"
        self.assertTrue(self.score()["efforts"][0]["review_flag"])

    def test_other_profiles_are_refused(self):
        self.args["--profile"] = "reference"
        self.refuse("--marker-confidence")
        self.args["--profile"] = "sanctioned"
        self.refuse("marker confidence is not recorded")

    def test_schema_allows_the_mark_in_training_only(self):
        result = self.score()
        for profile in ("sanctioned", "reference"):
            self.assertFalse(SCHEMA.is_valid({**result, "profile": profile}))

    def test_recorded_confidence_carries_no_mark(self):
        self.args["--marker-confidence"] = "confidence.sto"
        result = self.score()
        self.assertNotIn("rules_not_checked", result["movement_standard"])
        measured = result["efforts"][0]["validity_detail"]["measured"]
        self.assertTrue(measured["all_frames_confident"])
        self.assertNotIn("marker_confidence", measured)


class TimeCoverage(Case):
    def test_moments_from_another_time(self):
        self.moments["time"] = T + 100
        self.refuse("The moment file does not cover the rep")

    def test_moments_that_stop_or_skip_inside_the_rep(self):
        full = self.moments
        for name, keep in (("stop", T < 2.5), ("skip", (T < 1.8) | (T > 2.0))):
            with self.subTest(name):
                self.moments = {k: v[keep] for k, v in full.items()}
                self.refuse("The moment file does not cover the rep")

    def test_moments_trimmed_outside_the_rep_still_score(self):
        keep = (T >= START) & (T <= END)
        self.moments = {k: v[keep] for k, v in self.moments.items()}
        ctt = self.score()["aggregate"]["ctt_total"]["value"]
        self.assertAlmostEqual(ctt, CTT, places=3)

    def test_markers_and_confidence(self):
        self.marker_time = T + 100
        self.refuse("Marker RHJC_study does not cover the rep")
        self.marker_time = T
        self.confidence["time"] = T + 100
        self.refuse("The marker-confidence file does not cover the rep")

    def test_marker_dropout(self):
        self.markers["r_knee_study"] = np.where((T > 1.8) & (T < 2.0), np.nan, KNEE)
        self.refuse("Marker r_knee_study does not cover the rep")

    def test_skipped_angle_frames(self):
        self.angles = {k: v[(T < 1.8) | (T > 2.0)] for k, v in self.angles.items()}
        self.refuse("skips frames")


class Profile(Case):
    def test_sanctioned_lists_what_is_missing(self):
        self.args["--profile"] = "sanctioned"
        self.refuse("--consent-recorded", "--minor", "--baseline-band", "placeholder")

    def test_sanctioned_is_refused_even_with_everything_stated(self):
        self.args.update({"--profile": "sanctioned", "--minor": "no", "--baseline-band": "best"})
        self.refuse("placeholder", extra=["--consent-recorded"])


class StatedDetails(Case):
    def test_nothing_unstated_is_written(self):
        result = self.score()
        self.assertEqual(result["capture"], {"tier": 2})
        self.assertEqual(set(result["external_load"]), {"type", "mass_kg", "load_tracking"})
        self.assertNotIn("segment_model", result["dynamics_model"])
        self.assertNotIn("anthropometric_source", result["dynamics_model"])
        self.assertEqual(result["athlete"], {"mass_kg": 80, "consent": {"public_leaderboard_optin": False}})

    def test_stated_details_are_written(self):
        self.args.update({"--devices": "3", "--fiducial": "board", "--calibration-method": "method",
                          "--contact-points": "bar on back", "--force-model": "plates",
                          "--force-distribution": "measured_per_foot", "--segment-model": "model",
                          "--anthropometry": "table"})
        result = self.score()
        self.assertEqual(result["capture"], {"tier": 2, "devices": 3,
                                             "calibration": {"method": "method", "fiducial": "board"}})
        load = result["external_load"]
        self.assertEqual((load["contact_points"], load["force_model"], load["force_distribution"]),
                         ("bar on back", "plates", {"method": "measured_per_foot"}))
        self.assertEqual(result["dynamics_model"]["segment_model"], "model")
        self.assertEqual(result["dynamics_model"]["anthropometric_source"], "table")

    def test_facts_the_result_needs_have_no_default(self):
        for option in ("--mass-kg", "--load-kg", "--tier", "--grf-input"):
            with self.subTest(option):
                value = self.args.pop(option)
                proc = self.run_script()
                self.assertEqual(proc.returncode, 2)
                self.assertIn(option, proc.stderr)
                self.args[option] = value


if __name__ == "__main__":
    unittest.main()

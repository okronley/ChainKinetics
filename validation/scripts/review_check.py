# SPDX-License-Identifier: Apache-2.0
"""Recheck the synthetic cases in FINDINGS.md with the current reference CLI.

Controls must work. The numbered cases print observations for manual review,
so a successful exit alone says nothing about whether a finding is resolved.
All generated inputs and results live in a temporary directory.
"""

import json
import subprocess
import sys
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from jsonschema import Draft202012Validator


ROOT = Path(__file__).resolve().parents[2]
PROGRAM = ROOT / "reference-impl/chainkinetics_ref.py"
WALL = ROOT / "movement-standards/wall_ball.yaml"
SCHEMA = ROOT / "schema/result.schema.json"


def write_storage(path, columns, degrees=False):
    rows = np.column_stack(list(columns.values()))
    with path.open("w") as f:
        print("Synthetic", "version=1", f"nRows={len(rows)}", f"nColumns={len(columns)}",
              "inDegrees=" + ("yes" if degrees else "no"), "endheader", "\t".join(columns),
              sep="\n", file=f)
        np.savetxt(f, rows, fmt="%.10f", delimiter="\t")


def write_markers(path, t, heights):
    zero = np.zeros_like(t)
    xyz = [col for y in heights.values() for col in (zero, y, zero)]
    rows = np.column_stack([np.arange(1, len(t) + 1), t, *xyz])
    with path.open("w") as f:
        print(f"PathFileType\t4\t(X/Y/Z)\t{path.name}", file=f)
        print("DataRate\tCameraRate\tNumFrames\tNumMarkers\tUnits\tOrigDataRate"
              "\tOrigDataStartFrame\tOrigNumFrames", file=f)
        print(f"100\t100\t{len(t)}\t{len(heights)}\tm\t100\t1\t{len(t)}", file=f)
        print("Frame#\tTime\t" + "\t\t\t".join(heights), file=f)
        print("\t\t" + "\t".join(f"{c}{i+1}" for i in range(len(heights)) for c in "XYZ"), file=f)
        np.savetxt(f, rows, fmt="%.10f", delimiter="\t")


def make_inputs(folder):
    # One smooth squat at 100 Hz with standing pauses. Each leg covers
    # 0.8 + 1 + 0.2 = 2 times the knee excursion across hip, knee and ankle.
    t = np.arange(251) / 100
    flex = 60 * (1 - np.cos(np.pi * np.clip(t - 0.25, 0, 2)))
    scales = {"hip_flexion": 0.8, "knee_angle": 1.0, "ankle_angle": 0.2}
    squat = {f"{joint}_{side}": s * flex for joint, s in scales.items() for side in "rl"}
    arms = {f"{joint}_flex_{side}": flex for joint in ("arm", "elbow") for side in "rl"}
    angles = {**squat, **arms}
    write_storage(folder / "angles.mot", {"time": t, **angles}, degrees=True)
    radians = {name: np.deg2rad(values) for name, values in angles.items()}
    write_storage(folder / "radians.mot", {"time": t, **radians})

    for name, joints, offset in [("all", squat, 0), ("late", squat, 100),
                                 ("one", ["knee_angle_r"], 0), ("wall", angles, 0)]:
        moments = {joint + "_moment": np.full_like(t, 10.0) for joint in joints}
        write_storage(folder / f"{name}.sto", {"time": t + offset, **moments})

    knee = np.full_like(t, 0.50)
    hip = 0.93 - 0.46 * flex / 120
    write_markers(folder / "paired.trc", t, {
        "RHJC_study": hip, "LHJC_study": hip, "L_knee_study": knee, "r_knee_study": knee,
    })
    # The left hip stays at least 3 cm above its knee in both CK-003 cases.
    left = {"LHJC_study": 0.95 - 0.42 * flex / 120, "L_knee_study": knee}
    write_markers(folder / "left.trc", t, left)
    write_markers(folder / "mixed.trc", t, {"RHJC_study": hip, **left})
    return t, flex


def schema_cases(base, validator):
    for mutation in ("work in watts", "empty metrics", "empty aggregate"):
        changed = deepcopy(base)
        if mutation == "work in watts":
            changed["efforts"][0]["metrics"]["cwm"]["unit"] = "W"
        elif mutation == "empty metrics":
            changed["efforts"][0]["metrics"] = {}
        else:
            changed["aggregate"] = {}
        print(f"CK-006 schema accepts {mutation}: {validator.is_valid(changed)}")


def check_window(base, t, flex):
    effort = base["efforts"][0]
    start, end = (effort["window"][key] for key in ("t_start", "t_end"))
    duration = end - start
    metrics = effort["metrics"]
    # Six constant 10 N*m moments. Compute work independently from the
    # unfiltered excursion, so a small difference after filtering is expected.
    expected_ctt = 60 * duration
    if duration <= 0 or not np.isclose(metrics["ctt"]["value"], expected_ctt, atol=0.0001):
        raise ValueError(f"Check baseline timing and CTT. Expected {expected_ctt} N*m*s.")
    x = flex[(t >= start) & (t <= end)]
    work = 40 * np.deg2rad(np.abs(np.diff(x)).sum())
    full = 40 * np.deg2rad(np.abs(np.diff(flex)).sum())
    print(f"CK-009 window {start} to {end} s, expected CTT {expected_ctt:.4f} N*m*s, "
          f"unfiltered CWM {work:.4f} J of {full:.4f} J, {1-work/full:.1%} outside")
    print(f"CK-010 reported mean {metrics['cpm_mean']['value']} W, "
          f"work / duration {metrics['cwm']['value']/duration:.4f} W")


def main():
    schema = json.loads(SCHEMA.read_text())
    Draft202012Validator.check_schema(schema)
    validator = Draft202012Validator(schema)
    with TemporaryDirectory(prefix="ck-review-") as temp:
        folder = Path(temp)
        t, flex = make_inputs(folder)

        def run(label, moments="all", markers="paired", extra=(), angles="angles.mot",
                control=False, load=0, grf="modeled"):
            output = label + ".json"
            cmd = [sys.executable, "-B", str(PROGRAM), "--kinematics", angles,
                   "--kinetics", moments + ".sto", "--mass-kg", "80", "--out", output,
                   "--load-kg", str(load), "--tier", "2", "--grf-input", grf,
                   "--depth-uncertainty-m", "0.01"]
            if markers:
                cmd.extend(["--markers", markers + ".trc"])
            proc = subprocess.run([*cmd, *extra], cwd=folder, capture_output=True, text=True)
            if proc.returncode:
                print(f"{label} exited {proc.returncode}\n{proc.stderr.strip()}")
                # A deliberate refusal must not be confused with a crash or CLI usage error.
                if control or proc.returncode != 1 or "Refused:" not in proc.stderr:
                    proc.check_returncode()
                if (folder / output).exists():
                    raise ValueError(f"{label} wrote a result despite refusing to score")
                return None
            result = json.loads((folder / output).read_text())
            agg = result["aggregate"]
            print(f"{label}: {result['movement_standard']['ref']} {result['profile']}, "
                  f"valid={agg['valid_effort_count']}, review={[e.get('review_flag') for e in result['efforts']]}, "
                  f"joints={len(result['dynamics_model']['chain_joints'])}, "
                  f"CWM={agg['cwm_total']['value']} J, CTT={agg['ctt_total']['value']} N*m*s, "
                  f"schema={validator.is_valid(result)}")
            if control:
                validator.validate(result)
                if agg["valid_effort_count"] != 1 or len(result["efforts"]) != 1:
                    raise ValueError(f"{label} should contain one valid squat")
            return result

        base = run("baseline", control=True)
        rad = run("radians", angles="radians.mot", control=True)
        if base["aggregate"] != rad["aggregate"]:
            raise ValueError("Degree and radian controls produced different rounded totals")
        print("Training rules not checked:", base["movement_standard"].get("rules_not_checked", []))
        run("CK-001 partial", moments="one")
        run("CK-002 disjoint", moments="late")
        run("CK-003 left-only", markers="left")
        run("CK-003 unpaired", markers="mixed")
        run("CK-004 training without markers", markers=None)
        run("CK-004 sanctioned without markers", markers=None, extra=["--profile", "sanctioned"])
        run("CK-005 no-hit", moments="wall", extra=["--standard", str(WALL)], load=6)
        schema_cases(base, validator)
        metadata = run("CK-007 metadata", grf="measured", load=60)
        if metadata:
            print("CK-007 GRF fields:", metadata["dynamics_model"]["ground_reaction_input"],
                  "|", metadata["external_load"].get("force_model"))
        check_window(base, t, flex)
        negative = run("CK-011 negative load", load=-1)
        if negative:
            print("CK-011 external load:", negative["external_load"])
        # An unset shell variable passed as "$confidence" can supply an empty path.
        run("CK-012 missing confidence", extra=["--profile", "reference"])
        blank = run("CK-012 empty confidence",
                    extra=["--profile", "reference", "--marker-confidence", ""])
        if blank:
            print("CK-012 reference rules not checked:",
                  blank["movement_standard"].get("rules_not_checked", []))


if __name__ == "__main__":
    main()

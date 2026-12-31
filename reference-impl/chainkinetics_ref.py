#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""
chainkinetics_ref.py -- ChainKinetics reference implementation (v0)

Ingests OpenCap / OpenSim output and emits a ChainKinetics result document
conforming to schema/result.schema.json.

Computes the three ChainKinetics quantities (spec section 1):

    CPM  Chain Power Magnitude  = sum_j |tau_j * omega_j|            [W]
    CWM  Chain Work Magnitude   = integral(CPM) over a valid effort  [J]
    CTT  Chain Torque-Time      = sum_j integral(|tau_j|)            [N*m*s]

and gates valid reps using a movement standard (default: back_squat@1, spec 7.2).

A result carries a standard's id only when every rule of that standard was run on complete
inputs. Otherwise the script stops, says why, and writes nothing. There is one exception: a
training result may go without marker confidence. It then lists the confidence rule under
movement_standard.rules_not_checked.

INPUTS (OpenSim text formats -- no OpenSim install required):
    --kinematics <.mot/.sto>        joint angles over time
    --kinetics   <.sto>             joint moments over time, columns named <joint>_moment
    --markers    <.trc>             3D marker positions, Y up, for the depth rule
    --marker-confidence <.sto>      confidence from 0 to 1 over time, one column per marker,
                                    named as in the .trc file. Optional for training.
    --depth-uncertainty-m <float>   half-width of the uncertainty of the hip-to-knee height
                                    difference, for the review rule (spec 7.3)
    --standard   <.yaml>            movement standard (default: back_squat.yaml)
    --mass-kg, --load-kg, --tier, --grf-input
                                    required, because the script cannot know them

Everything else about the capture, the models and the athlete is written only when stated on
the command line (spec 2a, 2b, 2d, 6a). Run with --help for the full list.

=======================  HONESTY / PROVISIONAL  =======================
Do NOT ship these numbers to a leaderboard as-is:
  * Uncertainty (spec 5a) here is a PLACEHOLDER keyed to the ground-reaction input
    class and capture band. It is NOT validated error propagation. Replace it with
    real propagation (keypoint confidence + per-keypoint convergence angle +
    GRF-model uncertainty) before any ranking use. Until then the script refuses
    to write a sanctioned result.
  * The 6 Hz zero-phase Butterworth filter is the provisional normative reference
    filter (spec 2c). Change it and you change the numbers.
  * The standard does not say how to combine the left and right sides for depth. The
    script needs both, and the shallower side decides.
======================================================================
"""

import argparse
import json
import re
import sys
import warnings
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from scipy.signal import butter, filtfilt

try:
    import yaml
except ImportError:
    sys.exit("Missing dependency: pyyaml. Run: pip install -r requirements.txt")

REF_IMPL = "chainkinetics_ref.py"
REF_VERSION = "0.6.2"

# NumPy 2.0 renamed trapz -> trapezoid; support both.
_trapz = getattr(np, "trapezoid", getattr(np, "trapz", None))


class Refusal(Exception):
    """The inputs cannot support the result that was asked for."""


# ----------------------------------------------------------------------
# OpenSim file parsing
# ----------------------------------------------------------------------
def load_storage(path):
    """Parse an OpenSim .sto/.mot file. Returns (header dict, columns list, ndarray)."""
    lines = Path(path).read_text().splitlines()
    header, i = {}, 0
    while i < len(lines):
        line = lines[i].strip()
        i += 1
        if line.lower() == "endheader":
            break
        if "=" in line:
            k, _, v = line.partition("=")
            header[k.strip().lower()] = v.strip()
    cols = [c.strip() for c in lines[i].split("\t") if c.strip() != ""]
    i += 1
    data = []
    for n, line in enumerate(lines[i:], start=i + 1):
        if not line.strip():
            continue
        vals = [float(x) for x in line.split("\t") if x.strip() != ""]
        if len(vals) != len(cols):
            raise Refusal(f"{path} line {n} has {len(vals)} values for {len(cols)} columns.")
        data.append(vals)
    if not data:
        raise Refusal(f"No data rows parsed from {path}")
    if "time" not in cols:
        raise Refusal(f"{path} has no 'time' column.")
    data = np.asarray(data)
    check_time(path, data[:, cols.index("time")])
    return header, cols, data


def load_trc(path):
    """Parse an OpenSim .trc file. Returns (time ndarray, {marker: (N,3) ndarray in m}).

    A blank cell becomes NaN, so a dropout never shifts another marker's values into place.
    """
    lines = Path(path).read_text().splitlines()
    meta = dict(zip(lines[1].split("\t"), lines[2].split("\t")))
    units = meta.get("Units", "").strip().lower()
    if units not in ("m", "mm"):
        raise Refusal(f"{path} gives its units as '{units}'. Expected m or mm.")
    scale = 0.001 if units == "mm" else 1.0
    markers = [m.strip() for m in lines[3].split("\t")[2:] if m.strip() != ""]
    width = 2 + 3 * len(markers)
    rows = []
    for n, line in enumerate(lines[5:], start=6):
        if not line.strip():
            continue
        cells = [c.strip() for c in line.split("\t")]
        if len(cells) < width or any(cells[width:]):
            raise Refusal(f"{path} line {n} does not match its {len(markers)} markers.")
        rows.append([float(c) if c else np.nan for c in cells[:width]])
    if not rows:
        raise Refusal(f"No data rows parsed from {path}")
    data = np.asarray(rows)
    check_time(path, data[:, 1])
    return data[:, 1], {m: scale * data[:, 2 + 3 * k:5 + 3 * k] for k, m in enumerate(markers)}


def check_time(path, time):
    if not np.all(np.isfinite(time)) or np.any(np.diff(time) <= 0):
        raise Refusal(f"Times in {path} must be finite and strictly increasing.")


# ----------------------------------------------------------------------
# Movement standard
# ----------------------------------------------------------------------
ANY = object()   # read by the script, or descriptive text that sets no rule
TOP_CONDITION = re.compile(r"knee_angle_interior_deg\s*>=\s*(\d+(?:\.\d+)?)")

# Every key the script can carry out, with the one value it supports where only one is.
SUPPORTED = {
    "movement": ANY,
    "version": ANY,
    # Depth compares two heights, so it does not depend on the origin or the horizontal axes.
    "coordinate_frame": {"world_origin": "calibration_fiducial", "up_axis": "gravity",
                         "eval_frame": "athlete_referenced"},
    "chain_joints": ANY,
    "keypoints": ANY,                                      # checked in check_standard
    "confidence_aggregation": "min",
    "temporal_smoothing": {"method": "butterworth_zero_phase", "cutoff_frequency_hz": ANY,
                           "order": ANY},
    "rep_segmentation": {"signal": "knee_angle_interior_deg"},
    "states": {
        "top": {"condition": TOP_CONDITION, "min_frames": ANY, "hysteresis_deg": ANY},
        # proxy_condition is a knee-angle estimate. It is never scored as the depth rule.
        "bottom": {"condition": "hip_crease_y <= knee_top_y", "min_frames": ANY,
                   "proxy_condition": ANY},
    },
    "sequence": ["top", "bottom", "top"],
    "invalid_partial_handling": {"policy": "zero_and_report_uncounted"},
    "uncertainty_to_passfail": {"review_if_within_band": True},
    "kinematic_envelope": {"out_of_plane_velocity_cap": None, "joint_excursion_bounds": None,
                           "out_of_envelope_policy": ANY},   # nothing to apply without a cap
}
OPTIONAL = {"proxy_condition", "kinematic_envelope"}


def unsupported_rules(rules, supported=SUPPORTED, prefix=""):
    """List every rule that is missing, unknown, or set to a value the script cannot run."""
    problems = [f"{prefix}{key} is missing" for key in supported
                if key not in rules and key not in OPTIONAL]
    for key, value in rules.items():
        name = prefix + str(key)
        if key not in supported:
            problems.append(f"{name} is not implemented")
            continue
        want = supported[key]
        if want is ANY:
            continue
        if isinstance(want, dict):
            if isinstance(value, dict):
                problems += unsupported_rules(value, want, name + ".")
            else:
                problems.append(f"{name} is not a set of rules")
        elif isinstance(want, re.Pattern):
            if not want.fullmatch(str(value).strip()):
                problems.append(f"{name}: {value!r} is not implemented")
        elif value != want:
            problems.append(f"{name}: {value!r} is not implemented")
    return problems


def check_standard(std):
    """Refuse a standard with any rule this script cannot carry out."""
    problems = unsupported_rules(std)
    if not std.get("chain_joints"):
        problems.append("chain_joints is empty")
    keypoints = std.get("keypoints") or []
    if sorted(kp.get("name", "") for kp in keypoints) != ["hip_crease", "knee_top"]:
        problems.append("keypoints must be hip_crease and knee_top")
    for kp in keypoints:
        problems += unsupported_rules(kp, {"name": ANY, "definition": ANY, "opencap_marker": ANY,
                                           "confidence_min": ANY}, f"{kp.get('name')}.")
    if problems:
        raise Refusal(f"This script cannot carry out every rule of {standard_ref(std)}:\n  - "
                      + "\n  - ".join(problems))


def standard_ref(std):
    return f"{std.get('movement')}@{std.get('version')}"


# ----------------------------------------------------------------------
# Signal processing
# ----------------------------------------------------------------------
def butter_zero_phase(x, dt, cutoff_hz=6.0, order=4):
    fs = 1.0 / dt
    wn = min(cutoff_hz / (0.5 * fs), 0.99)
    b, a = butter(order, wn, btype="low")
    return filtfilt(b, a, x)


def angular_velocity(angle_rad, time, cutoff_hz, order):
    dt = float(np.mean(np.diff(time)))
    filt = butter_zero_phase(angle_rad, dt, cutoff_hz, order)
    return np.gradient(filt, time)


def contiguous_runs(mask, min_len):
    runs, i, n = [], 0, len(mask)
    while i < n:
        if mask[i]:
            j = i
            while j < n and mask[j]:
                j += 1
            if j - i >= min_len:
                runs.append((i, j - 1))
            i = j
        else:
            i += 1
    return runs


def check_coverage(name, sample_time, windows, frame_dt, max_gap):
    """Refuse unless the samples span every scored window without a long gap.

    Interpolation would otherwise repeat the end values, or draw a line across the gap.
    """
    for start, end in windows:
        ok = len(sample_time) > 1 and (sample_time[0] <= start + frame_dt / 2
                                       and sample_time[-1] >= end - frame_dt / 2)
        if ok:
            steps = np.diff(sample_time)
            inside = (sample_time[:-1] < end) & (sample_time[1:] > start)
            ok = not np.any(steps[inside] > max_gap)
        if not ok:
            raise Refusal(f"{name} does not cover the rep from {start:.3f} to {end:.3f} s "
                          f"without a gap longer than {max_gap:.3f} s.")


# ----------------------------------------------------------------------
# Core computation
# ----------------------------------------------------------------------
def check_chain(std, kin_cols, mom_cols):
    """Refuse unless every chain joint has an angle column and a moment column."""
    missing = [f"{j} (angle)" for j in std["chain_joints"] if j not in kin_cols]
    missing += [f"{j}_moment" for j in std["chain_joints"] if j + "_moment" not in mom_cols]
    if missing:
        raise Refusal(f"{standard_ref(std)} sums every chain joint. Missing columns: "
                      + ", ".join(missing))


def build_chain_series(std, kin, kmom):
    """Return (cpm_t, abs_tau_t) on the kinematics time base."""
    kin_hdr, kin_cols, kin_data = kin
    mom_hdr, mom_cols, mom_data = kmom
    kin_time = kin_data[:, kin_cols.index("time")]
    mom_time = mom_data[:, mom_cols.index("time")]
    kin_in_deg = kin_hdr.get("indegrees", "no").lower() == "yes"

    steps = np.diff(kin_time)
    if np.max(steps) > 1.5 * np.median(steps):
        raise Refusal("The joint-angle file skips frames. The filter needs even spacing.")

    cutoff = float(std["temporal_smoothing"]["cutoff_frequency_hz"])
    order = int(std["temporal_smoothing"]["order"])

    cpm_t = np.zeros_like(kin_time)
    abs_tau_t = np.zeros_like(kin_time)
    for coord in std["chain_joints"]:
        a = kin_data[:, kin_cols.index(coord)]
        m = mom_data[:, mom_cols.index(coord + "_moment")]
        if not (np.all(np.isfinite(a)) and np.all(np.isfinite(m))):
            raise Refusal(f"{coord} has angle or moment values that are not numbers.")
        a = np.deg2rad(a) if kin_in_deg else a
        omega = angular_velocity(a, kin_time, cutoff, order)          # rad/s
        tau = np.interp(kin_time, mom_time, m)                        # N*m
        cpm_t += np.abs(tau * omega)
        abs_tau_t += np.abs(tau)
    return cpm_t, abs_tau_t


def knee_interior_deg(kin):
    kin_hdr, kin_cols, kin_data = kin
    kin_in_deg = kin_hdr.get("indegrees", "no").lower() == "yes"
    series = []
    for c in ("knee_angle_r", "knee_angle_l"):
        if c in kin_cols:
            fx = kin_data[:, kin_cols.index(c)]
            fx = fx if kin_in_deg else np.rad2deg(fx)
            series.append(180.0 - fx)          # interior = 180 - flexion
    if not series:
        raise ValueError("No knee_angle_r/l coordinate found for rep segmentation.")
    return np.mean(series, axis=0)


def rep_windows(std, interior):
    """Return (first, last) frame of each rep: from leaving one lockout to reaching the next.

    Lockout starts once the top condition holds for min_frames, and ends only when the angle
    falls more than hysteresis_deg below the threshold.
    """
    top = std["states"]["top"]
    threshold = float(TOP_CONDITION.fullmatch(top["condition"].strip()).group(1))
    tops = []
    for i, j in contiguous_runs(interior >= threshold - float(top["hysteresis_deg"]), 1):
        locked = contiguous_runs(interior[i:j + 1] >= threshold, int(top["min_frames"]))
        if locked:
            tops.append((i + locked[0][0], j))
    return [(a[1], b[0]) for a, b in zip(tops, tops[1:])]


def depth_markers(std, xyz):
    """Return {side: (hip marker, knee marker)}, never pairing a hip with the other knee."""
    names = {kp["name"]: kp["opencap_marker"] for kp in std["keypoints"]}
    pairs, missing = {}, []
    for side in ("R", "L"):
        found = []
        for keypoint in ("hip_crease", "knee_top"):
            options = [n for n in names[keypoint] if n[0].upper() == side]
            hit = next((n for n in options if n in xyz), None)
            if hit is None:
                missing.append(f"{side} {keypoint} ({' or '.join(options)})")
            found.append(hit)
        pairs[side] = tuple(found)
    if missing:
        raise Refusal("The depth rule needs a hip and a knee marker on each side. Missing: "
                      + ", ".join(missing))
    return pairs


def depth_series(std, kin_time, markers, confidence, windows, max_gap):
    """Return (margin in m, confident mask) on the kinematics time base.

    margin is knee height minus hip height on the shallower side, so depth is margin >= 0.
    A frame is confident when every required marker meets its confidence_min. Without a
    confidence table (None) that rule is not checked, and every frame is used.
    """
    frame_dt = float(np.median(np.diff(kin_time)))
    mtime, xyz = markers
    pairs = depth_markers(std, xyz)
    if confidence is not None:
        _, conf_cols, conf_data = confidence
        conf_time = conf_data[:, conf_cols.index("time")]
        absent = [m for pair in pairs.values() for m in pair if m not in conf_cols]
        if absent:
            raise Refusal("No confidence column for: " + ", ".join(absent))
        check_coverage("The marker-confidence file", conf_time, windows, frame_dt, max_gap)

    floors = {kp["name"]: float(kp["confidence_min"]) for kp in std["keypoints"]}
    margins, confident = [], np.ones(len(kin_time), dtype=bool)
    for hip, knee in pairs.values():
        height = {}
        for name, keypoint in ((hip, "hip_crease"), (knee, "knee_top")):
            y = xyz[name][:, 1]                                       # OpenSim is Y-up
            seen = np.isfinite(y)
            check_coverage(f"Marker {name}", mtime[seen], windows, frame_dt, max_gap)
            height[keypoint] = np.interp(kin_time, mtime[seen], y[seen])
            if confidence is None:
                continue
            c = conf_data[:, conf_cols.index(name)]
            if not np.all((c >= 0) & (c <= 1)):
                raise Refusal(f"Confidence for {name} must be between 0 and 1.")
            confident &= np.interp(kin_time, conf_time, c) >= floors[keypoint]
        margins.append(height["knee_top"] - height["hip_crease"])
    return np.min(margins, axis=0), confident


def judge_depth(std, margin, confident, uncertainty):
    """Judge one rep. Returns (verdict, margin held for min_frames or None, reason or None).

    Only confident frames can prove depth. A rep that fails to prove it is a no-rep only when
    every frame was confident. Reps held for review are not counted (spec 7.3).
    """
    n = int(std["states"]["bottom"]["min_frames"])
    held = None
    if len(margin) >= n:
        usable = np.where(confident, margin, -np.inf)
        best = np.lib.stride_tricks.sliding_window_view(usable, n).min(axis=1).max()
        held = float(best) if np.isfinite(best) else None
    if held is not None and held > uncertainty:
        return "valid", held, None
    if not np.all(confident):
        return "review", held, "held for review: marker confidence is below the standard's minimum"
    if held is not None and held >= -uncertainty:
        return "review", held, "held for review: depth is within its uncertainty"
    return "no_rep", held, "did not reach required depth"


# ----------------------------------------------------------------------
# Uncertainty (PROVISIONAL -- see module docstring)
# ----------------------------------------------------------------------
def provisional_uncertainty_frac(grf_input, band):
    base = {"measured": 0.05, "inferred": 0.12, "modeled": 0.15}.get(grf_input, 0.15)
    band_mult = {"best": 1.0, "better": 1.2, "good": 1.5, "fail": 2.0}.get(band, 1.3)
    return base * band_mult


def q(value, unit, frac):
    return {
        "value": round(float(value), 4),
        "unit": unit,
        "uncertainty": round(abs(float(value)) * frac, 4),
        "uncertainty_kind": "provisional",
    }


# ----------------------------------------------------------------------
# Consent (spec 6a)
# ----------------------------------------------------------------------
def consent_block(consent_recorded, minor):
    """Record only what the operator stated; leave out what is unknown.

    public_leaderboard_optin stays False: opting in is separate from capture consent
    (spec 6a), and this script has no way to record it.
    """
    block = {"public_leaderboard_optin": False}
    if consent_recorded:
        block["recorded_consent"] = True
    if minor is not None:
        block["is_minor"] = minor == "yes"

    unknown = []
    if not consent_recorded:
        whose = "guardian consent" if minor == "yes" else "consent"
        unknown.append(f"{whose} (--consent-recorded)")
    if minor is None:
        unknown.append("minor status (--minor yes|no)")
    if unknown:
        warnings.warn("Not stated, so left out of the result: " + "; ".join(unknown)
                      + ". Spec 6a requires informed consent before recording.")
    return block


# ----------------------------------------------------------------------
# Profile (spec 6)
# ----------------------------------------------------------------------
def sanctioned_gaps(args):
    """What stands between this run and a sanctioned result.

    Marker-based depth and a complete joint chain are already required for every profile.
    """
    gaps = []
    if args.marker_confidence is None:
        gaps.append("marker confidence is not recorded (--marker-confidence)")
    if not args.consent_recorded:
        gaps.append("consent is not stated (--consent-recorded)")
    if args.minor is None:
        gaps.append("minor status is not stated (--minor yes|no)")
    if args.baseline_band is None:
        gaps.append("the baseline band is not stated (--baseline-band)")
    elif args.baseline_band == "fail":
        gaps.append("a 'fail' baseline band is non-conformant (spec 2d)")
    # Remove this line only when provisional_uncertainty_frac is replaced by validated propagation.
    gaps.append("this script's uncertainty is still a placeholder (spec 5a), "
                "so it cannot write a sanctioned result yet")
    return gaps


# ----------------------------------------------------------------------
# Result assembly
# ----------------------------------------------------------------------
# Facts the script cannot know: (option, help). Written only when stated.
STATED_ONLY = [
    ("devices", "Number of capture devices"),
    ("calibration-method", "How the cameras were calibrated"),
    ("fiducial", "Calibration target"),
    ("contact-points", "Where the load couples to the body"),
    ("force-model", "How external and reaction forces are represented"),
    ("force-distribution", "How ground reaction is split between the feet"),
    ("segment-model", "Rigid-body model used for the moments"),
    ("anthropometry", "Source of segment mass, center of mass and inertia"),
]


def stated(**fields):
    return {k: v for k, v in fields.items() if v is not None}


def parse_args():
    ap = argparse.ArgumentParser(description="ChainKinetics reference implementation (v0)")
    ap.add_argument("--kinematics", required=True, help="OpenSim .mot/.sto joint angles")
    ap.add_argument("--kinetics", required=True, help="OpenSim .sto joint moments")
    ap.add_argument("--markers", help="OpenSim .trc marker positions, for the depth rule")
    ap.add_argument("--marker-confidence",
                    help="OpenSim-style .sto with one 0-1 confidence column per marker. "
                         "Without it, a training result is marked as not checked for confidence.")
    ap.add_argument("--depth-uncertainty-m", type=float,
                    help="Half-width of the uncertainty of the hip-to-knee height difference")
    here = Path(__file__).resolve().parent
    ap.add_argument("--standard", default=str(here.parent / "movement-standards" / "back_squat.yaml"))
    ap.add_argument("--mass-kg", type=float, required=True, help="Athlete body mass")
    ap.add_argument("--height-m", type=float)
    ap.add_argument("--consent-recorded", action="store_true",
                    help="Informed consent was obtained before recording (for a minor, the "
                         "guardian's consent). If not given, the result says nothing about consent.")
    ap.add_argument("--minor", choices=["yes", "no"],
                    help="Whether the athlete is a minor. If not given, the result leaves it out.")
    ap.add_argument("--load-kg", type=float, required=True,
                    help="External barbell load, 0 for bodyweight")
    ap.add_argument("--tier", type=int, required=True, choices=[1, 2, 3], help="Capture tier (spec 2)")
    ap.add_argument("--profile", default="training", choices=["training", "sanctioned", "reference"])
    ap.add_argument("--grf-input", required=True, choices=["measured", "inferred", "modeled"],
                    help="How the moments' ground reaction was obtained")
    ap.add_argument("--baseline-band", choices=["best", "better", "good", "fail"])
    ap.add_argument("--out", default="result.json")
    for name, text in STATED_ONLY:
        kind = {"devices": {"type": int},
                "force-distribution": {"choices": ["assumed_symmetric", "inferred_from_com",
                                                   "measured_per_foot"]}}.get(name, {})
        ap.add_argument("--" + name, help=text + ". Left out of the result if not given.", **kind)
    return ap.parse_args()


def check_inputs(args):
    """Refuse numbers that cannot be true, and options given blank, such as an unset "$file"."""
    problems = []
    for name, limit, limit_ok in [("mass_kg", 0, False), ("height_m", 0, False),
                                  ("load_kg", 0, True), ("depth_uncertainty_m", 0, False),
                                  ("devices", 1, True)]:
        value = getattr(args, name)
        if value is None:
            continue
        if not limit <= value < float("inf") or (value == limit and not limit_ok):
            problems.append(f"--{name.replace('_', '-')} is {value}, but it must be "
                            f"{'at least' if limit_ok else 'more than'} {limit} and finite")
    problems += [f"--{name.replace('_', '-')} is blank" for name, value in vars(args).items()
                 if isinstance(value, str) and not value.strip()]
    if problems:
        raise Refusal("These inputs cannot be used:\n  - " + "\n  - ".join(problems))


def run(args):
    check_inputs(args)
    std = yaml.safe_load(Path(args.standard).read_text())
    check_standard(std)
    if args.profile == "sanctioned":
        gaps = sanctioned_gaps(args)
        if gaps:
            raise Refusal("A sanctioned result is not possible:\n  - " + "\n  - ".join(gaps))
    needed = [text for value, text in [
        (args.markers, "marker positions (--markers)"),
        (args.depth_uncertainty_m, "depth uncertainty (--depth-uncertainty-m)")] if value is None]
    if args.marker_confidence is None and args.profile != "training":
        needed.append("marker confidence (--marker-confidence), which only training can go without")
    if needed:
        raise Refusal(f"{standard_ref(std)} cannot be checked without: " + ", ".join(needed))

    kin = load_storage(args.kinematics)
    kmom = load_storage(args.kinetics)
    markers = load_trc(args.markers)
    confidence = load_storage(args.marker_confidence) if args.marker_confidence else None

    check_chain(std, kin[1], kmom[1])
    cpm_t, abs_tau_t = build_chain_series(std, kin, kmom)
    time = kin[2][:, kin[1].index("time")]
    reps = rep_windows(std, knee_interior_deg(kin))
    windows = [(float(time[i0]), float(time[i1])) for i0, i1 in reps]

    # A longer gap than this cannot carry motion up to the standard's own cutoff frequency.
    max_gap = 1 / (2 * float(std["temporal_smoothing"]["cutoff_frequency_hz"]))
    check_coverage("The moment file", kmom[2][:, kmom[1].index("time")], windows,
                   float(np.median(np.diff(time))), max_gap)
    margin, confident = depth_series(std, time, markers, confidence, windows, max_gap)

    frac = provisional_uncertainty_frac(args.grf_input, args.baseline_band)
    mass = args.mass_kg

    efforts, agg_cwm, agg_ctt, agg_peak = [], 0.0, 0.0, 0.0
    for idx, (i0, i1) in enumerate(reps):
        seg_t = time[i0:i1 + 1]
        cwm = float(_trapz(cpm_t[i0:i1 + 1], seg_t))
        ctt = float(_trapz(abs_tau_t[i0:i1 + 1], seg_t))
        cpm_peak = float(np.max(cpm_t[i0:i1 + 1]))
        cpm_mean = float(np.mean(cpm_t[i0:i1 + 1]))
        verdict, held, reason = judge_depth(std, margin[i0:i1 + 1], confident[i0:i1 + 1],
                                            args.depth_uncertainty_m)
        valid = verdict == "valid"
        effort = {
            "index": idx,
            "type": "rep",
            "valid": valid,
            "review_flag": verdict == "review",
            "window": {"t_start": windows[idx][0], "t_end": windows[idx][1]},
            "validity_detail": {
                "measured": {
                    "depth_source": "marker",
                    **({} if held is None else {"depth_margin_m": round(held, 4)}),
                    "depth_uncertainty_m": args.depth_uncertainty_m,
                    **({"marker_confidence": "not_recorded"} if confidence is None else
                       {"all_frames_confident": bool(np.all(confident[i0:i1 + 1]))}),
                },
                "required": {
                    "standard": std["states"]["bottom"]["condition"],
                    "confidence_min": {kp["name"]: kp["confidence_min"]
                                       for kp in std["keypoints"]},
                },
            },
            "metrics": {
                "cpm_peak": q(cpm_peak, "W", frac),
                "cpm_mean": q(cpm_mean, "W", frac),
                "cwm": q(cwm, "J", frac),
                "ctt": q(ctt, "N*m*s", frac),
                "specific_cpm_peak": q(cpm_peak / mass, "W/kg", frac),
                "specific_ctt": q(ctt / mass, "N*m*s/kg", frac),
            },
        }
        if not valid:
            effort["uncounted_reason"] = reason
        else:
            agg_cwm += cwm
            agg_ctt += ctt
            agg_peak = max(agg_peak, cpm_peak)
        efforts.append(effort)

    valid_n = sum(1 for e in efforts if e["valid"])
    review_n = sum(1 for e in efforts if e["review_flag"])
    not_checked = ["keypoints.confidence_min"] if confidence is None else []
    if not_checked:
        warnings.warn("Marker confidence was not recorded, so the standard's confidence rule was "
                      "not checked. The result says so.")
    calibration = stated(method=args.calibration_method, fiducial=args.fiducial,
                         baseline_band=args.baseline_band)
    unstated = [n for n, _ in STATED_ONLY if getattr(args, n.replace("-", "_")) is None]
    if unstated:
        warnings.warn("Not stated, so left out of the result: --" + ", --".join(unstated))

    result = {
        "chainkinetics_version": "0.6",
        "result_schema_version": "0.2",
        "generated_by": {
            "reference_impl": REF_IMPL,
            "version": REF_VERSION,
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "source_files": [p for p in [args.kinematics, args.kinetics, args.markers,
                                         args.marker_confidence] if p],
        },
        "capture": {
            "tier": args.tier,
            **stated(devices=args.devices),
            **({"calibration": calibration} if calibration else {}),
        },
        "athlete": {
            "mass_kg": mass,
            **stated(height_m=args.height_m),
            "consent": consent_block(args.consent_recorded, args.minor),
        },
        "external_load": {
            "type": "barbell" if args.load_kg > 0 else "bodyweight",
            "mass_kg": args.load_kg,
            "load_tracking": "declared mass (not tracked in v0)",
            **stated(contact_points=args.contact_points, force_model=args.force_model),
            **({"force_distribution": {"method": args.force_distribution}}
               if args.force_distribution else {}),
        },
        "dynamics_model": {
            **stated(segment_model=args.segment_model, anthropometric_source=args.anthropometry),
            "filtering_method": "zero-phase Butterworth (filtfilt)",
            "cutoff_frequency_hz": float(std["temporal_smoothing"]["cutoff_frequency_hz"]),
            "differentiation_method": "np.gradient of filtered angle",
            "ground_reaction_input": args.grf_input,
            "uncertainty_method": "PROVISIONAL placeholder keyed to GRF class + band (NOT validated)",
            "chain_joints": std["chain_joints"],
        },
        "movement_standard": {
            "id": std["movement"],
            "version": int(std["version"]),
            "ref": standard_ref(std),
            **({"rules_not_checked": not_checked} if not_checked else {}),
        },
        "profile": args.profile,
        "efforts": efforts,
        "aggregate": {
            "valid_effort_count": valid_n,
            "cwm_total": q(agg_cwm, "J", frac),
            "ctt_total": q(agg_ctt, "N*m*s", frac),
            "cpm_peak": q(agg_peak, "W", frac),
            "specific_cpm_peak": q(agg_peak / mass, "W/kg", frac),
            "specific_ctt_total": q(agg_ctt / mass, "N*m*s/kg", frac),
        },
    }

    Path(args.out).write_text(json.dumps(result, indent=2))

    # Human-readable summary
    print(f"\nChainKinetics result  ({standard_ref(std)}, tier {args.tier}, "
          f"profile {args.profile})")
    print(f"  chain joints used : {', '.join(std['chain_joints'])}")
    print(f"  reps detected     : {len(reps)}   valid: {valid_n}   held for review: {review_n}")
    if not_checked:
        print("  marker confidence : NOT RECORDED -- the standard's confidence rule was not checked")
    print(f"  uncertainty       : +/-{frac*100:.0f}%  (PROVISIONAL -- see docstring)")
    for e in efforts:
        m = e["metrics"]
        tag = "OK" if e["valid"] else "review" if e["review_flag"] else "no-rep"
        print(f"    rep {e['index']:>2} [{tag}]  "
              f"CPM_peak {m['cpm_peak']['value']:8.1f} W   "
              f"CWM {m['cwm']['value']:8.1f} J   "
              f"CTT {m['ctt']['value']:8.1f} N*m*s   "
              f"({m['specific_cpm_peak']['value']:.2f} W/kg)")
    a = result["aggregate"]
    print(f"  TOTAL (valid)     : CWM {a['cwm_total']['value']:.1f} J   "
          f"CTT {a['ctt_total']['value']:.1f} N*m*s   "
          f"peak {a['specific_cpm_peak']['value']:.2f} W/kg")
    print(f"  written to        : {args.out}\n")


def main():
    args = parse_args()
    try:
        run(args)
    except Refusal as e:
        sys.exit(f"Refused: {e}\nNothing was written to {args.out}.")


if __name__ == "__main__":
    main()

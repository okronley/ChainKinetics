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

INPUTS (OpenSim text formats -- no OpenSim install required):
    --kinematics <.mot/.sto>   coordinate angles over time (joint angles)
    --kinetics   <.sto>        joint moments over time (inverse dynamics / muscle-driven)
    --markers    <.trc>        (optional) 3D marker positions, for the depth standard
    --standard   <.yaml>       movement standard (default: ../movement-standards/back_squat.yaml)
    --mass-kg    <float>       athlete body mass, required (for W/kg)
    --consent-recorded         state that informed consent was obtained before recording
    --minor      yes|no        state whether the athlete is a minor

Consent and minor status are written only when stated on the command line; the script
never assumes them (spec 6a).

=======================  HONESTY / PROVISIONAL  =======================
Do NOT ship these numbers to a leaderboard as-is:
  * Uncertainty (spec 5a) here is a PLACEHOLDER keyed to the ground-reaction input
    class and capture band. It is NOT validated error propagation. Replace it with
    real propagation (keypoint confidence + per-keypoint convergence angle +
    GRF-model uncertainty) before any ranking use.
  * The 6 Hz zero-phase Butterworth filter is the provisional normative reference
    filter (spec 2c). Change it and you change the numbers.
  * Depth uses .trc hip/knee marker heights when available; otherwise it falls back
    to a knee-angle proxy and WARNS. The proxy is not the written depth standard.
======================================================================
"""

import argparse
import json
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
REF_VERSION = "0.6.0"

# NumPy 2.0 renamed trapz -> trapezoid; support both.
_trapz = getattr(np, "trapezoid", getattr(np, "trapz", None))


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
    for line in lines[i:]:
        if not line.strip():
            continue
        vals = [float(x) for x in line.split("\t") if x.strip() != ""]
        if len(vals) == len(cols):
            data.append(vals)
    if not data:
        raise ValueError(f"No data rows parsed from {path}")
    return header, cols, np.asarray(data)


def load_trc(path):
    """Parse an OpenSim .trc file. Returns (time ndarray, {marker: (N,3) ndarray})."""
    lines = Path(path).read_text().splitlines()
    marker_line = lines[3].split("\t")
    markers = [m.strip() for m in marker_line[2:] if m.strip() != ""]
    rows = []
    for line in lines[5:]:
        if not line.strip():
            continue
        parts = [p for p in line.split("\t") if p.strip() != ""]
        try:
            rows.append([float(x) for x in parts])
        except ValueError:
            continue
    data = np.asarray(rows)
    time = data[:, 1]
    xyz = {}
    for idx, m in enumerate(markers):
        base = 2 + idx * 3
        if base + 3 <= data.shape[1]:
            xyz[m] = data[:, base:base + 3]
    return time, xyz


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


def longest_run(mask):
    best = cur = 0
    for v in mask:
        cur = cur + 1 if v else 0
        best = max(best, cur)
    return best


# ----------------------------------------------------------------------
# Core computation
# ----------------------------------------------------------------------
def build_chain_series(std, kin, kmom):
    """Return (time, cpm_t, abs_tau_t, used_joints) on the kinematics time base."""
    kin_hdr, kin_cols, kin_data = kin
    mom_hdr, mom_cols, mom_data = kmom
    kin_time = kin_data[:, kin_cols.index("time")]
    mom_time = mom_data[:, mom_cols.index("time")]
    kin_in_deg = kin_hdr.get("indegrees", "no").lower() == "yes"

    cutoff = float(std["temporal_smoothing"]["cutoff_frequency_hz"])
    order = int(std["temporal_smoothing"].get("order", 4))

    cpm_t = np.zeros_like(kin_time)
    abs_tau_t = np.zeros_like(kin_time)
    used = []
    for coord in std["chain_joints"]:
        if coord not in kin_cols:
            continue
        mcol = coord + "_moment"
        if mcol not in mom_cols:
            continue
        a = kin_data[:, kin_cols.index(coord)]
        a = np.deg2rad(a) if kin_in_deg else a
        omega = angular_velocity(a, kin_time, cutoff, order)          # rad/s
        tau = np.interp(kin_time, mom_time, mom_data[:, mom_cols.index(mcol)])  # N*m
        cpm_t += np.abs(tau * omega)
        abs_tau_t += np.abs(tau)
        used.append(coord)
    if not used:
        raise ValueError(
            "No chain joints matched between kinematics and kinetics files. "
            "Check that moment columns are named '<coord>_moment'."
        )
    return kin_time, cpm_t, abs_tau_t, used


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


def depth_valid_mask(std, kin_time, markers, interior):
    """True where depth (hip crease at/below knee top) is satisfied."""
    if markers is not None:
        mtime, xyz = markers
        hip = _first_marker(xyz, std, "hip_crease")
        knee = _first_marker(xyz, std, "knee_top")
        if hip is not None and knee is not None:
            up = 1  # OpenSim Y-up
            hip_y = np.interp(kin_time, mtime, hip[:, up])
            knee_y = np.interp(kin_time, mtime, knee[:, up])
            return hip_y <= knee_y, "marker"
    warnings.warn(
        "No usable hip/knee markers -- falling back to knee-angle depth PROXY "
        "(interior <= 90 deg). This is NOT the written hip-below-knee standard."
    )
    proxy = float(_proxy_threshold(std))
    return interior <= proxy, "proxy"


def _first_marker(xyz, std, keypoint_name):
    for kp in std.get("keypoints", []):
        if kp.get("name") == keypoint_name:
            names = kp.get("opencap_marker", [])
            names = [names] if isinstance(names, str) else names
            for n in names:
                if n in xyz:
                    return xyz[n]
    return None


def _proxy_threshold(std):
    cond = std["states"]["bottom"].get("proxy_condition", "knee_angle_interior_deg <= 90")
    return cond.strip().split("<=")[-1].strip()


def segment_reps(std, time, interior, depth_ok):
    top_thr = float(_num(std["states"]["top"]["condition"], ">="))
    top_min = int(std["states"]["top"].get("min_frames", 1))
    bot_min = int(std["states"]["bottom"].get("min_frames", 1))
    is_top = interior >= top_thr
    top_runs = contiguous_runs(is_top, top_min)

    reps = []
    for k in range(len(top_runs) - 1):
        a_end = top_runs[k][1]
        b_start = top_runs[k + 1][0]
        seg = slice(a_end, b_start + 1)
        reached = longest_run(depth_ok[seg]) >= bot_min
        min_hip_margin = None
        reps.append({
            "i0": a_end,
            "i1": b_start,
            "window": (float(time[a_end]), float(time[b_start])),
            "valid_depth": bool(reached),
        })
    return reps


def _num(expr, op):
    return float(expr.split(op)[-1].strip())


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
# Result assembly
# ----------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser(description="ChainKinetics reference implementation (v0)")
    ap.add_argument("--kinematics", required=True, help="OpenSim .mot/.sto joint angles")
    ap.add_argument("--kinetics", required=True, help="OpenSim .sto joint moments")
    ap.add_argument("--markers", help="OpenSim .trc marker positions (for depth standard)")
    here = Path(__file__).resolve().parent
    ap.add_argument("--standard", default=str(here.parent / "movement-standards" / "back_squat.yaml"))
    ap.add_argument("--mass-kg", type=float, required=True)
    ap.add_argument("--height-m", type=float)
    ap.add_argument("--consent-recorded", action="store_true",
                    help="Informed consent was obtained before recording (for a minor, the "
                         "guardian's consent). If not given, the result says nothing about consent.")
    ap.add_argument("--minor", choices=["yes", "no"],
                    help="Whether the athlete is a minor. If not given, the result leaves it out.")
    ap.add_argument("--load-kg", type=float, default=0.0, help="External barbell load")
    ap.add_argument("--tier", type=int, default=2, choices=[1, 2, 3])
    ap.add_argument("--profile", default="training", choices=["training", "sanctioned", "reference"])
    ap.add_argument("--grf-input", default="modeled", choices=["measured", "inferred", "modeled"])
    ap.add_argument("--baseline-band", choices=["best", "better", "good", "fail"])
    ap.add_argument("--out", default="result.json")
    args = ap.parse_args()

    std = yaml.safe_load(Path(args.standard).read_text())
    kin = load_storage(args.kinematics)
    kmom = load_storage(args.kinetics)
    markers = load_trc(args.markers) if args.markers else None

    time, cpm_t, abs_tau_t, used_joints = build_chain_series(std, kin, kmom)
    interior = knee_interior_deg(kin)
    depth_ok, depth_source = depth_valid_mask(std, time, markers, interior)
    reps = segment_reps(std, time, interior, depth_ok)

    frac = provisional_uncertainty_frac(args.grf_input, args.baseline_band)
    mass = args.mass_kg

    efforts, agg_cwm, agg_ctt, agg_peak = [], 0.0, 0.0, 0.0
    for idx, r in enumerate(reps):
        i0, i1 = r["i0"], r["i1"]
        seg_t = time[i0:i1 + 1]
        cwm = float(_trapz(cpm_t[i0:i1 + 1], seg_t))
        ctt = float(_trapz(abs_tau_t[i0:i1 + 1], seg_t))
        cpm_peak = float(np.max(cpm_t[i0:i1 + 1]))
        cpm_mean = float(np.mean(cpm_t[i0:i1 + 1]))
        valid = r["valid_depth"]
        effort = {
            "index": idx,
            "type": "rep",
            "valid": valid,
            "review_flag": False,
            "window": {"t_start": r["window"][0], "t_end": r["window"][1]},
            "validity_detail": {
                "measured": {"depth_source": depth_source, "reached_depth": valid},
                "required": {"standard": "hip_crease_y <= knee_top_y"},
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
            effort["uncounted_reason"] = "did not reach required depth"
        else:
            agg_cwm += cwm
            agg_ctt += ctt
            agg_peak = max(agg_peak, cpm_peak)
        efforts.append(effort)

    valid_n = sum(1 for e in efforts if e["valid"])

    result = {
        "chainkinetics_version": "0.6",
        "result_schema_version": "0.1",
        "generated_by": {
            "reference_impl": REF_IMPL,
            "version": REF_VERSION,
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "source_files": [p for p in [args.kinematics, args.kinetics, args.markers] if p],
        },
        "capture": {
            "tier": args.tier,
            "devices": 2 if args.tier >= 2 else 1,
            "calibration": {
                "method": "extrinsic via shared fiducial (spec 2d)",
                "fiducial": "checkerboard/ChArUco",
                **({"baseline_band": args.baseline_band} if args.baseline_band else {}),
            },
        },
        "athlete": {
            "mass_kg": mass,
            **({"height_m": args.height_m} if args.height_m else {}),
            "consent": consent_block(args.consent_recorded, args.minor),
        },
        "external_load": {
            "type": "barbell" if args.load_kg > 0 else "bodyweight",
            "mass_kg": args.load_kg,
            "contact_points": "hands on bar; feet on floor",
            "load_tracking": "declared mass (not tracked in v0)",
            "force_model": "OpenSim inverse dynamics; GRF from muscle-driven simulation",
            "force_distribution": {
                "method": "assumed_symmetric",
                "notes": "v0 assumes bilateral symmetry; inflates per-limb uncertainty (spec 2b).",
            },
            "assumptions": "rigid-body segments; anthropometric-scaled inertia",
        },
        "dynamics_model": {
            "segment_model": "OpenSim (Lai model, per OpenCap)",
            "anthropometric_source": "OpenCap scaling from height/mass",
            "filtering_method": "zero-phase Butterworth (filtfilt)",
            "cutoff_frequency_hz": float(std["temporal_smoothing"]["cutoff_frequency_hz"]),
            "differentiation_method": "np.gradient of filtered angle",
            "ground_reaction_input": args.grf_input,
            "uncertainty_method": "PROVISIONAL placeholder keyed to GRF class + band (NOT validated)",
            "chain_joints": used_joints,
        },
        "movement_standard": {
            "id": std["movement"],
            "version": int(std["version"]),
            "ref": f"{std['movement']}@{std['version']}",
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
    print(f"\nChainKinetics result  ({std['movement']}@{std['version']}, tier {args.tier}, "
          f"profile {args.profile})")
    print(f"  chain joints used : {', '.join(used_joints)}")
    print(f"  depth source      : {depth_source}"
          + ("  [PROXY -- not the written standard]" if depth_source == "proxy" else ""))
    print(f"  reps detected     : {len(reps)}   valid: {valid_n}")
    print(f"  uncertainty       : +/-{frac*100:.0f}%  (PROVISIONAL -- see docstring)")
    for e in efforts:
        m = e["metrics"]
        tag = "OK " if e["valid"] else "no-rep"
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


if __name__ == "__main__":
    main()

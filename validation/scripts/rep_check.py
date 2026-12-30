# SPDX-License-Identifier: Apache-2.0
"""Run only the kinematics half of chainkinetics_ref.py (rep segmentation + knee-angle depth proxy)
on a real OpenCap .mot. No joint moments exist in this file, so CPM/CWM/CTT are NOT computed."""
import sys, importlib.util
from pathlib import Path
import numpy as np, yaml, types
# scipy is not installed here; rep segmentation never filters, so stub scipy.signal so the module imports.
_sig = types.ModuleType("scipy.signal")
def _na(*a, **k): raise RuntimeError("scipy not installed; filtering not used in this check")
_sig.butter = _sig.filtfilt = _na
sys.modules.setdefault("scipy", types.ModuleType("scipy")); sys.modules["scipy.signal"] = _sig
root = Path(__file__).resolve().parents[2]
ref = root / "reference-impl" / "chainkinetics_ref.py"
spec = importlib.util.spec_from_file_location("ckref", ref); ck = importlib.util.module_from_spec(spec); spec.loader.exec_module(ck)
std = yaml.safe_load((root / "movement-standards" / "back_squat.yaml").read_text())
kin = ck.load_storage(sys.argv[1])
hdr, cols, data = kin
t = data[:, cols.index("time")]
interior = ck.knee_interior_deg(kin)
print(f"frames {len(t)}, {t[0]:.2f}-{t[-1]:.2f}s, dt {np.mean(np.diff(t)):.4f}s")
print(f"interior knee angle: min {interior.min():.1f}  max {interior.max():.1f}  (lockout thr 165)")
for c in ("knee_angle_r","knee_angle_l","hip_flexion_r","ankle_angle_r"):
    x = data[:, cols.index(c)]; print(f"  {c}: {x.min():.1f}..{x.max():.1f} deg")
# Knee-angle depth estimate only: this file has no markers, so the written depth rule cannot run.
bottom = std["states"]["bottom"]
proxy_max = float(bottom["proxy_condition"].split("<=")[-1])
reps = ck.rep_windows(std, interior)
print(f"depth source proxy (<= {proxy_max:g} deg, not the written standard); reps detected {len(reps)}")
for i0, i1 in reps:
    ok = ck.contiguous_runs(interior[i0:i1 + 1] <= proxy_max, bottom["min_frames"])
    print("  rep", (float(t[i0]), float(t[i1])), "proxy depth" if ok else "NO-REP")
# local minima of interior angle = squat bottoms
def find_peaks(x, prominence):
    out=[]
    for i in range(1,len(x)-1):
        if x[i]>=x[i-1] and x[i]>x[i+1]:
            l=x[:i].min() if i else x[i]; r=x[i+1:].min()
            # prominence relative to the higher of the two side minima up to the next higher point
            li=i
            while li>0 and x[li-1]<=x[i]: li-=1
            ri=i
            while ri<len(x)-1 and x[ri+1]<=x[i]: ri+=1
            if x[i]-max(x[li:i+1].min(), x[i:ri+1].min())>=prominence: out.append(i)
    return out,None
pk,_ = find_peaks(-interior, prominence=20)
print("squat bottoms (interior deg at t):", [(round(t[i],2), round(interior[i],1)) for i in pk])
tops,_ = find_peaks(interior, prominence=20)
print("tops between reps:", [(round(t[i],2), round(interior[i],1)) for i in tops])

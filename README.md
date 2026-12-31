# ChainKinetics

An open standard for reporting full-chain mechanical output in SI units, aimed at resistance training measured with markerless 3D pose capture.

| Quantity | Meaning | Unit |
| --- | --- | --- |
| CPM, Chain Power Magnitude | sum over joints of \|torque x angular velocity\| | W |
| CWM, Chain Work Magnitude | CPM integrated over a valid effort | J |
| CTT, Chain Torque-Time | sum over joints of \|torque\| integrated over time | N·m·s |

## Status

Draft. The reference implementation reports placeholder uncertainty, not validated error propagation, so do not use its numbers for ranking. For the same reason it cannot write a `sanctioned` result yet. The full specification text is not in this repository yet. ChainKinetics is a draft mechanical measurement standard, not a medical device, clinical assessment, or injury-prevention tool.

Open objections, and what would settle each, are in `OBJECTIONS.md`. Read that file before changing the schema, a movement standard, or the reference implementation.

## Contents

- `schema/result.schema.json`: format of a ChainKinetics result
- `movement-standards/back_squat.yaml`: back squat rules
- `movement-standards/wall_ball.yaml`: wall ball rules, a draft that has not been validated. The reference implementation refuses it, because it does not read the ball-contact or target-hit rules yet.
- `reference-impl/`: Python reference implementation
- `validation/`: manual checks for scoring and rep detection, plus one OpenCap example recording
- [Review findings](FINDINGS.md) document scoring problems, design questions and checks you can rerun. Cite the finding ID in follow-up PRs.
- [OBJECTIONS.md](OBJECTIONS.md) lists open objections. Read before changing the schema, a movement standard, or the reference implementation.

## Run it

```sh
python3 -m pip install -r reference-impl/requirements.txt
python3 reference-impl/chainkinetics_ref.py \
  --kinematics angles.mot --kinetics moments.sto \
  --markers markers.trc --depth-uncertainty-m 0.02 \
  --mass-kg 80 --load-kg 60 --tier 2 --grf-input modeled --out result.json
```

The values above are examples, not recommendations.

- `--marker-confidence`: how sure the capture was of each marker, from 0 to 1. It is an OpenSim `.sto` table with a `time` column and one column per hip and knee marker, named as in the `.trc` file. The squat standard needs at least 0.80. A `.trc` file has no place for confidence, so an OpenCap export doesn't have it. A training result can go without: it then lists `keypoints.confidence_min` under `movement_standard.rules_not_checked`, and each rep says `"marker_confidence": "not_recorded"`. Every other profile needs it.
- `--depth-uncertainty-m`: how far off the hip-to-knee height difference could be, in meters. A rep closer to the depth line than this is held for review and not counted.
- `--grf-input`: whether the ground reaction behind the moments was `measured`, `inferred` or `modeled`.

### When it refuses

A result names a standard only when every rule of that standard was run, apart from marker confidence in training as described above. Otherwise the script says what is wrong and writes nothing. It refuses when:

- a number cannot be true, such as a negative load, or an option is given blank. A load of 0 is a bodyweight squat.
- a joint of the standard has no angle or no moment column
- the standard has a rule the script does not carry out, as `wall_ball.yaml` does
- markers or depth uncertainty are missing, or marker confidence is missing outside training. A knee angle is never used in place of the depth rule.
- a hip or knee marker is missing on either side. Each hip is compared with the knee on its own side, and the shallower side decides. The standard does not say how to combine the sides, so this is the script's own cautious reading.
- a confidence file is given but lacks a marker or has values outside 0 to 1
- the moments, markers or confidence do not cover a whole rep, or skip more than 0.083 s inside it (half a cycle at the standard's 6 Hz cutoff)
- `--profile sanctioned` is asked for

### What it leaves out

The script never assumes consent or age. Add these when they are true for the athlete:

- `--consent-recorded`: informed consent was obtained before recording. For a minor, this means the guardian's consent.
- `--minor yes` or `--minor no`: whether the athlete is a minor.

The same goes for the capture and the models. Add what you know: `--devices`, `--calibration-method`, `--fiducial`, `--baseline-band`, `--contact-points`, `--force-model`, `--force-distribution`, `--segment-model`, `--anthropometry`, `--height-m`.

Anything you don't state is left out of the result, with a warning. The result always says the athlete has not opted in to a public leaderboard.

### Checks

To run the tests, which use synthetic squats:

```sh
python3 -m pip install -r reference-impl/requirements.txt 'jsonschema>=4'
python3 reference-impl/test_chainkinetics_ref.py
```

To check rep detection on the included recording, which has joint angles only:

```sh
python3 validation/scripts/rep_check.py validation/data/opencap-processing-example/squats1_videoAndMocap.mot
```

## Licensing

- Standard text, schema and movement standards: CC0 1.0 (`LICENSES/CC0-1.0.txt`)
- Code: Apache 2.0 (`LICENSE`)
- OpenCap example recording: Apache 2.0, from stanfordnmbl/opencap-processing. See the notice and license beside the file.

## Contributing, naming and security

- Contributing, license split and DCO sign-off: [CONTRIBUTING.md](CONTRIBUTING.md) and [AGENTS.md](AGENTS.md)
- Naming, conformance and third-party marks: [TRADEMARKS.md](TRADEMARKS.md)
- Security and athlete-privacy reporting: [SECURITY.md](SECURITY.md)

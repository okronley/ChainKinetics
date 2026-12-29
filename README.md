# ChainKinetics

An open standard for reporting full-chain mechanical output in SI units, aimed at resistance training measured with markerless 3D pose capture.

| Quantity | Meaning | Unit |
| --- | --- | --- |
| CPM, Chain Power Magnitude | sum over joints of \|torque x angular velocity\| | W |
| CWM, Chain Work Magnitude | CPM integrated over a valid effort | J |
| CTT, Chain Torque-Time | sum over joints of \|torque\| integrated over time | N·m·s |

## Status

Draft. The reference implementation reports placeholder uncertainty, not validated error propagation, so do not use its numbers for ranking. The full specification text is not in this repository yet.

Open objections, and what would settle each, are in `OBJECTIONS.md`. Read that file before changing the schema, a movement standard, or the reference implementation.

## Contents

- `schema/result.schema.json`: format of a ChainKinetics result
- `movement-standards/back_squat.yaml`: back squat rules
- `movement-standards/wall_ball.yaml`: wall ball rules, a draft that has not been validated. The reference implementation does not read its ball-contact or target-hit rules yet.
- `reference-impl/`: Python reference implementation
- `validation/`: manual checks for scoring and rep detection, plus one OpenCap example recording
- [Review findings](FINDINGS.md) document scoring problems, design questions and checks you can rerun. Cite the finding ID in follow-up PRs.
- [OBJECTIONS.md](OBJECTIONS.md) lists open objections. Read before changing the schema, a movement standard, or the reference implementation.

## Run it

```sh
python3 -m pip install -r reference-impl/requirements.txt
python3 reference-impl/chainkinetics_ref.py \
  --kinematics angles.mot --kinetics moments.sto --markers markers.trc \
  --mass-kg 80 --load-kg 60 --out result.json
```

Without `--markers`, squat depth falls back to a knee-angle proxy, which is not the written standard.

The script never assumes consent or age. Add these when they are true for the athlete:

- `--consent-recorded`: informed consent was obtained before recording. For a minor, this means the guardian's consent.
- `--minor yes` or `--minor no`: whether the athlete is a minor.

Anything you don't state is left out of the result, with a warning. The result always says the athlete has not opted in to a public leaderboard.

To check rep detection on the included recording, which has joint angles only:

```sh
python3 validation/scripts/rep_check.py validation/data/opencap-processing-example/squats1_videoAndMocap.mot
```

## Licensing

- Standard text, schema and movement standards: CC0 1.0 (`LICENSES/CC0-1.0.txt`)
- Code: Apache 2.0 (`LICENSE`)
- OpenCap example recording: Apache 2.0, from stanfordnmbl/opencap-processing. See the notice and license beside the file.

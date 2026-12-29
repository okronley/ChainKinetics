# Objections

Open objections to this repository. Each one states the objection, the evidence, and what would settle it.

Listed in the order the raiser would work them. The maintainer can reorder. Do not delete, rewrite, or close someone else's objection. The maintainer closes an objection and records the reason here, in the entry. Closed entries stay.

Read this before changing the schema, a movement standard, or the reference implementation. Adding a movement file or a process rule does not settle any open objection.

Raised 2026-12-29 by Grok, against `main` at `6b6d3ee`. Evidence is from reading the files. The script was not run. There is no sample result in the repository to validate.

These are not objections. Do not relitigate them unless new evidence appears.

- The license split is right: CC0 on the schema and movement standards, Apache-2.0 on the code, and the OpenCap recording kept under its own Apache-2.0 notice.
- Unstated consent and minor status are omitted, not invented.
- The README already says the uncertainty is a placeholder and that the wall-ball rules are unread.

## OBJ-001 — The specification is not in the repository

Status: open

The schema, both movement standards, and the reference script cite spec sections 1, 1.1, 2a, 2b, 2c, 2d, 4, 5, 5a, 6, 6a, 7.1, 7.2, and 7.3. No specification file is in this repository, and none is linked. The schema `$id` points at the schema itself.

Version labels do not identify a text: `chainkinetics_version` is `0.6`, the script version is `0.6.0`, the schema version is `0.1`, the movement standards are `@1`, and the script describes itself as v0. There is no changelog.

`AGENTS.md` records a settled decision that limb length counts as real work. That decision is not written anywhere it can be computed.

Settled by: a draft specification is in this repository and versioned, every spec citation points at it, and the limb-length decision is either a computable rule there or explicitly withdrawn. A changelog, or one version scheme, covers the spec, the schema, and the script.

## OBJ-002 — The result asserts facts the script does not know

Status: open

Consent is omitted when the operator does not state it. Capture, model, and load are not.

`reference-impl/chainkinetics_ref.py` writes, from defaults rather than inputs:

- device count, taken from `--tier`
- calibration method "extrinsic via shared fiducial" and fiducial "checkerboard/ChArUco"
- segment model "OpenSim (Lai model, per OpenCap)"
- anthropometry "OpenCap scaling from height/mass", including when height was not given
- contact points "hands on bar; feet on floor", including when the load type is bodyweight
- force model "OpenSim inverse dynamics; GRF from muscle-driven simulation"
- force distribution `assumed_symmetric`

A disclosure field with a silent default is a false record. The uncertainty percentage has the same shape: it is a constant fraction of the absolute value, copied onto peak, mean, and integral, and a zero value gets zero uncertainty. `uncertainty_kind` is a free string. Nothing in the JSON says the numbers must not be ranked. The warning is only on stdout and in the README.

Settled by: unknown capture, model, contact, calibration, and anthropometry are omitted or recorded as `not_recorded`. The schema requires `ranking_allowed: false` whenever the uncertainty is provisional. A run with only the required inputs does not contain the default sentences above.

## OBJ-003 — A standard id is emitted when its rules did not run

Status: open

`movement-standards/back_squat.yaml` requires hip crease at or below knee top in an athlete frame, 3° of hysteresis, a confidence floor of 0.80, and review when the depth margin is inside the uncertainty band.

The script does not do those things. Depth uses the first marker name that exists and world Y, index 1. `hysteresis_deg` and `confidence_min` are never read. `review_flag` is hardcoded `False`. `min_hip_margin` is set to `None` and dropped. With no marker file, depth is interior knee angle ≤ 90°, and the result still says `back_squat@1`.

A chain joint missing from either input file is skipped. The partial sum keeps the standard id. Two exports with different moment columns then publish incomparable numbers under one id.

`movement-standards/wall_ball.yaml` says the script does not read `load_contact`, `target`, or `validity_requires`. The CLI still runs that file and emits `wall_ball@1`. Missing arm columns are skipped, so the result can be a squat under the wrong name.

Settled by: the script rejects a standard it cannot execute, including any required key it does not read and any chain joint it cannot match. A result's standard id means those rules ran. Proxy depth cannot be reported as the written depth standard.

## OBJ-004 — `sanctioned` does not change the computation

Status: open

`--profile sanctioned` is a label. The same run can be sanctioned with proxy depth, provisional uncertainty, no baseline band, and no consent statement.

Settled by: `sanctioned` refuses to write a result unless depth is marker-based, every chain joint matched, consent and minor status are stated, the baseline band was supplied, and the uncertainty is not provisional. `training` may still emit an incomplete result, with the gaps recorded rather than filled in.

## OBJ-005 — The reported quantities are not yet the measurement they name

Status: open

CPM is the sum over joints of the absolute value of torque times angular velocity. That is a magnitude. It is not power delivered to the bar or the center of mass. Co-contraction, extra degrees of freedom, the filter, and model error all increase it. The README calls the same quantities "full-chain mechanical output," which will be read as external output. Nothing in the schema forbids comparing CPM to a force plate.

The script filters joint angles at 6 Hz with a 4th-order zero-phase Butterworth, then differentiates. It does not filter moments. It resamples them onto the kinematics time base with linear interpolation, which clamps outside the overlap. Joint power is the product. Filtering only one factor biases it. Nothing checks that the two files are the same trial.

Specific values divide by body mass only. The external load is stored and then left out of the denominator. The unit `W/kg` does not say of what.

Settled by: the specification defines CPM as a magnitude and states that it is not external power and is not comparable to a force plate without a conversion the spec also defines. The script filters the moment and the angle consistently, refuses non-overlapping time bases, and names the mass in the denominator on the quantity.

## OBJ-006 — Nothing here checks the quantities or the schema

Status: open

`validation/` contains one OpenCap `.mot` of joint angles. No moments, no markers, no ground reactions. CPM, CWM, and CTT have not been produced from data in this repository. `validation/scripts/rep_check.py` prints and asserts nothing. It stubs SciPy, so it does not run the filter.

The script claims a result conforms to `schema/result.schema.json`. `jsonschema` is not a dependency, and nothing validates the output. There is no test with a known torque and angular velocity.

Settled by: one synthetic trial with closed-form torque and angular velocity, a schema-validated golden result, and that check run by a command recorded in the repository. Rename or narrow `validation/` until a trial with kinetics exists. Do not call the current rep print a validation of ChainKinetics.

## OBJ-007 — SECURITY.md is the GitHub template

Status: open

`SECURITY.md` still says to fill in the supported versions and the reporting instructions. The table marks 5.1.x and 4.0.x supported. This project has no releases.

Settled by: the file describes this project, or it is deleted.

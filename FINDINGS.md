# Review findings

[PR #5](https://github.com/okronley/ChainKinetics/pull/5) changed the scorer. On [`7b099e7`][recheck] it refused all five previously unsupported scoring cases (CK-001 through CK-005). **Start with CK-006, CK-011 and CK-012** for the remaining mismatches between the scorer and schema.

CK-001 through CK-010 preserve the original review of [`6b6d3ee`][revision]. The last column summarizes the rerun. Each update names the revision checked. [OBJECTIONS.md](OBJECTIONS.md) records the status of each objection and the maintainer’s decisions.

CK-013 through CK-015 were added against [`243a32a`][head]. They were judged from the files named in each entry. Nothing in them was run.

| ID | Related objection | Finding or question | Observed at `7b099e7` |
| --- | --- | --- | --- |
| [CK-001](#ck-001) | [OBJ-003][obj3] | A single joint counted as a full squat chain | Refused partial chain |
| [CK-002](#ck-002) | [OBJ-005][obj5] | Scoring accepted recordings with no overlap | Refused disjoint times |
| [CK-003](#ck-003) | [OBJ-003][obj3] | Depth paired a right hip with a left knee | Refused incomplete pairs |
| [CK-004](#ck-004) | [OBJ-003][obj3], [OBJ-004][obj4] | A knee-angle estimate passed as a sanctioned squat | Refused sanctioned scoring |
| [CK-005](#ck-005) | [OBJ-003][obj3] | A wall ball counted without a recorded hit | Refused wall balls |
| [CK-006](#ck-006) | [OBJ-006][obj6] | The schema accepts incorrect units and empty results | All three still accepted |
| [CK-007](#ck-007) | [OBJ-002][obj2] | The default force model contradicted the declared source | Unstated model omitted |
| [CK-008](#ck-008) | [OBJ-005][obj5] | How should readers interpret power and work magnitudes? | Worked example |
| [CK-009](#ck-009) | — | Where should the work integral start and end? | Window changed |
| [CK-010](#ck-010) | — | Should mean power equal work divided by duration? | Values still differ |
| [CK-011](#ck-011) | [OBJ-006][obj6] | A negative load produces a bodyweight result | Fails schema 0.2 |
| [CK-012](#ck-012) | [OBJ-003][obj3] | An empty confidence path allows a reference score | Fails schema 0.2 |
| [CK-013](#ck-013) | — | The objections file still describes the scorer from before #5 | Not updated at `243a32a` |
| [CK-014](#ck-014) | [OBJ-003][obj3] | OpenCap does not export the confidence the standard requires | No confidence in the IK path |
| [CK-015](#ck-015) | [OBJ-003][obj3] | IK weights do not protect the two markers the depth rule reads | Weight budget counted |

[Reproduce the checks](#reproduce-the-checks) · [Update the log](#update-the-log)

## Scoring

### CK-001

**Ran** — The synthetic squat scored 146.58 J with all [six coordinates][coordinates]. Keeping only the right knee moment reduced it to 36.64 J. Both runs reported one valid `back_squat@1` rep.

**Judged** — The [scoring loop][chain] skips missing angle or moment columns. Partial totals can look comparable to complete totals.

**Proposed check** — Remove each required column in turn. The result should identify what's missing and exclude the incomplete effort from standard totals. The complete control should still score.

**Ran at `7b099e7`** — With only the right knee moment, the scorer listed the five missing columns and wrote no result. The complete control scored 144.7785 J.

### CK-002

**Ran** — Shifting the entire moment recording 100 seconds later left the score at 146.58 J. The records had no overlap.

**Judged** — [Moment interpolation][chain] and [marker interpolation][depth] extend endpoint values outside the recording.

**Proposed check** — Require finite, increasing timestamps and coverage of each scored window. Check disjoint recordings, missing endpoints and gaps within an effort. Report the unsupported interval.

**Ran at `7b099e7`** — The 100 s shift caused a refusal for missing coverage of the 0.50–2.02 s window. No result was written.

### CK-003

**Ran** — The left hip stayed at least 3 cm above the left knee. Adding only a right hip marker changed the same left-side recording from a no-rep to a pass.

**Judged** — The [lookup][depth] selects the hip and knee independently. The [squat standard][landmarks] also describes a knee center while listing a lateral marker.

**Proposed check** — An unmatched marker must never turn a failed attempt into a pass. Define the landmark and how to combine complete left and right pairs.

**Ran at `7b099e7`** — Both the left-only case and the added right hip case were refused. Each side now needs its own hip and knee markers.

### CK-004

**Ran** — With no markers, `--profile sanctioned` returned `valid=true` and `review_flag=false` using the 90° knee-angle proxy.

**Judged** — The [scorer][validity] uses the depth result alone and always sets the review flag to false. The [squat rules][review] call for review near the depth threshold.

**Proposed check** — Separate training estimates, missing evidence and measured failures in the export. Withhold sanctioned totals when depth or the required uncertainty review cannot be verified.

**Ran at `7b099e7`** — Without markers, the scorer refused both profiles. The training message identified missing marker positions. The sanctioned message listed provisional uncertainty among the reasons.

### CK-005

**Ran** — With all ten moments and paired markers, `wall_ball@1` reported a valid rep with no target input.

**Judged** — [PR #1][initial] documented the missing ball-contact and target logic. The [movement file][wall] requires a hit, yet the [scorer][validity] counts depth alone.

**Proposed check** — Disable wall-ball scoring until the scorer can evaluate the contact and hit rules. Test a missing signal, a confirmed miss, a hit outside the window and a confirmed hit inside it.

**Ran at `7b099e7`** — The scorer refused the standard and named the unsupported contact, target and validity rules. This prevents a false pass. It leaves hit detection untested.

## Result format

### CK-006

**Ran** — The Draft 2020-12 schema accepted three separate changes to an otherwise valid result. In one, work was expressed in watts. In the others, a valid effort had empty `metrics` or the session had an empty `aggregate`.

**Judged** — The [unit][quantity] accepts any string. The [metrics and aggregate objects][metrics] require no individual quantities.

**Proposed check** — Require the correct unit for each metric and the core fields for scored efforts and totals. Reject each of the three changes while accepting the original. Check the count and sums against eligible efforts in code.

**Ran at `7b099e7`** — Schema 0.2 still accepted all three changes. The original control passed validation too.

### CK-007

**Ran** — With `--grf-input measured`, the result said both `measured` and `GRF from muscle-driven simulation`.

**Judged** — The [result writer][metadata] also assumes device, calibration and contact details and copies local paths that could identify an athlete. `--load-kg` records the load. The input moments must already reflect it.

**Proposed check** — Compare exports for each force source. They should agree across fields, label assumptions, omit unknown optional details and use anonymous input identifiers.

**Ran at `7b099e7`** — The result kept `measured` and omitted the unstated force model. **Judged** — [Source paths][paths] are still copied into the result. Check for identifying details before sharing an export.

## Questions for the specification

### CK-008

**Judged** — [CPM][chain] sums the magnitudes of the individual coordinate powers. A hip generating 100 W and a knee absorbing 100 W contribute 200 W to CPM. Their signed sum is zero. CWM integrates that magnitude over the effort.

**Proposed decision** — Publish this example with the included coordinates and distinguish these quantities from net power, work on the bar and metabolic energy.

### CK-009

**Ran** — The synthetic rep scored from 0.48 to 2.02 s. Its unfiltered work magnitude was 146.62 J inside the window and 167.55 J over the whole motion. The 12.5% outside the window applies only to this example.

**Judged** — [Segmentation][window] uses the last sample of the first lockout and the first sample of the next lockout.

**Proposed decision** — Specify whether the 165° threshold also sets the integration boundaries or only verifies lockout. Publish expected start and end samples for one example.

**Ran at `7b099e7`** — The [lockout rule][lockout] now includes 3° of hysteresis. The window moved to 0.50–2.02 s. Unfiltered work inside it was 144.8156 J of 167.5516 J, leaving 13.6% outside for this motion.

### CK-010

**Ran** — The synthetic rep reported 95.127 W mean power. Work divided by duration gave 95.1803 W.

**Judged** — The [calculation][mean] integrates power with the trapezoidal rule and averages samples with equal weights.

**Proposed decision** — Define the time average as CWM divided by elapsed time. Check that mean power times duration recovers CWM within rounding tolerance, including on unevenly spaced samples.

**Ran at `7b099e7`** — The reported mean was 95.2143 W. Work divided by duration was 95.2490 W.

## Input checks

### CK-011

**Ran at `7b099e7`** — With `--load-kg -1`, the scorer exited successfully, counted one rep and recorded `bodyweight` with a mass of −1 kg. The [schema][mass] requires a nonnegative load and rejected the file.

**Proposed check** — Reject negative or nonfinite loads before writing a result. Keep zero as a valid bodyweight control.

**Ran at `4860c26`** — Loads of −1, `nan` and `inf` were each refused with no result written. A load of 0 still scored as `bodyweight`. The [input check][inputs] now covers body mass, height, depth uncertainty and device count in the same way. Command: `python3 reference-impl/test_chainkinetics_ref.py InvalidInputs`.

### CK-012

**Ran at `7b099e7`** — For `--profile reference`, omitting `--marker-confidence` caused a refusal. Passing `--marker-confidence ""` instead counted one rep and listed `keypoints.confidence_min` under `rules_not_checked`. The [schema][training] only allows that field in training and rejected the export.

**Judged** — The [argument check][confidence] treats only `None` as missing, but the loader also skips an empty string. A quoted empty shell variable can produce this case.

**Proposed check** — Handle missing and empty confidence paths consistently. A reference run with either input should refuse and write no result.

**Ran at `4860c26`** — `--marker-confidence ""` was refused in the training, reference and sanctioned profiles, with no result written. Omitting the option still refuses a reference run and still marks a training result. The [input check][inputs] refuses any text option given blank. Same command as CK-011.

## Capture and inverse kinematics

### CK-013

**Judged** — At `243a32a`, [OBJECTIONS.md](OBJECTIONS.md) still says the script scores the 90° proxy as `back_squat@1`, never reads `hysteresis_deg` or `confidence_min`, hardcodes `review_flag` false, and treats `sanctioned` as a label. The squat file now says the proxy is never scored. CK-001 through CK-005, CK-011 and CK-012 record refusals after [#5](https://github.com/okronley/ChainKinetics/pull/5) and [#7](https://github.com/okronley/ChainKinetics/pull/7). OBJ-007 still says `SECURITY.md` is the GitHub template after [#8](https://github.com/okronley/ChainKinetics/pull/8) added policy files. The objection text was not updated. An agent that reads only the objections will redo work that already landed, or miss the gap that is actually left.

**Not checked** — The current text of `SECURITY.md` was not compared with the template. No objection was closed. Only the maintainer closes one, and the original paragraph stays.

**Proposed check** — Under each affected objection, append the revision that changed the behavior and either leave it open with the remaining gap or close it with a reason.

### CK-014

**Judged** — [back_squat.yaml](movement-standards/back_squat.yaml) sets `confidence_min: 0.80` on the hip and the knee and aggregates by the minimum. OpenCap's pose step has a per-keypoint confidence. The file passed to inverse kinematics is the augmented `.trc`. A TRC stores positions. [Setup_IK.xml](https://github.com/opencap-org/opencap-core/blob/main/opensimPipeline/IK/Setup_IK.xml) gives every listed marker a constant weight. Nothing in that path scales the weight by confidence. Per CK-012, a reference result needs a separate confidence file, and a training result marks the rule unchecked when that file is omitted.

**Not checked** — No OpenCap session was downloaded, and no video was processed. A confidence sidecar could exist outside `opencap-core`.

**Proposed check** — From one OpenCap session, produce the file that carries a 0–1 confidence for `RHJC_study` and `r_knee_study` at each frame, or record that no such file is produced and that a reference score cannot be claimed from an OpenCap export.

### CK-015

**Judged** — The squat file already names `RHJC_study` and `r_knee_study`, and it already says a knee center would be the midpoint of the lateral and medial markers, which the script does not compute. Inverse kinematics is a separate fit. OpenSim minimizes the sum of `Wᵢ ‖mᵢ − mᵢᵉˣᵖ‖²`, with the XML weight as `Wᵢ` and not squared again, plus coordinate terms ([InverseKinematicsSolver.h](https://github.com/opensim-org/opensim-core/blob/master/OpenSim/Simulation/InverseKinematicsSolver.h)). The default OpenCap setup has no coordinate tasks. `constraint_weight` is `Inf`. `report_marker_locations` is false, so the `.mot` contains no residual.

Weights in that file: calcanei 60×2 = 120, knees 30×4 = 120, ankles 30×4 = 120, forefoot 30×4 = 120, ASIS, PSIS and both hip joint centers 25×6 = 150, upper body 5×11 = 55, thigh and shank clusters 4×12 = 48. The sum is 733. The two hip joint centers are 50 of it. The four pelvis landmarks are 100. One lateral knee is 30, equal to its medial pair and half of one heel. At equal cost the allowed residual scales with `1/√W`, so a thigh-cluster marker may sit about `√(60/4) ≈ 3.9` times farther off than a heel.

`opencap-core` uses this setup unless the model name contains `shoulder`, in which case it uses `Setup_IK_shoulder.xml`. OpenPose and MMPose share it. Depth is then taken again from hip and lateral-knee height. Those two markers can lose the fit, and the depth test still uses them. A NaN in the `.trc` drops that marker for that frame and OpenSim still writes angles. CK-002 records the opposite reaction here: a coverage gap refuses the result.

**Not checked** — `Setup_IK_shoulder.xml` was not opened. No squat was solved, so the size of the miss on a real trial is unknown. The OpenSim version pinned by OpenCap was not checked. The objective was read from the current solver header.

**Proposed check** — On one squat, record the IK marker errors for `RHJC_study`, `r_knee_study` and `r_mknee_study`. Either define depth on the model markers after the solve and keep those errors, or state in the movement file that depth is independent of the IK fit and that a disagreement is accepted.

## Reproduce the checks

Run from the repository root. The [manual review script](validation/scripts/review_check.py) uses temporary synthetic inputs and the real SciPy filter. Compare the printed cases with their IDs. A successful exit means the controls ran, even when an observation reports `schema=False`. CK-008 is a worked example.

```sh
python3 -m pip install -r reference-impl/requirements.txt 'jsonschema>=4'
python3 validation/scripts/review_check.py
python3 reference-impl/test_chainkinetics_ref.py
python3 validation/scripts/rep_check.py validation/data/opencap-processing-example/squats1_videoAndMocap.mot
```

**Ran** — Python 3.12.14, NumPy 2.3.5, SciPy 1.17.0, PyYAML 6.0.3 and jsonschema 4.26.0.

- At [`6b6d3ee`][revision], the original control gave 146.5777 J and 92.4 N·m·s. The [original script][original] preserves the inputs for that version.
- Against [`7b099e7`][recheck], the updated script supplies a load, tier, force source and 0.01 m of depth uncertainty. Both degree and radian controls gave 144.7785 J and 91.2 N·m·s. Six moments of 10 N·m over 1.52 s give exactly that torque-time. Training explicitly marked confidence as unchecked.
- All 30 reference tests passed. These include a known-answer squat and schema checks. The saved reference result requested in [OBJ-006][obj6] is still absent.
- The included OpenCap example had 801 frames and five attempts. None passed the 90° proxy. The deepest interior knee angle was 92.6°.

**Not checked** — The example has no measured joint moments or independent depth labels. Accuracy on athletes and the uncertainty estimates remain unverified. Synthetic controls test software behavior only. CK-013 through CK-015 were not run.

## Update the log

1. Search for the finding before adding one. For a new finding, add a row with the next unused `CK-NNN` ID and a matching heading. Keep the ID stable so PRs can link to it.
2. Follow the [working rules](AGENTS.md). Record the observation, revision, evidence (**Ran**, **Judged** or **Not checked**) and what would settle it. Include the command and result for a run. Link shared checks when possible.
3. In a follow-up PR, cite the ID and append new evidence or disagreement under that heading. Preserve the original objection and the revision it applies to.
4. Link to the verified fix or decision. Only the maintainer closes an objection and records the reason in [OBJECTIONS.md](OBJECTIONS.md). For a question without an objection, link the answer under its finding ID.

[revision]: https://github.com/okronley/ChainKinetics/tree/6b6d3eea0799387d2c7b2e6e7efd7a83b6550313
[initial]: https://github.com/okronley/ChainKinetics/pull/1
[coordinates]: https://github.com/okronley/ChainKinetics/blob/6b6d3eea0799387d2c7b2e6e7efd7a83b6550313/movement-standards/back_squat.yaml#L17-L27
[chain]: https://github.com/okronley/ChainKinetics/blob/6b6d3eea0799387d2c7b2e6e7efd7a83b6550313/reference-impl/chainkinetics_ref.py#L159-L191
[depth]: https://github.com/okronley/ChainKinetics/blob/6b6d3eea0799387d2c7b2e6e7efd7a83b6550313/reference-impl/chainkinetics_ref.py#L208-L235
[landmarks]: https://github.com/okronley/ChainKinetics/blob/6b6d3eea0799387d2c7b2e6e7efd7a83b6550313/movement-standards/back_squat.yaml#L35-L48
[review]: https://github.com/okronley/ChainKinetics/blob/6b6d3eea0799387d2c7b2e6e7efd7a83b6550313/movement-standards/back_squat.yaml#L61-L83
[validity]: https://github.com/okronley/ChainKinetics/blob/6b6d3eea0799387d2c7b2e6e7efd7a83b6550313/reference-impl/chainkinetics_ref.py#L350-L389
[wall]: https://github.com/okronley/ChainKinetics/blob/6b6d3eea0799387d2c7b2e6e7efd7a83b6550313/movement-standards/wall_ball.yaml#L53-L84
[quantity]: https://github.com/okronley/ChainKinetics/blob/6b6d3eea0799387d2c7b2e6e7efd7a83b6550313/schema/result.schema.json#L7-L25
[metrics]: https://github.com/okronley/ChainKinetics/blob/6b6d3eea0799387d2c7b2e6e7efd7a83b6550313/schema/result.schema.json#L197-L223
[metadata]: https://github.com/okronley/ChainKinetics/blob/6b6d3eea0799387d2c7b2e6e7efd7a83b6550313/reference-impl/chainkinetics_ref.py#L391-L435
[window]: https://github.com/okronley/ChainKinetics/blob/6b6d3eea0799387d2c7b2e6e7efd7a83b6550313/reference-impl/chainkinetics_ref.py#L243-L263
[mean]: https://github.com/okronley/ChainKinetics/blob/6b6d3eea0799387d2c7b2e6e7efd7a83b6550313/reference-impl/chainkinetics_ref.py#L354-L360
[obj2]: OBJECTIONS.md#obj-002--the-result-asserts-facts-the-script-does-not-know
[obj3]: OBJECTIONS.md#obj-003--a-standard-id-is-emitted-when-its-rules-did-not-run
[obj4]: OBJECTIONS.md#obj-004--sanctioned-does-not-change-the-computation
[obj5]: OBJECTIONS.md#obj-005--the-reported-quantities-are-not-yet-the-measurement-they-name
[obj6]: OBJECTIONS.md#obj-006--nothing-here-checks-the-quantities-or-the-schema
[recheck]: https://github.com/okronley/ChainKinetics/tree/7b099e7d6d4bff4a0001e82d74574189a86fda3b
[original]: https://github.com/okronley/ChainKinetics/blob/c631bc855c8d43e195cf5029b2553e3e39d49c41/validation/scripts/review_check.py
[paths]: https://github.com/okronley/ChainKinetics/blob/7b099e7d6d4bff4a0001e82d74574189a86fda3b/reference-impl/chainkinetics_ref.py#L645-L651
[lockout]: https://github.com/okronley/ChainKinetics/blob/7b099e7d6d4bff4a0001e82d74574189a86fda3b/reference-impl/chainkinetics_ref.py#L328-L341
[mass]: https://github.com/okronley/ChainKinetics/blob/7b099e7d6d4bff4a0001e82d74574189a86fda3b/schema/result.schema.json#L100-L109
[training]: https://github.com/okronley/ChainKinetics/blob/7b099e7d6d4bff4a0001e82d74574189a86fda3b/schema/result.schema.json#L39-L44
[confidence]: https://github.com/okronley/ChainKinetics/blob/7b099e7d6d4bff4a0001e82d74574189a86fda3b/reference-impl/chainkinetics_ref.py#L553-L566
[inputs]: https://github.com/okronley/ChainKinetics/blob/4860c2667159512ffccd3808ba0dfc18280140a8/reference-impl/chainkinetics_ref.py#L546-L561
[head]: https://github.com/okronley/ChainKinetics/tree/243a32a7c2fbc7c33653ddd05fae54bf4b76bb7c

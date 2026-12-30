# Review findings

Use this log to see what could change a score, what evidence we have and what would settle each question. Start with **CK-001 through CK-003**. All three can change which data the scorer uses for the same squat.

CK-001 through CK-010 come from the Codex review of [`6b6d3ee`][revision]. Source links preserve the evidence at that revision. See [OBJECTIONS.md](OBJECTIONS.md) for the current status of each related objection and the maintainer’s decisions.

| ID | Related objection | Finding or question |
| --- | --- | --- |
| [CK-001](#ck-001) | [OBJ-003][obj3] | A single joint can count as a full squat chain |
| [CK-002](#ck-002) | [OBJ-005][obj5] | The angle and moment recordings can be completely out of sync |
| [CK-003](#ck-003) | [OBJ-003][obj3] | Depth can pair a right hip with a left knee |
| [CK-004](#ck-004) | [OBJ-003][obj3], [OBJ-004][obj4] | A knee-angle estimate can pass as a sanctioned squat |
| [CK-005](#ck-005) | [OBJ-003][obj3] | A wall ball can count without a recorded hit |
| [CK-006](#ck-006) | [OBJ-006][obj6] | The schema accepts incorrect units and empty results |
| [CK-007](#ck-007) | [OBJ-002][obj2] | The result can contradict the declared force source |
| [CK-008](#ck-008) | [OBJ-005][obj5] | How should readers interpret power and work magnitudes? |
| [CK-009](#ck-009) | — | Where should the work integral start and end? |
| [CK-010](#ck-010) | — | Should mean power equal work divided by duration? |

[Reproduce the checks](#reproduce-the-checks) · [Update the log](#update-the-log)

## Scoring

### CK-001

**Ran** — The synthetic squat scored 146.58 J with all [six coordinates][coordinates]. Keeping only the right knee moment reduced it to 36.64 J. Both runs reported one valid `back_squat@1` rep.

**Judged** — The [scoring loop][chain] skips missing angle or moment columns. Partial totals can look comparable to complete totals.

**Proposed check** — Remove each required column in turn. The result should identify what's missing and exclude the incomplete effort from standard totals. The complete control should still score.

### CK-002

**Ran** — Shifting the entire moment recording 100 seconds later left the score at 146.58 J. The records had no overlap.

**Judged** — [Moment interpolation][chain] and [marker interpolation][depth] extend endpoint values outside the recording.

**Proposed check** — Require finite, increasing timestamps and coverage of each scored window. Check disjoint recordings, missing endpoints and gaps within an effort. Report the unsupported interval.

### CK-003

**Ran** — The left hip stayed at least 3 cm above the left knee. Adding only a right hip marker changed the same left-side recording from a no-rep to a pass.

**Judged** — The [lookup][depth] selects the hip and knee independently. The [squat standard][landmarks] also describes a knee center while listing a lateral marker.

**Proposed check** — An unmatched marker must never turn a failed attempt into a pass. Define the landmark and how to combine complete left and right pairs.

### CK-004

**Ran** — With no markers, `--profile sanctioned` returned `valid=true` and `review_flag=false` using the 90° knee-angle proxy.

**Judged** — The [scorer][validity] uses the depth result alone and always sets the review flag to false. The [squat rules][review] call for review near the depth threshold.

**Proposed check** — Separate training estimates, missing evidence and measured failures in the export. Withhold sanctioned totals when depth or the required uncertainty review cannot be verified.

### CK-005

**Ran** — With all ten moments and paired markers, `wall_ball@1` reported a valid rep with no target input.

**Judged** — [PR #1][initial] documented the missing ball-contact and target logic. The [movement file][wall] requires a hit, yet the [scorer][validity] counts depth alone.

**Proposed check** — Disable wall-ball scoring until the scorer can evaluate the contact and hit rules. Test a missing signal, a confirmed miss, a hit outside the window and a confirmed hit inside it.

## Result format

### CK-006

**Ran** — The Draft 2020-12 schema accepted three separate changes to an otherwise valid result. In one, work was expressed in watts. In the others, a valid effort had empty `metrics` or the session had an empty `aggregate`.

**Judged** — The [unit][quantity] accepts any string. The [metrics and aggregate objects][metrics] require no individual quantities.

**Proposed check** — Require the correct unit for each metric and the core fields for scored efforts and totals. Reject each of the three changes while accepting the original. Check the count and sums against eligible efforts in code.

### CK-007

**Ran** — With `--grf-input measured`, the result said both `measured` and `GRF from muscle-driven simulation`.

**Judged** — The [result writer][metadata] also assumes device, calibration and contact details and copies local paths that could identify an athlete. `--load-kg` records the load. The input moments must already reflect it.

**Proposed check** — Compare exports for each force source. They should agree across fields, label assumptions, omit unknown optional details and use anonymous input identifiers.

## Questions for the specification

### CK-008

**Judged** — [CPM][chain] sums the magnitudes of the individual coordinate powers. A hip generating 100 W and a knee absorbing 100 W contribute 200 W to CPM. Their signed sum is zero. CWM integrates that magnitude over the effort.

**Proposed decision** — Publish this example with the included coordinates and distinguish these quantities from net power, work on the bar and metabolic energy.

### CK-009

**Ran** — The synthetic rep scored from 0.48 to 2.02 s. Its unfiltered work magnitude was 146.62 J inside the window and 167.55 J over the whole motion. The 12.5% outside the window applies only to this example.

**Judged** — [Segmentation][window] uses the last sample of the first lockout and the first sample of the next lockout.

**Proposed decision** — Specify whether the 165° threshold also sets the integration boundaries or only verifies lockout. Publish expected start and end samples for one example.

### CK-010

**Ran** — The synthetic rep reported 95.127 W mean power. Work divided by duration gave 95.1803 W.

**Judged** — The [calculation][mean] integrates power with the trapezoidal rule and averages samples with equal weights.

**Proposed decision** — Define the time average as CWM divided by elapsed time. Check that mean power times duration recovers CWM within rounding tolerance, including on unevenly spaced samples.

## Reproduce the checks

Run these commands from the repository root on a branch that includes the [manual review script](validation/scripts/review_check.py). The script uses temporary synthetic inputs and the real SciPy filter. It checks the controls and prints the other observations for manual comparison. It does not provide the saved reference result requested in [OBJ-006][obj6]. Only the review script needs `jsonschema`.

```sh
python3 -m pip install -r reference-impl/requirements.txt 'jsonschema>=4'
python3 validation/scripts/review_check.py
python3 validation/scripts/rep_check.py validation/data/opencap-processing-example/squats1_videoAndMocap.mot
```

**Ran** — The review used Python 3.12.14, NumPy 2.3.5, SciPy 1.17.0, PyYAML 6.0.3 and jsonschema 4.26.0. Compare each numbered line with the entry above. CK-008 is a worked example.

- The synthetic control gave 92.4 N·m·s, matching six moments of 10 N·m over 1.54 s. Filtered CWM was 146.5777 J. Degree and radian inputs gave identical rounded totals.
- The included OpenCap example had 801 frames and five attempts. None passed the 90° proxy. The deepest interior knee angle was 92.6°.

**Not checked** — The example has no measured joint moments or independent depth labels. Accuracy on athletes and the uncertainty estimates remain unverified. Synthetic controls test software behavior only.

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

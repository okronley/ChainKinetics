# Contributing to ChainKinetics

Before making changes, read [README.md](README.md), [AGENTS.md](AGENTS.md), and [OBJECTIONS.md](OBJECTIONS.md).

## Working rules

All contributors—human and AI—follow [AGENTS.md](AGENTS.md):

- Start a new branch from `main` (never push to `main` or another contributor's branch) and open one pull request per task.
- State the purpose of your change in one sentence and record how each check was performed (`Ran`, `Judged`, or `Not checked`).
- Copy the pull request template from [AGENTS.md](AGENTS.md) into every pull request.
- Do not delete, rewrite, or close someone else's objection in [OBJECTIONS.md](OBJECTIONS.md); only the maintainer (`okronley`) closes objections.
- Ask the maintainer before changing settled decisions, licenses, `AGENTS.md`, repository settings, or automated workflows.

## Licensing (inbound = outbound)

ChainKinetics keeps a dual-license split (see [README.md](README.md)):

- **Standard text, schema, and movement standards** (`schema/`, `movement-standards/`, and specification documents): [CC0 1.0 Universal](LICENSES/CC0-1.0.txt).
- **Code** (`reference-impl/`, `validation/scripts/`): [Apache License 2.0](LICENSE).

By submitting a pull request, you agree that your contribution is licensed under the license that applies to the files you add or modify.

## Developer Certificate of Origin (DCO)

By contributing, you certify that you have the right to submit the work under this repository's licenses, as defined in the [Developer Certificate of Origin 1.1](https://developercertificate.org/). Sign off your commits with:

```sh
git commit -s -m "Your commit message"
```

This appends a `Signed-off-by: Your Name <email>` line to each commit.

## AI-assisted contributions

AI tools are welcome under [AGENTS.md](AGENTS.md), provided:

- The pull request names the tool and model under `Written by (tool and model):`.
- A human reviews and takes responsibility for the change before merge.
- No proprietary code, verbatim third-party rulebook prose, or incompatibly licensed material is copied into the repository.

## Datasets and athlete privacy

- Never add passwords, keys, or video or data that could identify an athlete (especially minors). This repository is public.
- Ask the maintainer before adding any dataset. Its license must explicitly allow redistribution (MAMMA output does not qualify), and its upstream license, attribution notice, and source revision must sit beside the data, as in `validation/data/opencap-processing-example/`.

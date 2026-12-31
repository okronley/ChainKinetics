# Security Policy

## Supported versions

ChainKinetics is a pre-release draft with no versioned releases yet. Only the current `main` branch is maintained.

## What to report

Report:

- Security vulnerabilities in the reference implementation (`reference-impl/`), validation scripts, or schema handling (for example, unsafe input parsing or path handling).
- Accidental inclusion of secrets, credentials, or data or video that could identify an athlete (including minors) anywhere in this repository.

For scoring bugs, math questions, or schema gaps that are not security or privacy incidents, open a regular issue or pull request and follow [AGENTS.md](AGENTS.md).

## How to report

Do not post exploit details, secrets, or identifiable athlete data in a public issue or pull request.

- If GitHub Private Vulnerability Reporting is enabled on this repository, use the **Security -> Report a vulnerability** button on GitHub.
- While Private Vulnerability Reporting is not enabled, open a brief public issue asking `@okronley` for a private contact channel without including sensitive details.

## What to expect

This is a small draft open-source project maintained by `@okronley`. Reports are triaged on a best-effort basis with no fixed response SLA. Confirmed security or privacy issues are coordinated for removal or fix before public disclosure where practical.

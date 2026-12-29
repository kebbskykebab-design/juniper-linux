# Instructions for AI agents

Juniper is a Linux distribution using XBPS, targeting repeatable builds,
a Juniper-branded TUI installer and optional source-based packaging.
Preserve its identity and existing architecture. Juniper must remain
**lightweight, customizable and stable**. Keep defaults lean, avoid unnecessary
runtime dependencies and background services, and keep additional functionality
optional. Preserve user configuration and choice. Favor verified reliability,
secure updates and tested recovery over unproven features. Assess resource
use, compatibility and regressions in relevant changes; do not weaken safety
or reproducibility to optimize size.

Before making changes, read the relevant implementation and documentation,
locate the assigned issue and coordinate ownership. Use an independent feature
branch, make only scoped changes, avoid unnecessary dependencies and preserve pinned
sources, hashes and reproducibility. Do not modify production signing keys,
publish releases or install to physical disks without explicit owner approval.

Test the exact change and report changed files, commands, results, potential
regressions and unverified assumptions. Keep handoff notes and avoid overlapping
edits with other agents. For work shared between developers or agents, follow
[the agent continuation workflow](docs/agent-continuation.md) as well as the
[checkpoint and handoff rules](docs/development-handoff.md):
record the exact base/head, tested and untested changes, blockers and next
action; prepare a coherent source-only checkpoint before stopping or when
usage/time is nearly exhausted. Push only to an approved feature branch
with the maintainer’s authorization. A draft PR is not approval to merge.
Do not approve or merge your own changes, push to main, override review,
change repository permissions or authorize architecture changes. Respect
[governance](GOVERNANCE.md) and the maintainer's decisions.
Never disclose private source, credentials or build evidence.

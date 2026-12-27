# Instructions for AI agents

Juniper is a Linux distribution using XBPS, targeting repeatable builds,
a Juniper-branded TUI installer and optional source-based packaging.
Preserve its identity and existing architecture.

Before changes, read the relevant implementation and documentation, locate the
assigned issue and coordinate ownership. Use an independent feature branch,
make only scoped changes, avoid unnecessary dependencies and preserve pinned
sources, hashes and reproducibility. Do not modify production signing keys,
publish releases or install to physical disks without explicit owner approval.

Test the exact change and report changed files, commands, results, potential
regressions and unverified assumptions. Keep handoff notes and avoid overlapping
edits with other agents. Do not approve or merge your own changes, push to main,
override review, change repository permissions or authorize architecture
changes. Respect [governance](GOVERNANCE.md) and the maintainer's decisions.
Never disclose private source, credentials or build evidence.

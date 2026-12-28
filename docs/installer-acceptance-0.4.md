<!-- SPDX-License-Identifier: CC-BY-4.0 -->

Copyright 2026 kebbskykebab-design. Original Juniper documentation is licensed under [Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/). Third-party software, code, assets, names and notices retain their applicable terms.

# Installer acceptance requirements

The installer is under development. Do not treat this source-only snapshot as installable media.

Before a release, validate the exact candidate source and matching optical/USB media in disposable UEFI virtual machines. Check both intended installation profiles, reboot without the media, and verify identity, login, package state, networking and user settings. Check the installed bootloader and kernel/module compatibility.

## Acceptance matrix

For each candidate, record all combinations independently rather than
assuming that a pass on one route covers the others:

| Dimension | Cases |
| --- | --- |
| Installation profile | CLI and Xfce |
| Boot medium | UEFI optical ISO and USB image |
| Installer entry | Menu and console |
| Post-install | Cold boot without media; login, identity, package inventory and bootloader/module checks |
| Lifecycle | Supported signed upgrade baselines, reboot, rollback and USB recovery |

Separate development VM trials have exercised the fresh-installation
matrix and direct upgrades; final candidate acceptance, desktop and
recovery checks still need the exact release artifacts. Evidence must not
be carried over to a rebuild with different bytes.

## Safety and evidence

Disk safety is a release gate. Test cancellation, refusal of mounted or protected targets, and recovery after interruption against disposable disk images containing sentinel data. Compare disk and partition contents before and after refused operations. Never use a real disk or user data for destructive tests without explicit permission and safeguards.

Record reproducible test inputs, hashes, environment and actual results. VM results are not physical-hardware acceptance. A failed, unavailable or skipped test remains unresolved; prior results are historical, not evidence for a new build.

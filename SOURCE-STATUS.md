<!-- SPDX-License-Identifier: CC-BY-4.0 -->

# Juniper Linux: source-development snapshot

This is the reviewed **source-only development snapshot** for Juniper Linux 0.4. It contains Juniper's installer/TUI and build tooling, XBPS recipes and patch sources, filesystem and desktop identity configuration, pinned input metadata, and selected developer tests/guides. Juniper targets x86_64 glibc and UEFI. The installer and optional source-based packaging are still in development.

This is not a release, a signed package feed, a bootable image, or a full independently reproducible distribution. Historical package and QA locks are retained as development evidence, not proof of the new public snapshot's build or security. Some public package recipe metadata/revisions have been updated for license clarity, and the Xfce configuration has been newly implemented. Final artifacts must be built and tested separately. The previous binary packages and their signatures are not included or reclassified.

## Evidence and current development status

As of 28 December 2026, the public repository provides focused synthetic
tests for source tooling, package metadata and installer controls. GitHub
source checks validate this repository's source-only changes; they do not
assemble a signed release image.

Separate development candidates have undergone tests in disposable UEFI
virtual machines, including CLI and Xfce installation, cold boot, and
upgrades. These results apply only to the development artifacts that were
tested.
They are not evidence that the exported source can reproduce those artifacts,
that physical hardware works, or that a production trust anchor is ready.
Private QA logs, archives and build evidence are not redistributed here. The
source-only host release-binding rehearsal and its synthetic policy tests are
available for development; actual guest upgrade application and historical
media evidence remain outside the public source checks.

For current gates and what users can expect from later versions, consult
[release readiness](docs/release-0.4-rc.md) and the [roadmap](ROADMAP.md).

## Start contributing

- Read [license scope and attribution](LICENSING.md) and [file-level license index](LICENSES/path-map.tsv).
- See [source development](docs/public-development.md), [packaging architecture](docs/void-build.md), [installer acceptance targets](docs/installer-acceptance-0.4.md), [reproducibility goals](docs/reproducible-builds.md), [release gates](docs/release-0.4-rc.md) and [optional source workflow](docs/source-packages-0.4.md).
- Use feature branches or forks and pull requests under the project's governance, not direct pushes to main. Do not execute real installer/disk/VM/signing tests on a production host or publish generated credentials/logs.

## What is deliberately not redistributed

- Private Git history, private release transport/archive manifest, obsolete package-repacking scripts, historical QA bindings/logs and exact private CI workflows.
- Binary packages, ISO/USB/disk images, keys, private archives and release evidence.
- Eleven inherited Void filesystem files whose individual redistribution scope remains under review. The [local staging guide](docs/void-base-files-staging.md) documents exact public upstream Git objects and SHA-256 checks to populate a disposable source checkout; it does not authorize redistribution of those files or resolve the package license composition.

The legacy full build/USB/release validation path still depends on withheld inputs and private historical controls, so it is not enabled here. In particular, changing the older USB identity namespace would change deterministic GPT identifiers and requires new reproducibility acceptance. Nothing in this snapshot asserts physical installation, production signing, or final candidate validation. The separate roadmap describes planned 0.5/0.6 features, not available releases.

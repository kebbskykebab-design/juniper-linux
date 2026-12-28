<!-- SPDX-License-Identifier: CC-BY-4.0 -->

Copyright 2026 kebbskykebab-design. Original Juniper documentation is licensed under [Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/). Third-party software, code, assets, names and notices retain their applicable terms.

# Optional source package workflow

Juniper uses XBPS as its package-management foundation. An optional source workflow is being explored alongside binary installation, not as a replacement for it. It should keep source recipes reviewable, pin upstream revisions and checksums, resolve build dependencies in a declared environment, and install packages through the existing XBPS mechanism.

## 0.5 target design

The source workflow is intended to be a primary 0.5 milestone. Evaluate
Void's existing xbps-src approach before creating a new builder. Retain
XBPS as the installation mechanism. Build from pinned recipes and verified
source archives in isolated environments, track build dependencies and
record package hashes and notice metadata. Test offline builds from staged
inputs and reproducibility on independent build environments.

The optional whole-system source-build path is a separate, larger target.
It must not replace the ordinary installer or require users to compile the
system unless they deliberately choose that mode.

| Planned mode | Target behavior |
| --- | --- |
| Binary | Install verified prebuilt XBPS packages. This remains the normal path. |
| Source-only | Build all selected target packages from verified sources; any binary bootstrap tools are confined to the declared build environment, not treated as source-built target packages. |
| Mixed | Explicitly choose a source-built subset, including required source-built dependencies where appropriate; install the rest as verified binary packages. |

These modes are design goals, not available or tested production options.
An installer must show what it will install, verify the chosen closure and
required source/build inputs before target-disk modifications, and fail
closed on missing prerequisites. Never silently substitute binaries for a
package selected for source building.

## Validation

A source-building prototype is not a supported end-user feature. Its scope and limitations should be tested separately before any broader source-based installer mode is advertised. Development on optional source builds must not block security, installer safety, reproducibility or release checks.

Contributors should prefer existing, maintainable upstream packaging mechanisms where practical instead of duplicating package-management functionality. Preserve upstream recipes, authorship, notices and terms.

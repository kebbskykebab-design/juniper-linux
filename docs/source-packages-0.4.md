<!-- SPDX-License-Identifier: CC-BY-4.0 -->

Copyright 2026 kebbskykebab-design. Original Juniper documentation is licensed under [Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/). Third-party software, code, assets, names and notices retain their applicable terms.

# Optional source package workflow

Juniper uses XBPS as its package-management foundation. An optional source workflow is being explored alongside binary installation, not as a replacement for it. It should keep source recipes reviewable, pin upstream revisions and checksums, resolve build dependencies in a declared environment, and install packages through the existing XBPS mechanism.

A source-building prototype is not a supported end-user feature. Its scope and limitations should be tested separately before any broader source-based installer mode is advertised. Development on optional source builds must not block security, installer safety, reproducibility or release checks.

Contributors should prefer existing, maintainable upstream packaging mechanisms where practical instead of duplicating package-management functionality. Preserve upstream recipes, authorship, notices and terms.

<!-- SPDX-License-Identifier: CC-BY-4.0 -->

Copyright 2026 kebbskykebab-design. Original Juniper documentation is licensed under [Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/). Third-party software, code, assets, names and notices retain their applicable terms.

# Juniper 0.4 release readiness

Status: development; release remains on hold. Publication of reviewed source is not approval of a binary release, update repository, install image or production trust anchor. No release commit or final media is selected here.

Outstanding release gates:

- Review security and license correspondence for the exact shipped components, including embedded files and third-party material.
- Seal the complete source and toolchain inputs, then independently repeat the isolated build and compare outputs.
- Validate the exact candidate installer, both system profiles, update, rollback and recovery in disposable environments.
- Verify production signing, key custody, revocation and restoration policy without exposing private keys.
- Validate the exact candidate in hosted CI and obtain physical UEFI acceptance or document an explicitly approved limitation.

Source-only preflight does not certify a release, and earlier local or hosted trials cannot be transferred to different candidate bytes. A public release requires separate maintainer authorization.

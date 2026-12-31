<!-- SPDX-License-Identifier: CC-BY-4.0 -->

Copyright 2026 kebbskykebab-design. Original Juniper documentation is licensed under [Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/). Third-party software, code, assets, names and notices retain their applicable terms.

# Juniper 0.4 release readiness

Status: development. The release remains on hold. Publication of reviewed source is not approval of a binary release, update repository, install image or production trust anchor. No release commit or final media is selected here.

## Development progress — 28 December 2026

| Area | Current status |
| --- | --- |
| Public source | Source-only snapshot and focused synthetic CI; not a media build. |
| Installer and boot | Separate local QA has exercised fresh CLI/Xfce UEFI installations from optical and USB media, with cold boots. Further exact-candidate acceptance is required. |
| Updates and recovery | Direct upgrades from earlier development artifacts have been exercised in disposable VMs. Repeat supported upgrade baselines, recovery, rollback and desktop checks on the final candidate. |
| Source and licensing | Pinned input and upstream notice review is in progress. Complete recipient source access, component-specific notices and redistribution decisions remain open. |
| Release trust | Reviewed host-side QA tools now model reservation of a specific target and signed artifact set, backup and preview digests, and an independently signed acceptance or recovery outcome. These synthetic checks are not production signing or deployment approval. Owner-approved custody, protected state/time, revocation and recovery policy remain necessary. |
| Reproducibility and hardware | No independent full release reproduction or final hosted media acceptance is claimed here; physical UEFI and hardware compatibility remain unverified. |

The table summarizes development activity, not independently reproducible
public evidence. No private archive, package, key, machine log or artifact
hash is included. Results from one build do not transfer to another.

## Outstanding release gates:

- Review security and license correspondence for the exact shipped components, including embedded files and third-party material.
- Seal the complete source and toolchain inputs, then independently repeat the isolated build and compare outputs.
- Validate the exact candidate installer, both system profiles, update, rollback and recovery in disposable KVM guests. Follow the [installer acceptance requirements](installer-acceptance-0.4.md).
- Verify production signing, key custody, revocation and restoration policy without exposing private keys.
- Validate the exact candidate in hosted CI and obtain physical UEFI acceptance or document an explicitly approved limitation.

Source-only preflight does not certify a release. Earlier local or hosted trials cannot be treated as evidence for a candidate with different bytes. A public release requires separate maintainer authorization.

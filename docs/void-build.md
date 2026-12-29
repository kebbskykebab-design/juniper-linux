<!-- SPDX-License-Identifier: CC-BY-4.0 -->

Copyright 2026 kebbskykebab-design. Original Juniper documentation is licensed under [Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/). Third-party software, code, assets, names and notices retain their applicable terms.

# Void-derived packaging architecture

Juniper builds on Void Linux packaging concepts, including XBPS and runit. Juniper is a non-systemd distribution: runit provides init and service supervision. Juniper-specific recipes and configuration are kept separate from upstream inputs. Upstream metadata, license notices and source provenance must remain attributable.

The development build design uses a pinned upstream packaging tree and verified package/source inputs. Build in an isolated environment, preferably a disposable virtual machine. Avoid mixing files from different build locks. Review recipe modifications against the pinned source before attempting synchronization or package generation.

This overview of the source-only repository does not include credentials, private archive locations or runnable installation/build commands. Repeatable public instructions require a separately reviewed input manifest and a tested acquisition/build path. Do not assume that a historical private QA procedure applies to this exported source.

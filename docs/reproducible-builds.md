<!-- SPDX-License-Identifier: CC-BY-4.0 -->

Copyright 2026 kebbskykebab-design. Original Juniper documentation is licensed under [Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/). Third-party software, code, assets, names and notices retain their applicable terms.

# Reproducible build goals

Juniper's build design uses explicit upstream source and package pins, expected hashes and a staged package set. The aim is to verify the inputs before building in an isolated environment with networking disabled, and to record enough information for independent reproduction.

Review source revisions and expected digests before changing inputs; preserve upstream source and license notices rather than replacing them with the license for Juniper-authored work. Record exact package manifests and build-tool versions. Compare source, raw package archives, signed repository metadata and full media images separately, because each has a different reproducibility surface.

A complete public build guide requires reviewed inputs, a supported toolchain, and verified instructions. A source-only export may omit private build inputs and historical QA evidence. This document does not promise that the exported tree can reproduce an installer. Do not substitute unchecked downloads or claim independent reproducibility from source preflight alone.

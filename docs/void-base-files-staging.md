<!-- SPDX-License-Identifier: CC-BY-4.0 -->

Copyright 2026 kebbskykebab-design. [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

# Local preparation of omitted Void base-files inputs

This experimental source-only checkout deliberately omits eleven unchanged
upstream files whose downstream redistribution review is unfinished. The
Juniper package manifest still names those files. A plain checkout is therefore
not an independently buildable distribution. Do not remove the manifest
entries or silently substitute different contents.

Supply a separately staged Git repository containing the public Void
`void-linux/void-packages` commit
`1183ba140660ff38f736eddb31bc530c684f30fd` as HEAD, with all objects available
locally. A local bare repository at that commit is also accepted. Use a fresh,
explicit disposable **Juniper source directory**, containing the reviewed
`bootstrap/void-base-files-stage.json` and `packages/base/juniper-base-files/manifest`.
Do not use the running system's root or a working tree with active user edits.
Only the source directory may receive the omitted files.

From the reviewed source directory, first check without writing:

```sh
python3 -B tools/stage-void-base-files.py \
    --void-tree /path/to/void-git \
    --target-root /path/to/disposable-juniper-source \
    --verify-only
```

If all eleven upstream blobs and existing target paths pass the checks,
repeat with `--stage` to add missing source files. A second run should report zero newly
staged files. The tool checks the exact pinned local Git commit, tree entries,
blob sizes and SHA-256 digests, the exact staging/package manifests and regular
file modes. It checks every input and destination before writing, rejects
symlinks and unsafe paths, and does not overwrite differing existing files.
Use an isolated directory not concurrently renamed or modified by others.
There is no network retrieval or checkout/update step. The tool refuses to
proceed if local Git objects are missing. Source file mode is 0644; installation
modes, if ever used, remain governed by the unchanged package manifest.

Staging is an input preparation step only. It does not resolve copyright or
redistribution of the staged files, grant rights over Void or other upstream
material, build packages, verify an installer image, or authorize a release.
The resulting local directory should not automatically be committed or pushed.
See the project licensing/notice inventory for reviewed source and unresolved
redistribution scope.

Original Juniper documentation: CC BY 4.0, subject to project attribution.

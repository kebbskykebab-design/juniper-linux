<!-- SPDX-License-Identifier: CC-BY-4.0 -->

# Public source development

Run the focused synthetic tests in a disposable Linux directory using Python 3 (3.11 or later), Bash, Git, GNU tar and OpenSSL. From the repository root:

```sh
python3 -IB tests/test_seed_delta_public.py
python3 -IB tests/release-payloads.py
python3 -IB tests/test_release_inventory_public.py
python3 -IB tests/test_installer_menu_public.py
python3 -IB tests/test_stage_void_base_files.py
python3 -IB tests/sync-packages.py
python3 -IB tests/test_pfetch_data_build_public.py
python3 -IB tests/void-build.py
python3 -IB tests/test_bootstrap_fetch.py
python3 -IB tests/test_bootstrap_void_build_offline.py
python3 -IB tests/test_setup_void_build_offline.py
python3 -IB tests/test_release_binding_public.py
```

These tests create temporary fixture files and use a fake local Git repository where needed. They exercise validation, menu behavior, staging, path checks, synthetic Pfetch packaging and failure modes. The offline cache, worktree and bootstrap fixtures cover fail-closed validation and argument forwarding. They are not authentic package-signature, whole-process network-isolation or full-build acceptance evidence. The tests do not download package inputs, sign production packages, boot a real installer, write physical disks or validate an entire installed system. The host release-binding fixture also checks disposable signed records, target/backup/preview binding, replay and revocation, interrupted writes, and independently signed outcomes. Its generated test keys are ephemeral and private key bytes stay in process memory; no production signing or guest actions occur. The hosted source-check workflow intentionally runs only these focused checks, not the historical manual integration tests in `tests/`. See the [development handoff](development-handoff.md) to share progress.

Before attempting any actual package work, read the [source status](../SOURCE-STATUS.md), [Void packaging notes](void-build.md), [reproducible builds](reproducible-builds.md) and [local upstream staging](void-base-files-staging.md). Exact historical locks and recipe pins must be reviewed together. Source inputs may need to be obtained and verified from public upstream sources before an isolated build. Old package artifacts and private input archives are not provided here. No full build or ISO command is presently claimed to work from a plain checkout.

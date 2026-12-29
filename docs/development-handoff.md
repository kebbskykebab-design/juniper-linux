<!-- SPDX-License-Identifier: CC-BY-4.0 -->

# Development checkpoints and handoff

The goal is to let another developer or agent resume a task without access
to a previous agent session or a specific computer. Maintain a small,
reviewable public source checkpoint rather than waiting until a release.

1. Pick a scoped issue, record the owner, and agree on the base commit and
   feature branch. Check open tasks first to avoid duplicating work. The
   maintainer may designate a shared integration branch for current development;
   individual changes still use separate feature branches or forks.
2. At coherent milestones and before a planned stop, test the exact changed
   source and prepare a checkpoint. Commit only the intended files and leave
   other working changes untouched. If a change is unfinished, use a draft
   pull request and mark it as such. Follow the maintainer’s authorization
   and repository rules.
3. A public handoff records the base and head commits in this repository, scope and
   ownership, changed components, reproducible test commands and results,
   failures or unverified assumptions, remaining blockers, and one concrete
   next step. Update the record when the code changes. If interrupted before
   a safe public checkpoint, retain the work privately and prepare a sanitized
   handoff; do not publish partial secrets, logs or unauthorized source.
4. Review rights, attribution, private data and dependencies before exporting
   changes from nonpublic development. Import reviewed source into a new
   public commit; never transfer private Git history, credentials, signing
   material, private build output or unredacted private evidence. Do not
   copy excluded legacy files blindly or replace public license fixes.
5. The next contributor starts from the approved public commit, reads the
   handoff, confirms the task is unclaimed or assigned to them, and opens an
   independent PR. Keep the public branch current through reviewed integration.
   Do not force-push, write directly to main, merge automatically or bypass review.

Source checkpoints and synthetic checks are not release approval. A private
QA result applies only to the exact tested artifacts. If it cannot be shared,
state the limitation and describe how to reproduce a new test from public
inputs. For security-sensitive, build-system or architecture changes, obtain
Josef’s explicit approval as laid out in [governance](../GOVERNANCE.md).

## Current 0.4 handoff (28 December 2026)

- Source checkpoint: host-side deployment reservation, authenticated outcomes
  and durable replay tests are available in `tests/release-binding-04.py`
  and `tests/test_release_binding_public.py`. The focused test is listed in
  [public development](public-development.md). This is a QA protocol, not an
  installer or production upgrade tool.
- Separate development VM trials have exercised CLI/Xfce installs, upgrades
  and recovery. Recent core package rebuild experiments still need integration
  and boot/upgrade acceptance on the exact new candidate; these private
  results cannot establish public build reproducibility or physical support.
- Suggested independent tasks: extend the public synthetic rejection fixtures;
  review safe source-backed inputs and their notice coverage; document isolated
  build reproduction and recovery steps using public dependencies. Coordinate
  ownership before editing and respect the current release hold.
- The next release-critical integration is to build the full exact candidate,
  re-run its boot/upgrade/recovery acceptance, complete source and notice
  coverage, and obtain owner-approved production trust policy. See
  [release readiness](release-0.4-rc.md) and [roadmap](../ROADMAP.md).

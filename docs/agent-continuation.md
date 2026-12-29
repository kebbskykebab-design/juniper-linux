<!-- SPDX-License-Identifier: CC-BY-4.0 -->

# Two-developer and AI-agent continuation

This document extends [Development checkpoints and handoff](development-handoff.md).
The GitHub issue and pushed Git commit are the durable source of truth. Chat
history and local agent sessions are not shared state.

## Before work starts

- Assign one human owner and one task or issue. Name the AI agent or tool if useful.
- Check open issues and PRs for overlapping scope. Agree on owned paths and
  acceptance criteria before editing.
- Use a separate feature branch and worktree per task. Keep one active writer
  per file; parallel agents may research or review but must not edit owned files.
- Record the base branch and full base SHA. An issue assignment helps coordinate
  work, but it is not a technical lock. Resolve conflicting claims directly
  before writing.

## Checkpoint and handoff

At a coherent checkpoint, the current owner should commit and push the intended
source changes to the approved feature branch. Then update the issue or draft PR
with the following information:

- Previous and next human owner; agent/tool used.
- Branch, base branch and full base SHA; current full HEAD SHA.
- Whether the worktree is clean. List staged, unstaged and untracked paths if
  it is dirty; local uncommitted changes are not available to the next machine.
- Changed paths and a short explanation of each.
- Completed work, remaining work and the next concrete action.
- Exact test commands and results (PASS, FAIL or NOT RUN).
- Known risks, blockers, decisions and approvals still required.

Never claim a change is shared until its commit is pushed. Do not publish secrets,
private logs, credentials, signing material or unauthorized build evidence.

## Resuming work

The receiving developer or agent must read the issue, the latest handoff, this
file, the main handoff guide and current `AGENTS.md` and governance instructions. Fetch
the named branch, verify the recorded HEAD SHA and inspect the actual diff from
the base. Check worktree status before editing. Re-run relevant tests where
practical, then comment with the new owner, agent/tool, verified SHA and next
step.

If the branch or SHA is missing, the worktree is dirty, or the state differs
from the handoff, stop and coordinate with the previous owner. Never reset, clean,
overwrite or force-push to guess the intended state.

## Authority

Agents may inspect, plan, implement scoped changes and run tests. They do not
approve or merge their own work, change repository settings, publish releases,
alter signing/trust policy or perform architecture-sensitive changes without
the human approvals required by [governance](../GOVERNANCE.md). Existing PR,
review, CI and merge rules remain authoritative.

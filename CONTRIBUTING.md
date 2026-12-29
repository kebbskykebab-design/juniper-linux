# Contributing

Volunteers and the two active developers can propose work on independent
subsystems. Discuss a scoped issue first to avoid duplicating work. Use a fork
or an approved feature branch, and never push directly to main. Keep each PR
focused.

## Design principles

Juniper must remain **lightweight, customizable and stable**. Keep the
base lean, avoid unnecessary dependencies and default background services,
and preserve users' choices and configuration. Optional features should remain
optional. Prefer reliable, reproducible and secure behavior; assess resource
use, compatibility and regressions when relevant. Do not trade safety or
correctness for a smaller footprint.

## Checkpoints and handoff

Keep work available to other developers: publish small, reviewed,
coherent source-only checkpoints to an approved feature branch before
a planned break or at the end of a work session. Use a draft PR for
unfinished work; describe the exact base and head, what changed, test
results, blockers, assigned ownership and the next step. Update that
record when new commits invalidate earlier evidence. For handoff between
developers or AI agents, record the exact pushed HEAD SHA, branch, owner/next
owner, agent/tool, changed paths, clean/dirty worktree state, test commands
and results, blockers and next action as described in the [agent continuation
workflow](docs/agent-continuation.md). Do not mix unrelated work or overwrite
another contributor’s branch. Coordinate the shared
public development branch with Josef and branch from its reviewed
checkpoint when assigned. See [handoff rules](docs/development-handoff.md).

Explain the change, why it is needed, affected files/components, tests,
potential regressions and source/license implications. Follow established
project conventions; do not add dependencies or duplicate functionality
without a justified and reviewed need.

For build, architecture, package-management or security-sensitive work,
discuss the design with both developers first and obtain Josef's explicit
approval. Test changes using the actual documented entry points and report
any missing evidence. Never claim that a test passed if it was not run.

Only submit material you have the right to share. Do not upload private
archives, credentials, keys, machine-specific data, unreleased images or
unapproved third-party assets. A reviewed source-only baseline is available. See
[source status](SOURCE-STATUS.md), [licensing](LICENSING.md) and
[development tests](docs/public-development.md). Full build and release
functionality are not yet verified.
See [governance](GOVERNANCE.md) and [security reporting](SECURITY.md).

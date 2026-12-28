# Juniper Linux

Juniper aims to be a lightweight, secure x86_64 glibc Linux distribution
with XBPS binary packages, runit, a Juniper-branded UEFI TUI installer
and an optional source-based workflow.

This public repository contains the reviewed source-only development
snapshot for Juniper Linux 0.4. It includes installer and build tooling,
package recipes, system and desktop configuration, and selected developer
tests. It is not a released, signed, installable or fully reproducible
distribution. Some required inputs and historical QA evidence are withheld.

- [Source status and limitations](SOURCE-STATUS.md)
- [Development and focused tests](docs/public-development.md)
- [Packaging architecture](docs/void-build.md)
- [Release readiness](docs/release-0.4-rc.md)
- [Roadmap](ROADMAP.md)
- [Licensing and upstream attribution](LICENSING.md)
- [Contributing](CONTRIBUTING.md)
- [Governance](GOVERNANCE.md)
- [AI agent instructions](AGENTS.md)
- [Security reporting](SECURITY.md)
- [Community standards](CODE_OF_CONDUCT.md)

Start with a narrowly scoped issue, read the relevant documentation and
run the focused tests described in the development guide in a disposable
Linux directory. Submit changes through a fork or approved feature branch
and a pull request. Never push directly to main.

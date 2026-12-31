# Juniper Linux

**Website:** [juniperlinux.pages.dev](https://juniperlinux.pages.dev/)

Juniper aims to be a lightweight, secure, non-systemd x86_64 glibc Linux
distribution with XBPS package management, runit for init and service
supervision, a Juniper-branded UEFI TUI installer and a lightweight Xfce
desktop. The goal is to combine the convenience of binary packages with
reliable, optional builds from source.

This public repository contains the reviewed source-only development
snapshot for Juniper Linux 0.4. It includes installer and build tooling,
package recipes, system and desktop configuration, and selected developer
tests. It is not a released, signed, installable or fully reproducible
distribution. Some required inputs and historical QA evidence are withheld.

## Project status — 28 December 2026

| Milestone | Status and focus |
| --- | --- |
| 0.4 | Development and release validation: installer, boot, signed upgrades, security, reproducibility and licensing. |
| 0.5 | Planned first public beta: reliable source package builds, optional whole-system source builds, Binary / Source-only / Mixed installation modes and recovery. |
| 0.6 | Planned maturity: hardware and package coverage, reliable updates, build performance and documentation. |

Separate VM trials have exercised installation and upgrade paths. These
results do not establish acceptance of the public tree or a released image.
Release-grade builds, production trust, source/notice delivery and hardware
validation remain open. See [release readiness](docs/release-0.4-rc.md).

## Documentation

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

## Get started with development

The public source checks require Git, Bash and Python 3.11 or later. Use a
disposable Linux checkout:

```sh
git clone https://github.com/kebbskykebab-design/juniper-linux.git
cd juniper-linux
python3 -IB tests/test_installer_menu_public.py
```

This runs a focused synthetic test, not a real installation. Follow the
[development guide](docs/public-development.md) for all supported public
checks and the current build limitations. Start with a narrowly scoped issue
and submit changes through a fork or approved feature branch and a pull
request. Never push directly to main.

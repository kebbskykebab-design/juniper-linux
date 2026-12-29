# Juniper Linux: vision and roadmap

## Project goal

Build a secure, reliable and lightweight hybrid Linux distribution that
offers straightforward binary package installation and an optional source-based
workflow. Juniper uses runit for init and service supervision rather than
systemd. Reproducibility, maintainability and user control are central.

Juniper's three guiding principles are equally important:

- **Lightweight:** a lean default system, minimal resource use and no unnecessary
  dependencies or background services.
- **Customizable:** users choose components, desktop environments, configuration
  and binary/source workflows; optional features remain optional.
- **Stable:** prioritize dependable updates, recovery, reproducible builds,
  security and tested compatibility over unverified new features.

Evaluate changes against all three principles throughout 0.4, 0.5 and 0.6.
Measure resource use and regressions where relevant; do not sacrifice security
or correctness merely to reduce size.

The milestones below describe goals and acceptance criteria, not completed
features or promised release dates. The source repository is public. This is
not a binary distribution release announcement. Current acceptance criteria
and evidence boundaries are tracked in [0.4 release readiness](docs/release-0.4-rc.md).

## 0.4 — Stabilization

**Current status (28 December 2026): development / release validation.**
Separate VM trials have exercised fresh installation and direct upgrades;
release-grade independent reproduction, production trust, source and notice
delivery, and physical hardware acceptance remain outstanding.

- Resolve critical and high-priority security blockers, including verified
  installed bootloader and EFI components.
- Validate UEFI/GRUB, installation, cold boot, upgrade and recovery paths.
- Verify source-backed inputs and repeatable offline clean-room builds.
- Finish license/source notices and signing and upgrade trust checks.
- Document exact-candidate CI, test results, artifact hashes and any explicitly
  accepted limitations.

**Exit criteria:** documented reproducibility and security evidence, passing
installer and upgrade/recovery tests, successful CI for the exact candidate,
and maintainer approval of licensing, signing and physical-testing limitations.

## 0.5 — Target: first public beta

- Main feature: make building individual packages from verified sources a
  reliable process, including dependency resolution, isolated builds,
  reproducible output and installation through XBPS.
- Provide an optional whole-system source build; retain the normal binary path.
- Preserve the existing Juniper-branded TUI installer (`juniper-install`),
  its familiar interface and normal installation workflow without a redesign.
- Introduce two additional installation paths alongside it: a simplified,
  guided installation script for common setups and a fully manual installation
  workflow inspired by Arch Linux and Gentoo, with documented steps for disk
  preparation, bootstrapping, configuration and bootloader setup.
- Support explicit Binary (prebuilt packages), Source-only (all selected
  target packages built from verified sources), and Mixed (an explicit
  reviewed subset built from source) modes, including optional source builds
  in the manual installation workflow. Do not silently fall back to binaries
  in a source-selected mode. All paths must preserve user control, verification
  and explicit confirmation before destructive disk operations.
- Add safe pre-upgrade checks and USB-based recovery.
- Validate a practical everyday desktop, networking and routine system updates.

**Exit criteria:** reproducible source package builds; a documented, tested
whole-system source-build path; documented, tested simplified script,
unchanged classic TUI and fully manual installation paths; successful
installation and upgrade/recovery tests in all supported modes; reliable
everyday desktop functionality;
and the same security, licensing, signing and CI gates as 0.4.

The public beta designation depends on evidence and maintainer approval.
See the [source-workflow design](docs/source-packages-0.4.md). Unsupported
source modes must remain clearly experimental until they meet the gates.

## 0.6 — Maturity and reliability

- Improve source-build performance, dependency management and safe caching.
- Mature the guided script and manual installation documentation, including
  more configuration options, optional source builds and recovery guidance;
  preserve the existing classic TUI experience.
- Expand hardware compatibility and the maintained package collection.
- Improve update stability, rollback and recovery.
- Expand user and contributor documentation and automated regression coverage.

**Exit criteria:** measured build and upgrade reliability improvements,
documented hardware and package coverage, tested rollback/recovery,
reliable documented installation paths including optional source builds,
and maintained documentation and release evidence.

## Release policy

All milestones require evidence, review and successful applicable CI.
Unverified functionality must not be advertised as complete. Architectural
changes and release decisions require the main maintainer's approval.

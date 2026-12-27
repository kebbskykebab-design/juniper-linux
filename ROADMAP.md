# Juniper Linux: vision and roadmap

## Project goal

Build a secure, reliable and lightweight hybrid Linux distribution with a
straightforward binary package experience and an optional source-based
workflow. Keep reproducibility, maintainability and user control central.

The milestones below describe goals and acceptance criteria, not completed
features or promised release dates.

## 0.4 — Stabilization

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

## 0.5 — First public beta

- Make building individual packages from verified sources reliable, including
  dependency resolution and installable XBPS packages.
- Provide an optional whole-system source build; retain the normal binary path.
- Keep the Juniper-branded TUI installer and add Binary, Source-only and Mixed
  installation choices.
- Add safe pre-upgrade checks and USB-based recovery.
- Validate a practical everyday desktop, networking and routine system updates.

**Exit criteria:** reproducible source package builds; a documented, tested
whole-system source-build path; successful installation and upgrade/recovery
tests in all supported modes; reliable everyday desktop functionality;
and the same security, licensing, signing and CI gates as 0.4.

The public beta designation depends on evidence and maintainer approval.

## 0.6 — Maturity and reliability

- Improve source-build performance, dependency management and safe caching.
- Expand hardware compatibility and the maintained package collection.
- Improve update stability, rollback and recovery.
- Expand user and contributor documentation and automated regression coverage.

**Exit criteria:** measured build and upgrade reliability improvements,
documented hardware and package coverage, tested rollback/recovery,
and maintained documentation and release evidence.

## Release policy

All milestones require evidence, review and successful applicable CI.
Unverified functionality must not be advertised as complete. Architectural
changes and release decisions require the main maintainer's approval.

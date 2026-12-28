#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise the release binding with synthetic data and disposable test keys."""
import hashlib
import os
from pathlib import Path
import runpy
import stat
import subprocess as sp
import sys
import tempfile
import time
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
SCRIPT = HERE / "release-binding-04.py"
qa = runpy.run_path(str(SCRIPT))
encode, Refused = qa["encode"], qa["Refused"]
NOW = 1_798_336_800
COMMIT = "12" * 20


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def disposable():
    # Test key only. Keep the private part in memory, away from logs and fixtures.
    private = sp.check_output(
        ["/usr/bin/openssl", "genpkey", "-algorithm", "RSA", "-pkeyopt", "rsa_keygen_bits:3072"],
        stderr=sp.DEVNULL)
    public = sp.check_output(["/usr/bin/openssl", "pkey", "-pubout"], input=private)

    def sign(path):
        return sp.check_output(
            ["/usr/bin/openssl", "dgst", "-sha256", "-sign", "/dev/stdin", path], input=private)
    return public, sign


class Authorization(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        for name in ("authority", "signer", "rotated"):
            public, sign = disposable()
            setattr(cls, f"{name}_pem", public)
            setattr(cls, f"{name}_sha", sha(sp.check_output(
                ["/usr/bin/openssl", "pkey", "-pubin", "-outform", "DER"], input=public)))
            setattr(cls, f"sign_{name}", staticmethod(sign))

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.state = self.root / "host-state"
        self.state.mkdir(mode=0o700)
        self.media = self.root / "guest-files"
        self.media.mkdir()
        for name in ("authority", "signer", "rotated"):
            (self.root / (name + ".pem")).write_bytes(getattr(self, name + "_pem"))
        self.files = []
        for role in sorted(qa["ROLES"]):
            path = self.media / f"{role}.test"
            path.write_text(f"synthetic {role}\n")
            self.files.append((role, path))
        qa["initialize"](self.state, self.authority_sha, 2, self.clock)

    def clock(self):
        return NOW

    def snapshot(self, seq=3, signing="signer", **overrides):
        manifest = self.media / "release.json"
        files = [{"role": role, "name": path.name, "sha256": sha(path.read_bytes())}
                 for role, path in self.files]
        record = {"scope": qa["SCOPE"], "sequence": seq, "commit": COMMIT, "files": files}
        record.update(overrides)
        manifest.write_bytes(encode(record))
        sig = manifest.with_suffix(".sig")
        sig.write_bytes(getattr(self, f"sign_{signing}")(manifest))
        return manifest, sig, self.root / f"{signing}.pem"

    def permit(self, manifest=None, seq=3, signer=None, signing="authority", **overrides):
        path = self.root / "decision.json"
        record = {
            "scope": qa["SCOPE"], "sequence": seq, "start": NOW - 60, "end": NOW + 600,
            "signer": (signer or self.signer_sha) if manifest else None,
            "commit": COMMIT if manifest else None,
            "manifest": sha(manifest.read_bytes()) if manifest else None,
            "revoked": [],
        }
        record.update(overrides)
        path.write_bytes(encode(record))
        sig = path.with_suffix(".sig")
        sig.write_bytes(getattr(self, f"sign_{signing}")(path))
        return path, sig, self.root / "authority.pem"

    def record(self, grant, clock=None):
        return qa["record_authority"](self.state, *grant, clock or self.clock)

    def check(self, snapshot, *, clock=None, commit=COMMIT, files=None):
        return qa["verify"](self.state, *snapshot, commit, self.files if files is None else files,
                            clock or self.clock)

    def accepted(self, snapshot, seq=3):
        receipt = self.check(snapshot)
        self.assertEqual(receipt["commit"], COMMIT)
        self.assertEqual(receipt["sequence"], seq)
        self.assertEqual(receipt["manifest"], sha(snapshot[0].read_bytes()))
        self.assertEqual(receipt["authority"], self.authority_sha)

    def enroll(self):
        for role in sorted(qa["DEPLOYMENT_ROLES"] - qa["ROLES"]):
            path = self.media / f"{role}.test"
            path.write_bytes(role.encode())
            self.files.append((role, path))
        self.state = self.root / "target-state"
        self.state.mkdir(mode=0o700)
        self.target = sha(b"guest identity")
        qa["initialize"](self.state, self.authority_sha, 2, self.clock,
                         target=self.target, observer=self.rotated_sha)
        self.release = self.snapshot()
        self.record(self.permit(self.release[0]))
        self.backup = self.root / "backup"
        self.preview = self.root / "preview"
        self.backup.write_bytes(b"synthetic backup")
        self.preview.write_bytes(b"synthetic preview")
        self.intent = (self.target, self.backup, sha(self.backup.read_bytes()),
                       self.preview, sha(self.preview.read_bytes()))

    def reserve(self, intent=None, files=None):
        return qa["verify"](self.state, *self.release, COMMIT, self.files if files is None else files,
                            self.clock, reservation=self.intent if intent is None else intent)

    def status(self):
        path = self.state / "state.json"
        before = path.stat()
        raw = sp.check_output([sys.executable, "-IB", SCRIPT, "--state-dir", self.state, "status"])
        self.assertEqual(raw, path.read_bytes())
        after = path.stat()
        self.assertEqual((before.st_ino, before.st_mtime_ns), (after.st_ino, after.st_mtime_ns))
        return qa["decode"](raw)

    def proof(self, result="accepted", signer="rotated", **overrides):
        device = self.status()["deployment"]
        evidence = self.root / "evidence"
        evidence.write_bytes(b"independent cold-boot checks")
        verdict = dict(scope=qa["OUTCOME"], reservation=sha(encode(device)), result=result,
                       observed_utc=NOW, evidence=sha(evidence.read_bytes()))
        verdict.update(overrides)
        path = self.root / "verdict.json"
        path.write_bytes(encode(verdict))
        sig = self.root / "verdict.sig"
        sig.write_bytes(getattr(self, f"sign_{signer}")(path))
        return path, sig, self.root / "rotated.pem", evidence

    def close_operation(self, proof, clock=None):
        return qa["finish"](self.state, *proof, clock or self.clock)

    def test_reservation_requires_enrollment_and_full_snapshot(self):
        release = self.snapshot()
        self.record(self.permit(release[0]))
        with self.assertRaisesRegex(Refused, "wrong enrollment"):
            qa["verify"](self.state, *release, COMMIT, self.files, self.clock, reservation=())
        self.enroll()
        with self.assertRaisesRegex(Refused, "wrong enrollment"):
            self.check(self.release)
        with self.assertRaisesRegex(Refused, "input roles"):
            self.reserve(files=self.files[:-1])
        with self.assertRaisesRegex(Refused, "wrong target"):
            self.reserve(intent=(sha(b"wrong"), *self.intent[1:]))
        self.preview.write_bytes(b"different plan")
        with self.assertRaisesRegex(Refused, "preview digest"):
            self.reserve()
        self.backup.write_bytes(b"wrong parent")
        with self.assertRaisesRegex(Refused, "backup digest"):
            self.reserve()
        self.assertEqual(qa["load_state"](self.state)["verified_sequence"], 2)

    def test_independent_observation_and_replay(self):
        self.enroll()
        receipt = self.reserve()
        self.assertEqual(receipt["deployment"]["operation"]["result"], "pending")
        with self.assertRaisesRegex(Refused, "already verified"):
            self.reserve()
        for bad, reason in (({"signer": "signer"}, "observer signature"),
                            ({"reservation": "0" * 64}, "wrong reservation"),
                            ({"observed_utc": NOW + 1}, "observation time"),
                            ({"observed_utc": NOW - 1}, "observation time"),
                            ({"result": "unchecked"}, "invalid result")):
            with self.assertRaisesRegex(Refused, reason):
                self.close_operation(self.proof(**bad))
        proof = self.proof()
        proof[3].write_bytes(b"changed")
        with self.assertRaisesRegex(Refused, "observation digest"):
            self.close_operation(proof)
        proof = self.proof()
        self.assertEqual(self.close_operation(proof)["result"], "accepted")
        with self.assertRaisesRegex(Refused, "already closed"):
            self.close_operation(proof)

    def test_revocation_allows_only_verified_recovery(self):
        self.enroll()
        self.reserve()
        self.record(self.permit(seq=4, revoked=[self.signer_sha]))
        with self.assertRaisesRegex(Refused, "superseded"):
            self.close_operation(self.proof())
        self.assertEqual(self.close_operation(self.proof("restored"))["result"], "restored")
        state = qa["load_state"](self.state)
        self.assertEqual((state["last_sequence"], state["verified_sequence"]), (4, 3))
        with self.assertRaisesRegex(Refused, "stale"):
            self.record(self.permit(self.release[0]))

    def test_newer_approval_does_not_clear_pending(self):
        self.enroll()
        self.reserve()
        self.release = self.snapshot(seq=4)
        self.record(self.permit(self.release[0], seq=4))
        with self.assertRaisesRegex(Refused, "unresolved"):
            self.reserve()
        old = self.proof("restored")
        self.close_operation(old)
        self.assertEqual(self.reserve()["sequence"], 4)
        with self.assertRaisesRegex(Refused, "wrong reservation"):
            self.close_operation(old)

    def test_observer_cannot_issue_releases_or_override_expiry(self):
        self.enroll()
        with self.assertRaisesRegex(Refused, "observer cannot sign"):
            self.record(self.permit(self.release[0], seq=4, signer=self.rotated_sha, revoked=[self.signer_sha]))
        self.reserve()
        with self.assertRaisesRegex(Refused, "expired"):
            self.close_operation(self.proof(), lambda: NOW + 600)
        with self.assertRaisesRegex(Refused, "moved backwards"):
            self.close_operation(self.proof("restored"))
        self.assertEqual(self.close_operation(self.proof("restored"), lambda: NOW + 601)["result"], "restored")

    def test_revoked_observer_cannot_close_pending(self):
        self.enroll()
        self.reserve()
        self.record(self.permit(seq=4, revoked=sorted([self.signer_sha, self.rotated_sha])))
        with self.assertRaisesRegex(Refused, "observer revoked"):
            self.close_operation(self.proof("restored"))

    def test_interrupted_reservation_and_acceptance(self):
        self.enroll()
        self.interrupted("before-rename", self.reserve)
        self.assertIsNone(qa["load_state"](self.state)["deployment"]["operation"])
        self.interrupted("after-rename", self.reserve)
        state = qa["load_state"](self.state)
        self.assertEqual((state["verified_sequence"], state["deployment"]["operation"]["result"]), (3, "pending"))
        proof = self.proof()
        self.interrupted("after-rename", lambda: self.close_operation(proof))
        with self.assertRaisesRegex(Refused, "already closed"):
            self.close_operation(proof)

    def test_receipt_recovery_after_directory_sync(self):
        self.enroll()
        self.interrupted("after-directory-fsync", self.reserve)
        pending = self.status()
        self.assertEqual(pending["verified_sequence"], 3)
        self.assertEqual(pending["deployment"]["operation"]["result"], "pending")
        proof = self.proof("restored")
        self.interrupted("before-rename", lambda: self.close_operation(proof))
        self.assertEqual(self.status(), pending)
        self.interrupted("after-directory-fsync", lambda: self.close_operation(proof))
        closed = self.status()["deployment"]["operation"]
        self.assertEqual(closed["challenge"], pending["deployment"]["operation"]["challenge"])
        self.assertEqual(closed["result"], "restored")
        self.assertEqual(closed["proof"], sha(proof[0].read_bytes()))
        with self.assertRaisesRegex(Refused, "already closed"):
            self.close_operation(proof)

    def test_status_requires_intact_operator_state(self):
        def refused(directory):
            args = [sys.executable, "-IB", SCRIPT, "--state-dir", directory, "status"]
            check = sp.run(args, capture_output=True)
            self.assertEqual((check.returncode, check.stdout), (1, b""))

        empty = self.root / "empty"
        empty.mkdir(mode=0o700)
        refused(empty)
        self.assertEqual(list(empty.iterdir()), [])
        self.enroll()
        self.state.chmod(0o755)
        refused(self.state)
        self.state.chmod(0o700)
        (self.state / "state.json").write_bytes(b"{}\n")
        refused(self.state)

    def test_full_size_decision_remains_readable(self):
        snapshot = self.snapshot()
        initial = self.permit(snapshot[0])[0].stat().st_size
        count = (qa["MAX_RECORD"] - initial + 1) // 67
        retired = [f"{i:064x}" for i in range(count)]
        grant = self.permit(snapshot[0], revoked=retired)
        self.assertLessEqual(grant[0].stat().st_size, qa["MAX_RECORD"])
        self.assertEqual(self.record(grant), 3)
        self.assertGreater((self.state / "state.json").stat().st_size, qa["MAX_RECORD"])
        self.accepted(snapshot)
        oversized = self.permit(snapshot[0], seq=4, revoked=retired + [f"{count:064x}"])
        with self.assertRaisesRegex(Refused, "oversized record"):
            self.record(oversized)
        self.assertEqual(qa["load_state"](self.state)["verified_sequence"], 3)

    def test_exact_bytes_and_external_replay_floor(self):
        snapshot = self.snapshot()
        self.assertEqual(self.record(self.permit(snapshot[0])), 3)
        guest = {path: path.read_bytes() for path in self.media.iterdir()}
        self.accepted(snapshot)
        for path, data in guest.items():
            path.write_bytes(data)
        with self.assertRaisesRegex(Refused, "already verified"):
            self.check(snapshot)
        with self.assertRaisesRegex(Refused, "stale authority"):
            self.record(self.permit(snapshot[0]))
        with self.assertRaisesRegex(Refused, "state already exists"):
            qa["initialize"](self.state, self.authority_sha, 2, self.clock)

    def test_unavailable_state_does_not_restore_default_floors(self):
        snapshot = self.snapshot()
        with self.assertRaisesRegex(Refused, "no active approval"):
            self.check(snapshot)
        (self.state / "state.json").unlink()
        with self.assertRaises(FileNotFoundError):
            self.check(snapshot)
        with self.assertRaises(FileExistsError):
            qa["initialize"](self.state, self.authority_sha, 2, self.clock)

    def test_independent_authority_and_snapshot_signatures(self):
        snapshot = self.snapshot()
        for reason, kwargs in (
            ("authority signature", {"signing": "signer"}),
            ("active signer", {"signer": self.authority_sha}),
            ("public key fingerprint", {}),
        ):
            with self.subTest(reason=reason):
                grant = self.permit(snapshot[0], **kwargs)
                if reason == "public key fingerprint":
                    grant = (*grant[:2], self.root / "signer.pem")
                with self.assertRaisesRegex(Refused, reason):
                    self.record(grant)
        self.assertEqual(self.record(self.permit(snapshot[0])), 3)
        snapshot[1].write_bytes(self.sign_authority(snapshot[0]))
        with self.assertRaisesRegex(Refused, "snapshot signature"):
            self.check(snapshot)
        self.accepted(self.snapshot())

    def test_future_and_expired_policy_and_utc_rollback(self):
        snapshot = self.snapshot()
        for start, end in ((NOW + 1, NOW + 600), (NOW - 60, NOW)):
            with self.subTest(start=start, end=end):
                with self.assertRaisesRegex(Refused, "outside validity"):
                    self.record(self.permit(snapshot[0], start=start, end=end))
        with self.assertRaisesRegex(Refused, "authority sequence or validity"):
            self.record(self.permit(snapshot[0], end=NOW + qa["MAX_LIFETIME"]))
        self.record(self.permit(snapshot[0]))
        with self.assertRaisesRegex(Refused, "approval outside validity"):
            self.check(snapshot, clock=lambda: NOW + 600)
        with self.assertRaisesRegex(Refused, "UTC moved backwards"):
            self.check(snapshot)

    def test_clock_sample_after_hashing(self):
        snapshot = self.snapshot()
        self.record(self.permit(snapshot[0]))
        with self.assertRaisesRegex(Refused, "expired during verification"):
            self.check(snapshot, clock=iter((NOW, NOW + 600)).__next__)
        state = qa["load_state"](self.state)
        self.assertEqual((state["utc_floor"], state["verified_sequence"]), (NOW + 600, 2))

    def test_revocation_without_snapshot_and_replay_after_guest_rollback(self):
        snapshot = self.snapshot()
        initial = self.permit(snapshot[0])
        decision_bytes, signature = (path.read_bytes() for path in initial[:2])
        self.record(initial)
        self.accepted(snapshot)
        self.record(self.permit(seq=4, revoked=[self.signer_sha]))
        with self.assertRaisesRegex(Refused, "no active approval"):
            self.check(snapshot)
        initial[0].write_bytes(decision_bytes)
        initial[1].write_bytes(signature)
        with self.assertRaisesRegex(Refused, "stale authority"):
            self.record(initial)
        replacement = self.snapshot(seq=5)
        with self.assertRaisesRegex(Refused, "active signer"):
            self.record(self.permit(replacement[0], seq=5, revoked=[self.signer_sha]))
        with self.assertRaisesRegex(Refused, "revocation removed"):
            self.record(self.permit(replacement[0], seq=5))

    def test_rotation_requires_retirement_and_preserves_it(self):
        initial = self.snapshot()
        self.record(self.permit(initial[0]))
        rotated = self.snapshot(seq=4, signing="rotated")
        with self.assertRaisesRegex(Refused, "rotation must retire"):
            self.record(self.permit(rotated[0], seq=4, signer=self.rotated_sha))
        self.record(self.permit(rotated[0], seq=4, signer=self.rotated_sha, revoked=[self.signer_sha]))
        with self.assertRaisesRegex(Refused, "public key fingerprint"):
            self.check((*rotated[:2], self.root / "signer.pem"))
        self.accepted(rotated, seq=4)
        later = self.snapshot(seq=5, signing="rotated")
        with self.assertRaisesRegex(Refused, "revocation removed"):
            self.record(self.permit(later[0], seq=5, signer=self.rotated_sha))

    def test_malformed_and_out_of_scope_authority(self):
        snapshot = self.snapshot()
        for reason, overrides in (("authority scope", {"scope": "other"}),
                                  ("authority fields", {"extraneous": 1}),
                                  ("revocation entries", {"revoked": [self.rotated_sha] * 2}),
                                  ("revocation entries", {"revoked": [self.authority_sha]})):
            with self.subTest(reason=reason):
                with self.assertRaisesRegex(Refused, reason):
                    self.record(self.permit(snapshot[0], **overrides))
        path, signature, key = self.permit(snapshot[0])
        path.write_bytes(path.read_bytes().replace(b'{"commit"', b'{"commit":null,"commit"'))
        signature.write_bytes(self.sign_authority(path))
        with self.assertRaisesRegex(Refused, "noncanonical"):
            self.record((path, signature, key))
        self.record(self.permit(snapshot[0]))

    def test_artifact_and_commit_checks(self):
        snapshot = self.snapshot()
        self.record(self.permit(snapshot[0]))
        with self.assertRaisesRegex(Refused, "reviewed commit"):
            self.check(snapshot, commit="0" * 40)
        with self.assertRaisesRegex(Refused, "input roles"):
            self.check(snapshot, files=self.files[:-1])
        with self.assertRaisesRegex(Refused, "input roles"):
            self.check(snapshot, files=self.files[:-1] + self.files[:1])
        with self.assertRaisesRegex(Refused, "input roles"):
            self.check(snapshot, files=self.files[:-1] + [("other", self.files[-1][1])])
        role, artifact = self.files[0]
        content = artifact.read_bytes()
        artifact.write_bytes(content + b"bad")
        with self.assertRaisesRegex(Refused, f"artifact digest {role}"):
            self.check(snapshot)
        artifact.unlink()
        with self.assertRaises(FileNotFoundError):
            self.check(snapshot)
        artifact.symlink_to(self.files[1][1])
        with self.assertRaises(OSError):
            self.check(snapshot)
        artifact.unlink()
        artifact.write_bytes(content)
        other = self.media / "renamed.test"
        other.write_bytes(content)
        with self.assertRaisesRegex(Refused, "file name"):
            self.check(snapshot, files=[(role, other), *self.files[1:]])
        self.accepted(snapshot)

    def test_malformed_and_out_of_scope_manifest(self):
        base = self.snapshot()
        files = qa["decode"](base[0].read_bytes())["files"]
        cases = [
            ("manifest identity", {"scope": "other"}),
            ("manifest identity", {"commit": "f" * 40}),
            ("manifest files", {"files": files[:-1]}),
            ("manifest roles", {"files": [*files[:-1], files[0]]}),
            ("manifest roles", {"files": [*files[:-1], dict(files[-1], role="other")]}),
            ("file identity", {"files": [*files[:-1], dict(files[-1], name=files[0]["name"])]}),
        ]
        for seq, (reason, overrides) in enumerate(cases, 3):
            with self.subTest(reason=reason):
                snapshot = self.snapshot(seq=seq, **overrides)
                self.record(self.permit(snapshot[0], seq=seq))
                with self.assertRaisesRegex(Refused, reason):
                    self.check(snapshot)

    def test_manifest_digest_even_when_changed_manifest_is_resigned(self):
        snapshot = self.snapshot()
        self.record(self.permit(snapshot[0]))
        changed = self.snapshot(seq=4)
        with self.assertRaisesRegex(Refused, "approved manifest digest"):
            self.check(changed)

    def interrupted(self, stage, operation):
        pid = os.fork()
        if pid == 0:
            try:
                replace = os.replace
                fsync = os.fsync

                def renamed(*args, **kwargs):
                    if stage == "before-rename":
                        os._exit(70)
                    replace(*args, **kwargs)
                    if stage == "after-rename":
                        os._exit(70)

                def synchronized(fd):
                    fsync(fd)
                    if stage == "after-directory-fsync" and stat.S_ISDIR(os.fstat(fd).st_mode):
                        os._exit(70)

                with mock.patch.object(os, "replace", renamed), mock.patch.object(os, "fsync", synchronized):
                    operation()
            finally:
                os._exit(71)
        self.assertEqual(os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]), 70)

    def test_process_interruption_during_acceptance(self):
        snapshot = self.snapshot()
        self.record(self.permit(snapshot[0]))
        before = (self.state / "state.json").read_bytes()
        self.interrupted("before-rename", lambda: self.check(snapshot))
        self.assertEqual((self.state / "state.json").read_bytes(), before)
        self.interrupted("after-rename", lambda: self.check(snapshot))
        self.assertEqual(qa["load_state"](self.state)["verified_sequence"], 3)
        with self.assertRaisesRegex(Refused, "already verified"):
            self.check(snapshot)

    def test_process_interruption_after_revocation_directory_sync(self):
        snapshot = self.snapshot()
        self.record(self.permit(snapshot[0]))
        revoke = self.permit(seq=4, revoked=[self.signer_sha])
        self.interrupted("after-directory-fsync", lambda: self.record(revoke))
        with self.assertRaisesRegex(Refused, "no active approval"):
            self.check(snapshot)

    def test_concurrent_verification_has_only_one_success(self):
        snapshot = self.snapshot()
        self.record(self.permit(snapshot[0]))
        children = []
        for _ in range(2):
            pid = os.fork()
            if pid == 0:
                try:
                    self.check(snapshot)
                except Refused as exc:
                    os._exit(74 if str(exc) == "snapshot sequence already verified" else 71)
                except Exception:
                    os._exit(72)
                os._exit(0)
            children.append(pid)
        outcomes = sorted(os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]) for pid in children)
        self.assertEqual(outcomes, [0, 74])

    def test_cli_with_host_clock(self):
        state = self.root / "host-cli"
        state.mkdir(mode=0o700)

        def command(*args):
            return sp.run([sys.executable, "-IB", SCRIPT, "--state-dir", state, *args],
                          capture_output=True, check=True, timeout=15)

        command("init", "--authority-sha256", self.authority_sha, "--sequence-floor", "2")
        epoch = int(time.time())
        snapshot = self.snapshot()
        grant = self.permit(snapshot[0], start=epoch - 60, end=epoch + 60)
        command("record", *grant)
        artifacts = [arg for role, path in self.files for arg in ("--artifact", role, path)]
        cp = command("verify", *snapshot, "--commit", COMMIT, *artifacts)
        self.assertEqual(qa["decode"](cp.stdout)["sequence"], 3)


if __name__ == "__main__":
    unittest.main()

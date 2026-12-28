#!/usr/bin/env python3
"""Check an exact Juniper 0.4 QA release binding on an independent Linux host."""
import argparse
from contextlib import contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import tempfile
import time

SCOPE = "juniper-0.4-release-binding-qa-v1"
ROLES = frozenset({
    "installer-iso", "installer-usb", "upgrade-media", "package-lock",
    "repository-index", "repository-manifest", "repo-signer", "notice-manifest",
})
# Deployment enrollment requires all three extra roles under the same signed manifest.
DEPLOYMENT_ROLES = ROLES | {"upgrade-authority", "upgrade-verifier", "upgrade-application"}
OUTCOME = "juniper-0.4-boot-outcome-qa-v1"
MAX_RECORD = 65536
# Host state embeds one full signed decision plus its envelope and time floors.
MAX_STATE = MAX_RECORD + 3072
MAX_LIFETIME = 7 * 86400
HEX256 = re.compile(r"[0-9a-f]{64}")
COMMIT = re.compile(r"[0-9a-f]{40}")
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.+-]{0,254}")


class Refused(ValueError):
    """The rehearsal could not authorize these inputs."""


def need(condition, reason):
    if not condition:
        raise Refused(reason)


def fields(record, names, label):
    need(type(record) is dict and record.keys() == set(names.split()), label)


def matching(value, pattern):
    return type(value) is str and pattern.fullmatch(value) is not None


def number(value):
    return type(value) is int and 0 <= value <= 2**63 - 1


def encode(record):
    return (json.dumps(record, sort_keys=True, separators=(",", ":"), ensure_ascii=True) + "\n").encode("ascii")


def decode(raw):
    obj = json.loads(raw.decode("ascii"))
    # Re-encoding also rejects duplicate keys, alternate encodings and trailing data.
    need(encode(obj) == raw, "noncanonical record")
    return obj


@contextmanager
def regular(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        need(stat.S_ISREG(info.st_mode) and info.st_size > 0, f"invalid regular file {path}")
        yield stream, info


def read_record(path, limit=MAX_RECORD):
    with regular(path) as (stream, info):
        need(info.st_size <= limit, f"oversized record {path}")
        raw = stream.read(limit + 1)
        need(len(raw) <= limit, f"oversized record {path}")
        return raw


def openssl(args, raw, *, pass_fds=(), error):
    cp = subprocess.run(
        ["/usr/bin/openssl", *args], input=raw, capture_output=True,
        env={"PATH": "/usr/bin:/bin", "LC_ALL": "C"}, pass_fds=pass_fds, timeout=15,
    )
    need(cp.returncode == 0, error)
    return cp.stdout


def public_key(path, fingerprint):
    der = openssl(["rsa", "-pubin", "-pubout", "-outform", "DER"], read_record(path),
                  error="invalid RSA public key")
    need(hashlib.sha256(der).hexdigest() == fingerprint, "public key fingerprint")
    return der


def authenticate(raw, path, key, label):
    # Give OpenSSL the same bytes whose identities were checked above, using
    # anonymous file descriptors for its public-key and detached-signature inputs.
    with (os.fdopen(os.memfd_create("qa-public"), "w+b") as pub,
          os.fdopen(os.memfd_create("qa-signature"), "w+b") as sig):
        pub.write(key)
        sig.write(read_record(path))
        for stream in (pub, sig):
            stream.seek(0)
        openssl(["dgst", "-sha256", "-keyform", "DER",
                 "-verify", f"/proc/self/fd/{pub.fileno()}",
                 "-signature", f"/proc/self/fd/{sig.fileno()}"],
                raw, pass_fds=(pub.fileno(), sig.fileno()), error=f"{label} signature")


def decision(record, authority):
    fields(record, "scope sequence start end signer revoked commit manifest", "authority fields")
    need(record["scope"] == SCOPE, "authority scope")
    seq, start, end = (record[key] for key in ("sequence", "start", "end"))
    need(all(map(number, (seq, start, end))) and seq > 0 and 0 < end - start <= MAX_LIFETIME,
         "authority sequence or validity")
    revoked = record["revoked"]
    need(type(revoked) is list and all(matching(key, HEX256) for key in revoked) and
         revoked == sorted(set(revoked)) and authority not in revoked, "revocation entries")
    signer, commit, manifest = (record[key] for key in ("signer", "commit", "manifest"))
    if signer is None:
        need(commit is None and manifest is None, "revocation carries approval")
    else:
        need(matching(signer, HEX256) and signer != authority and signer not in revoked,
             "active signer")
        need(matching(commit, COMMIT) and matching(manifest, HEX256), "approval identity")


def load_state(directory):
    state = decode(read_record(directory / "state.json", MAX_STATE))
    names = "scope authority last_sequence verified_sequence utc_floor decision"
    enrolled = type(state) is dict and "deployment" in state
    fields(state, names + (" deployment" if enrolled else ""), "state fields")
    need(state["scope"] == SCOPE and matching(state["authority"], HEX256), "state identity")
    last, verified, utc = (state[key] for key in ("last_sequence", "verified_sequence", "utc_floor"))
    need(all(map(number, (last, verified, utc))) and verified <= last and utc > 0, "state floors")
    if state["decision"] is None:
        need(verified == last, "state initialization")
    else:
        policy = state["decision"]
        decision(policy, state["authority"])
        need(policy["sequence"] == last and policy["start"] <= utc, "state decision floor")
    if enrolled:
        check_enrollment(state)
    return state


def check_enrollment(state):
    device = state["deployment"]
    fields(device, "target observer operation", "deployment fields")
    need(matching(device["target"], HEX256) and matching(device["observer"], HEX256) and
         device["observer"] != state["authority"], "invalid deployment identity")
    operation = device["operation"]
    if operation is None:
        return
    fields(operation, "sequence manifest challenge backup preview reserved_utc result proof", "operation fields")
    need(number(operation["sequence"]) and 0 < operation["sequence"] == state["verified_sequence"] and
         number(operation["reserved_utc"]) and 0 < operation["reserved_utc"] <= state["utc_floor"] and
         all(matching(operation[k], HEX256) for k in ("manifest", "challenge", "backup", "preview")),
         "operation identity")
    if operation["sequence"] == state["last_sequence"]:
        policy = state["decision"]
        need(policy is not None and policy["manifest"] == operation["manifest"] and
             policy["signer"] != device["observer"], "operation approval")
    if operation["result"] == "pending":
        need(operation["proof"] is None, "pending with proof")
    else:
        need(operation["result"] in ("accepted", "restored") and matching(operation["proof"], HEX256),
             "operation proof")


@contextmanager
def locked(directory, *, initialize=False, read_only=False):
    # The independent QA operator controls this directory and its parents.
    fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        info = os.fstat(fd)
        need(info.st_uid == os.getuid() and stat.S_IMODE(info.st_mode) == 0o700,
             "state directory must be private and operator-owned")
        flags = (os.O_RDONLY if read_only else os.O_RDWR) | os.O_NOFOLLOW | os.O_NONBLOCK
        if initialize:
            flags |= os.O_CREAT | os.O_EXCL
            need(not os.path.lexists(directory / "state.json"), "state already exists")
        lock = os.open("state.lock", flags, 0o600, dir_fd=fd)
        try:
            info = os.fstat(lock)
            need(stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid() and
                 stat.S_IMODE(info.st_mode) == 0o600, "invalid state lock")
            fcntl.flock(lock, fcntl.LOCK_SH if read_only else fcntl.LOCK_EX)
            yield fd
        finally:
            os.close(lock)
    finally:
        os.close(fd)


def store(directory, dirfd, state):
    # The lock lives in a separate file and stays valid across replacement.
    encoded = encode(state)
    need(len(encoded) <= MAX_STATE, "state storage limit")
    with tempfile.NamedTemporaryFile(dir=directory, prefix=".state-", delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(encoded)
            stream.flush()
            os.fsync(stream.fileno())
            os.replace(temporary.name, "state.json", src_dir_fd=dirfd, dst_dir_fd=dirfd)
            os.fsync(dirfd)
        finally:
            temporary.unlink(missing_ok=True)


def initialize(directory, authority, sequence_floor, clock, *, target=None, observer=None):
    utc = clock()
    need(matching(authority, HEX256) and number(sequence_floor) and number(utc) and utc > 0,
         "invalid initial trust")
    state = {"scope": SCOPE, "authority": authority, "last_sequence": sequence_floor,
             "verified_sequence": sequence_floor, "utc_floor": utc, "decision": None}
    if target is not None or observer is not None:
        state["deployment"] = {"target": target, "observer": observer, "operation": None}
        check_enrollment(state)
    with locked(directory, initialize=True) as dirfd:
        store(directory, dirfd, state)


def observe(directory, dirfd, state, clock):
    utc = clock()
    need(number(utc) and utc >= state["utc_floor"], "trusted UTC moved backwards")
    if utc > state["utc_floor"]:
        state["utc_floor"] = utc
        store(directory, dirfd, state)
    return utc


def record_authority(directory, path, signature, key, clock):
    with locked(directory) as dirfd:
        state = load_state(directory)
        observe(directory, dirfd, state, clock)
        authority = public_key(key, state["authority"])
        raw = read_record(path)
        authenticate(raw, signature, authority, "authority")
        record = decode(raw)
        decision(record, state["authority"])
        need(record["sequence"] > state["last_sequence"], "stale authority sequence")
        utc = observe(directory, dirfd, state, clock)
        need(record["start"] <= utc < record["end"], "authority outside validity")
        if "deployment" in state:
            need(record["signer"] != state["deployment"]["observer"], "observer cannot sign releases")
        previous = state["decision"]
        if previous is not None:
            revoked = set(record["revoked"])
            need(revoked.issuperset(previous["revoked"]), "revocation removed")
            if previous["signer"] is not None and previous["signer"] != record["signer"]:
                need(previous["signer"] in revoked, "rotation must retire previous signer")
        state.update(last_sequence=record["sequence"], decision=record)
        store(directory, dirfd, state)
        return record["sequence"]


def reviewed_files(record, paths, required=ROLES):
    need(len(paths) == len(required) and {role for role, _ in paths} == required, "input roles")
    supplied = dict(paths)
    need(type(record) is list and len(record) == len(required), "manifest files")
    roles, names, inodes = set(), set(), set()
    for entry in record:
        fields(entry, "role name sha256", "file record")
        role, name, digest = (entry[key] for key in ("role", "name", "sha256"))
        need(type(role) is str and role in required and role not in roles, "manifest roles")
        need(matching(name, NAME) and name not in names and matching(digest, HEX256), "file identity")
        path = supplied[role]
        need(path.name == name, f"file name {role}")
        with regular(path) as (stream, start):
            inode = (start.st_dev, start.st_ino)
            need(inode not in inodes, "artifact aliases")
            actual = hashlib.file_digest(stream, "sha256").hexdigest()
            end = os.fstat(stream.fileno())
            need((start.st_size, start.st_ctime_ns, start.st_mtime_ns) ==
                 (end.st_size, end.st_ctime_ns, end.st_mtime_ns), f"changing artifact {role}")
            need(actual == digest, f"artifact digest {role}")
        roles.add(role)
        names.add(name)
        inodes.add(inode)


def match_local(path, expected, label):
    need(matching(expected, HEX256), f"{label} pin")
    with regular(path) as (stream, start):
        actual = hashlib.file_digest(stream, "sha256").hexdigest()
        after = os.fstat(stream.fileno())
        need((start.st_size, start.st_ctime_ns, start.st_mtime_ns) ==
             (after.st_size, after.st_ctime_ns, after.st_mtime_ns), f"changing {label}")
    need(actual == expected, f"{label} digest")


def verify(directory, path, signature, key, commit, artifacts, clock, *, reservation=None):
    with locked(directory) as dirfd:
        state = load_state(directory)
        utc = observe(directory, dirfd, state, clock)
        policy = state["decision"]
        need(policy is not None and policy["signer"] is not None, "no active approval")
        need(state["verified_sequence"] < policy["sequence"], "snapshot sequence already verified")
        need(policy["start"] <= utc < policy["end"], "approval outside validity")
        need(matching(commit, COMMIT) and commit == policy["commit"], "reviewed commit")
        raw = read_record(path)
        need(hashlib.sha256(raw).hexdigest() == policy["manifest"], "approved manifest digest")
        signer = public_key(key, policy["signer"])
        authenticate(raw, signature, signer, "snapshot")
        record = decode(raw)
        fields(record, "scope sequence commit files", "manifest fields")
        need(record["scope"] == SCOPE and type(record["sequence"]) is int and
             record["sequence"] == policy["sequence"] and record["commit"] == commit, "manifest identity")
        device = state.get("deployment")
        need((device is None) == (reservation is None), "wrong enrollment mode")
        if device is not None:
            need(device["observer"] not in policy["revoked"], "observer revoked")
            previous = device["operation"]
            need(previous is None or previous["result"] != "pending", "unresolved deployment")
            target, backup, backup_sha, preview, preview_sha = reservation
            need(target == device["target"], "wrong target")
            match_local(backup, backup_sha, "backup")
            match_local(preview, preview_sha, "preview")
        reviewed_files(record["files"], artifacts, ROLES if device is None else DEPLOYMENT_ROLES)
        utc = observe(directory, dirfd, state, clock)
        need(utc < policy["end"], "approval expired during verification")
        state["verified_sequence"] = policy["sequence"]
        receipt = {"scope": SCOPE, "sequence": policy["sequence"], "verified_utc": utc, "commit": commit,
                   "manifest": policy["manifest"], "authority": state["authority"], "signer": policy["signer"]}
        if device is not None:
            device["operation"] = {"sequence": policy["sequence"], "manifest": policy["manifest"],
                                   "challenge": os.urandom(32).hex(), "backup": backup_sha, "preview": preview_sha,
                                   "reserved_utc": utc, "result": "pending", "proof": None}
            check_enrollment(state)
            receipt["deployment"] = device
        store(directory, dirfd, state)
        return receipt


def finish(directory, path, signature, key, evidence, clock):
    """An independent observer attests to cold boot or verified backup recovery."""
    with locked(directory) as dirfd:
        state = load_state(directory)
        observe(directory, dirfd, state, clock)
        device = state.get("deployment")
        need(device is not None and device["operation"] is not None, "no deployment")
        operation = device["operation"]
        need(operation["result"] == "pending", "deployment already closed")
        policy = state["decision"]
        need(device["observer"] not in policy["revoked"], "observer revoked")
        raw = read_record(path)
        authenticate(raw, signature, public_key(key, device["observer"]), "observer")
        outcome = decode(raw)
        fields(outcome, "scope reservation result evidence observed_utc", "outcome fields")
        need(outcome["scope"] == OUTCOME and
             outcome["reservation"] == hashlib.sha256(encode(device)).hexdigest(), "wrong reservation")
        result = outcome["result"]
        need(result in ("accepted", "restored"), "invalid result")
        match_local(evidence, outcome["evidence"], "observation")
        utc = observe(directory, dirfd, state, clock)
        observed = outcome["observed_utc"]
        need(number(observed) and operation["reserved_utc"] <= observed <= utc, "observation time")
        if result == "accepted":
            need(policy["sequence"] == operation["sequence"] and utc < policy["end"],
                 "approval expired or superseded")
        operation.update(result=result, proof=hashlib.sha256(raw).hexdigest())
        store(directory, dirfd, state)
        return {"sequence": operation["sequence"], "result": result, "proof": operation["proof"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state-dir", required=True, type=Path)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("status")
    init = sub.add_parser("init")
    init.add_argument("--authority-sha256", required=True)
    init.add_argument("--sequence-floor", required=True, type=int)
    init.add_argument("--target-sha256")
    init.add_argument("--observer-sha256")
    for command in ("record", "verify", "reserve", "finish"):
        cmd = sub.add_parser(command)
        for arg in ("record", "signature", "public_key"):
            cmd.add_argument(arg, type=Path)
        if command == "finish":
            cmd.add_argument("--evidence", required=True, type=Path)
        if command == "reserve":
            cmd.add_argument("--target-sha256", required=True)
            for item in ("backup", "preview"):
                cmd.add_argument("--" + item, type=Path, required=True)
                cmd.add_argument("--" + item + "-sha256", required=True)
        if command in ("verify", "reserve"):
            cmd.add_argument("--commit", required=True)
            cmd.add_argument("--artifact", action="append", nargs=2, default=[], metavar=("ROLE", "PATH"))
    args = parser.parse_args()

    def host_utc():
        return time.time_ns() // 10**9

    try:
        if args.command == "status":
            # Crash recovery only. This snapshot cannot authorize another attempt.
            with locked(args.state_dir, read_only=True):
                snapshot = load_state(args.state_dir)
            print(encode(snapshot).decode("ascii"), end="")
        elif args.command == "init":
            initialize(args.state_dir, args.authority_sha256, args.sequence_floor, host_utc,
                       target=args.target_sha256, observer=args.observer_sha256)
        elif args.command == "record":
            print(record_authority(args.state_dir, args.record, args.signature, args.public_key, host_utc))
        elif args.command == "finish":
            receipt = finish(args.state_dir, args.record, args.signature, args.public_key, args.evidence, host_utc)
            print(encode(receipt).decode("ascii"), end="")
        else:
            reservation = None
            if args.command == "reserve":
                reservation = (args.target_sha256, args.backup, args.backup_sha256, args.preview, args.preview_sha256)
            artifacts = [(role, Path(path)) for role, path in args.artifact]
            receipt = verify(args.state_dir, args.record, args.signature, args.public_key,
                             args.commit, artifacts, host_utc, reservation=reservation)
            print(encode(receipt).decode("ascii"), end="")
    except (OSError, ValueError, RecursionError, subprocess.SubprocessError) as exc:
        parser.exit(1, f"QA release binding refused ({exc})\n")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Exercise the shipped BE550 updater in a QEMU chroot with mock NAND devices."""

import argparse
import concurrent.futures
import copy
from dataclasses import dataclass, replace
import hashlib
import io
import os
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile


BOARD_DIR = "sysupgrade-tplink_archer-be550-v1"
COMPONENTS = (f"{BOARD_DIR}/kernel", f"{BOARD_DIR}/root")
BACKUP_CONTENTS = b"config system\n\toption hostname 'offline-qa'\n"
APPLETS = (
    "ash", "awk", "basename", "cat", "cmp", "cp", "cut", "dd", "dirname", "find",
    "grep", "head", "hexdump", "ls", "mkdir", "mktemp", "mv", "readlink", "rm",
    "rmdir", "sed", "sh", "sha256sum", "sort", "tar", "tr", "wc",
)


@dataclass(frozen=True)
class Case:
    name: str
    active: int = 0
    layout: str = "oem"
    fault: str = ""
    args: str = ""
    image: str = "valid"
    mode: str = "upgrade"
    backup: bool = True
    allow_commit: bool = False
    succeeds: bool = False
    required: tuple = ()
    forbidden: tuple = ()


def make_mutation(source, dest, mutation):
    if mutation == "truncated":
        dest.write_bytes(source.read_bytes()[:2000])
        return
    with tarfile.open(source) as inp, tarfile.open(dest, "w") as out:
        for member in inp:
            if not member.isfile():
                out.addfile(member)
                continue
            if mutation == "missing-root" and member.name == COMPONENTS[1]:
                continue
            data = inp.extractfile(member).read()
            if member.name == COMPONENTS[1] and mutation == "empty-root":
                data = b""
            if member.name == COMPONENTS[1] and mutation == "wrong-squashfs":
                data = b"BAD!" + data[4:]
            if member.name == COMPONENTS[0] and mutation == "wrong-fit":
                data = b"BAD!" + data[4:]
            if member.name == COMPONENTS[0] and mutation == "truncated-fit":
                data = data[:40]
            if member.name == COMPONENTS[1] and mutation == "truncated-squashfs":
                data = data[:96]
            if member.name.endswith("/CONTROL") and mutation == "wrong-board":
                data = b"BOARD=unrelated-board\n"
            edited = copy.copy(member)
            edited.size = len(data)
            out.addfile(edited, io.BytesIO(data))
            if mutation == "duplicate-root" and member.name == COMPONENTS[1]:
                out.addfile(edited, io.BytesIO(data))


def install_template(template, root, source, qa):
    for folder in ("bin", "lib/upgrade", "audit", "dev", "tmp", "proc", "sys/class/ubi"):
        (template / folder).mkdir(parents=True, exist_ok=True)
    shutil.copy2(root / "bin/busybox", template / "audit/busybox")
    shutil.copy2(shutil.which("qemu-aarch64-static"), template / "audit/qemu")
    subprocess.run(
        ["cc", "-O2", "-static", "-o", template / "audit/host-applet", qa / "host-applet.c"],
        check=True,
    )
    shutil.copy2(qa / "upgrade-fixture.sh", template / "audit/upgrade-fixture.sh")
    shutil.copy2(root / "lib/functions.sh", template / "lib/functions.sh")
    for file in ("common.sh", "nand.sh", "platform.sh", "be550.sh"):
        upgrade_file = source / file
        if upgrade_file.is_file():
            shutil.copy2(upgrade_file, template / "lib/upgrade" / file)
    for candidate in ("be550.sh", "platform.sh", "nand.sh"):
        fixture_file = template / "lib/upgrade" / candidate
        if fixture_file.is_file():
            digest = hashlib.sha256(fixture_file.read_bytes()).hexdigest()
            print(f"Script {candidate} SHA-256 {digest}", flush=True)
    for loader in (root / "lib").glob("ld-musl-aarch64*"):
        shutil.copy2(loader.resolve(), template / "lib" / loader.name)
    for library in ("libc.so", "libgcc_s.so.1"):
        if (root / "lib" / library).is_file():
            shutil.copy2((root / "lib" / library).resolve(), template / "lib" / library)
    for name in APPLETS:
        (template / "bin" / name).symlink_to("/audit/host-applet")
    for file in ("dev/null", "audit/mock-hardware"):
        (template / file).touch()


def prepare_fixture(fixture, case, image):
    tags = ("rootfs", "rootfs_1")
    active_mtd = 12 + case.active
    target_mtd = 13 - case.active
    boot_index = 1 - case.active if case.layout == "env-mismatch" else case.active
    (fixture / "audit/boot-selector").write_text(f"{boot_index}\n")
    default_args = f"ubi.mtd={tags[case.active]} root=/dev/ubiblock0_1"
    case_args = case.args or default_args
    (fixture / "proc/cmdline").write_text(f"console=ttyMSM0,115200 {case_args}\n")
    partitions = [
        (12, "rootfs"),
        (13, "rootfs_1"),
    ]
    if case.layout == "raw-kernel-alias":
        partitions.append((20, "kernel"))
    if case.layout == "missing-target":
        partitions = [(idx, part) for idx, part in partitions if idx != target_mtd]
    if case.layout == "missing-active":
        partitions = [(idx, part) for idx, part in partitions if idx != active_mtd]
    if case.layout == "aliased-mtd":
        partitions = [(active_mtd if idx == target_mtd else idx, part) for idx, part in partitions]
    if case.layout == "duplicate-target":
        partitions.append((18, tags[1 - case.active]))
    (fixture / "proc/mtd").write_text(
        'dev:    size   erasesize  name\n'
        + "".join(f'mtd{idx}: 02f00000 00020000 "{name}"\n' for idx, name in partitions)
    )
    sys_ubi = fixture / "sys/class/ubi"
    (sys_ubi / "ubi0").mkdir()
    mounted_mtd = target_mtd if case.layout == "mounted-mismatch" else active_mtd
    (sys_ubi / "ubi0/mtd_num").write_text(f"{mounted_mtd}\n")

    (fixture / "dev/ubi0_1").write_text("active root must stay intact\n")
    if case.layout != "unattached":
        (sys_ubi / "ubi1").mkdir()
        (sys_ubi / "ubi1/mtd_num").write_text(f"{target_mtd}\n")
        (fixture / "dev/ubi1").touch()
        if case.layout == "openwrt":
            names = ("kernel", "rootfs", "rootfs_data")
        elif case.layout == "wrong-volumes":
            names = ("reserve", "ubi_rootfs")
        else:
            names = ("kernel", "ubi_rootfs")
        for index, name in enumerate(names):
            volume = f"ubi1_{index}"
            (sys_ubi / volume).mkdir()
            (sys_ubi / volume / "name").write_text(f"{name}\n")
            (fixture / "dev" / volume).write_text("previous inactive volume\n")

    if case.backup:
        with tarfile.open(fixture / "tmp/sysupgrade.tgz", "w:gz") as backup:
            entry = tarfile.TarInfo("etc/config/system")
            entry.size = len(BACKUP_CONTENTS)
            backup.addfile(entry, io.BytesIO(BACKUP_CONTENTS))
    try:
        os.link(image, fixture / "tmp/test-image")
    except OSError:
        shutil.copyfile(image, fixture / "tmp/test-image")
    return boot_index, target_mtd


def run_case(case, work, template, images, expected_hashes, legacy):
    fixture = work / case.name
    shutil.copytree(template, fixture, symlinks=True, copy_function=os.link)
    (fixture / "dev/null").unlink()
    (fixture / "dev/null").touch()
    start_idx, target_mtd = prepare_fixture(fixture, case, images[case.image])
    env = os.environ.copy()
    env.update(FAULT=case.fault, MOCK_TARGET_MTD=str(target_mtd))
    result = subprocess.run(
        [
            "/usr/bin/unshare", "-Urnm", "/usr/sbin/chroot", str(fixture),
            "/audit/qemu", "/audit/busybox", "ash", "/audit/upgrade-fixture.sh", case.mode,
        ],
        env=env, capture_output=True, text=True, timeout=30,
    )
    trace_file = fixture / "audit/trace"
    trace = trace_file.read_text().splitlines() if trace_file.exists() else []
    selector = (fixture / "audit/boot-selector").read_text().strip()
    untouched = (fixture / "dev/ubi0_1").read_text() == "active root must stay intact\n"
    details = f"{case.name}: rc={result.returncode} selector={selector} trace={' | '.join(trace)}"
    try:
        assert (result.returncode == 0) == case.succeeds, "unexpected return status"
        assert untouched and not any(e.startswith("forbidden ") for e in trace), "active device or unexpected raw hardware used"
        for marker in case.required:
            assert marker in trace, f"missing event {marker}"
        for marker in case.forbidden:
            assert marker not in trace, f"unexpected event {marker}"
        commits = [e for e in trace if e.startswith("selector ")]
        assert bool(commits) == case.allow_commit and len(commits) <= 1, "unexpected boot selector write"
        if case.mode == "check":
            assert not trace, "preflight mutated devices"
        if case.allow_commit:
            event = f"selector tp_boot_idx {1 - case.active}"
            assert commits == [event], "wrong inactive slot selected"
            if not legacy:
                phases = ["write rootfs", "readback rootfs", "write kernel", "readback kernel"]
                if case.backup:
                    phases += ["restore mount", "restore unmount"]
                phases += ["sync", event]
                ordering = [trace.index(phase) for phase in phases]
                assert ordering == sorted(ordering), "selector stage ordering violated"
                for volume, expected in zip(("ubi1_0", "ubi1_1"), expected_hashes):
                    actual = hashlib.sha256((fixture / "dev" / volume).read_bytes()).hexdigest()
                    assert actual == expected, f"payload mismatch for {volume}"
                if case.backup:
                    with tarfile.open(fixture / "audit/restored-config") as config:
                        assert config.extractfile("etc/config/system").read() == BACKUP_CONTENTS
        should_switch = case.allow_commit and case.fault not in ("env-write", "env-nochange")
        assert selector == str(1 - case.active if should_switch else start_idx), "incorrect persisted selector"
    except AssertionError as err:
        return False, f"FAIL {details}\n{err}\n{result.stdout}{result.stderr}"
    return True, f"PASS {details}"


def scenarios():
    valid = [
        Case("stock-inactive-from-slot0", allow_commit=True, succeeds=True, required=("remove ubi_rootfs",)),
        Case("stock-inactive-from-slot1", active=1, allow_commit=True, succeeds=True, required=("remove ubi_rootfs",)),
        Case("openwrt-inactive-clean", layout="openwrt", backup=False, allow_commit=True, succeeds=True,
             forbidden=("remove ubi_rootfs", "restore mount")),
        Case("blank-inactive-reformatted", layout="unattached", fault="blank", allow_commit=True, succeeds=True,
             required=("format /dev/mtd13", "create rootfs_data")),
        Case("good-preflight", mode="check", succeeds=True),
        Case("raw-kernel-label-alias", layout="raw-kernel-alias", allow_commit=True, succeeds=True),
    ]
    failed_writes = [
        Case("root-write-failure", fault="root-write", required=("write rootfs",), forbidden=("write kernel",)),
        Case("root-write-failure-slot1", active=1, fault="root-write", required=("write rootfs",), forbidden=("write kernel",)),
        Case("kernel-write-failure", fault="kernel-write", required=("write kernel",), forbidden=("restore mount",)),
        Case("kernel-write-failure-slot1", active=1, fault="kernel-write", required=("write kernel",), forbidden=("restore mount",)),
        Case("both-writes-failure", fault="both-write", required=("write rootfs",), forbidden=("write kernel",)),
        Case("root-readback-corruption", fault="bad-root", required=("readback rootfs",), forbidden=("write kernel",)),
        Case("kernel-readback-corruption", fault="bad-kernel", required=("readback kernel",), forbidden=("restore mount",)),
        Case("root-readback-short", fault="short-root", required=("readback rootfs",), forbidden=("write kernel",)),
        Case("missing-inactive-slot0", layout="missing-target", forbidden=("create kernel", "write rootfs")),
        Case("missing-inactive-slot1", active=1, layout="missing-target", forbidden=("create kernel", "write rootfs")),
        Case("missing-active-slot", layout="missing-active", forbidden=("create kernel",)),
        Case("two-slots-same-mtd", layout="aliased-mtd", forbidden=("create kernel",)),
        Case("duplicate-inactive-mtd-label", layout="duplicate-target", forbidden=("create kernel",)),
        Case("bootarg-missing", args="root=/dev/ubiblock0_1", forbidden=("create kernel",)),
        Case("bootarg-empty", args="ubi.mtd= ubi.mtd=rootfs", forbidden=("create kernel",)),
        Case("bootarg-duplicated", args="ubi.mtd=rootfs ubi.mtd=rootfs", forbidden=("create kernel",)),
        Case("bootarg-conflicts", args="ubi.mtd=rootfs ubi.mtd=rootfs_1", forbidden=("create kernel",)),
        Case("bootarg-invalid", args="ubi.mtd=rootfs_1extra", forbidden=("create kernel",)),
        Case("mounted-ubi-mismatch", layout="mounted-mismatch", forbidden=("create kernel",)),
        Case("env-mismatch", layout="env-mismatch", forbidden=("create kernel",)),
        Case("env-unreadable", fault="env-read", forbidden=("create kernel",)),
        Case("oem-volume-removal-failure", fault="oem-remove", required=("remove ubi_rootfs",), forbidden=("create kernel",)),
        Case("ubi-attach-failure", layout="unattached", fault="attach", required=("attach 13",), forbidden=("create kernel",)),
        Case("ubi-format-failure", layout="unattached", fault="format", required=("format /dev/mtd13",), forbidden=("create kernel",)),
        Case("create-volume-failure", fault="create", required=("create kernel",), forbidden=("write rootfs",)),
        Case("wrong-volume-ids", layout="wrong-volumes", required=("create rootfs_data",), forbidden=("write rootfs",)),
        Case("restore-mount-failure", fault="restore-mount", required=("restore mount",), forbidden=("restore unmount",)),
        Case("restore-unmount-failure", fault="restore-unmount", required=("restore unmount",)),
        Case("sync-failure", fault="sync", required=("restore unmount", "sync")),
        Case("boot-selector-write-failure", fault="env-write", allow_commit=True),
        Case("boot-selector-readback-mismatch", fault="env-nochange", allow_commit=True),
    ]
    mutations = ("missing-root", "empty-root", "wrong-squashfs", "wrong-fit", "truncated-fit", "truncated-squashfs", "wrong-board", "duplicate-root", "truncated", "factory")
    invalid = [
        Case(f"{mode}-{mutation}", image=mutation, mode=mode, forbidden=("create kernel", "write rootfs"))
        for mode in ("check", "upgrade")
        for mutation in mutations
    ]
    return valid + failed_writes + invalid


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, help="SquashFS extracted from the candidate factory image")
    parser.add_argument("sysupgrade", type=Path)
    parser.add_argument("factory", type=Path)
    parser.add_argument("--source-overrides", type=Path, help="Optional development-stage fixture scripts")
    parser.add_argument("--legacy", action="store_true", help="Expect the previous image to exhibit the failure")
    parser.add_argument("--workers", type=int, default=3)
    args = parser.parse_args()
    qa = Path(__file__).resolve().parent
    if args.legacy:
        cases = [
            Case(f"legacy-{fault}", fault=fault, allow_commit=True, succeeds=True,
                 required=("write rootfs", "write kernel"))
            for fault in ("root-write", "kernel-write", "both-write")
        ]
    else:
        cases = scenarios()
    with tempfile.TemporaryDirectory(prefix="be550-upgrade-fixtures.") as temp:
        work = Path(temp)
        template = work / "template"
        install_template(template, args.root, args.source_overrides or args.root / "lib/upgrade", qa)
        images = {"valid": args.sysupgrade.resolve(), "factory": args.factory.resolve()}
        for mutation in sorted({case.image for case in cases} - set(images)):
            destination = work / f"{mutation}.tar"
            make_mutation(args.sysupgrade, destination, mutation)
            images[mutation] = destination
        with tarfile.open(args.sysupgrade) as upgrade:
            expected_hashes = [hashlib.sha256(upgrade.extractfile(member).read()).hexdigest() for member in COMPONENTS]
        with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as executor:
            jobs = [
                executor.submit(run_case, case, work, template, images, expected_hashes, args.legacy)
                for case in cases
            ]
            results = [job.result() for job in jobs]
        for _, message in results:
            print(message)
        failures = [message for ok, message in results if not ok]
        print(f"{len(results) - len(failures)}/{len(results)} fault-test cases passed")
        return bool(failures)


if __name__ == "__main__":
    raise SystemExit(main())

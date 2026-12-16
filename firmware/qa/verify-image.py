#!/usr/bin/env python3
"""Verify the stock-web wrapper, exact NAND payload, FIT, squashfs and radios."""

import argparse
from hashlib import md5, new, sha256
import json
import lzma
from pathlib import Path
import re
from struct import unpack_from
from subprocess import check_output, run
import tarfile
import zlib


PEB_SIZE = 128 * 1024
SLOT_LEN = 47 * 1024 * 1024
IMAGE_LIMIT = 43008 * 1024
VTABLE_ID = 0x7FFFEFFF
RECORD_LEN = 172
SUPPORT_ENTRY = rb"\{product_name:([^,]+),product_ver:([^,]+),special_id:([0-9A-Fa-f]+)\}"
RADIO_PATH = "lib/firmware/ath12k/QCN9274/hw2.0/"
BOARD = "tplink,archer-be550-v1"
REGIONS = b"55530000 43410000 45550000 41550000 4A500000 41530000 53470000 4B520000 494E0000".split()


def assert_ubi_crc(data, offset, subject):
    expected = unpack_from(">I", data, offset)[0]
    assert (zlib.crc32(data[:offset]) ^ 0xFFFFFFFF) == expected, subject


def check_wrapper(factory, stock, work, build):
    blob = factory.read_bytes()
    length, digest = unpack_from(">I16s", blob)
    checksum_seed = bytes.fromhex("7a2b15ed9b98596de504ab44ac2a9f4e")
    assert length == len(blob)
    assert md5(checksum_seed + blob[20:]).digest() == digest, "factory container checksum"
    run(
        ["python3", build / "scripts/tplink-mkimage-2023.py", "--extract", factory],
        cwd=work, check=True,
    )
    support = (work / "support-list.bin").read_bytes()
    assert support.startswith(b"SupportList:\r\n")
    actual = re.findall(SUPPORT_ENTRY, support)
    reference = [(b"Archer BE550", b"1.0.0", region) for region in REGIONS]
    if stock is not None:
        assert sorted(reference) == sorted(re.findall(SUPPORT_ENTRY, (stock / "image/support-list.txt").read_bytes()))
    assert len(actual) == len(set(actual)) == 9 and sorted(actual) == sorted(reference), actual
    assert len((work / "soft-version.bin").read_bytes()) == 16
    ubi = (work / "rootfs.ubi.bin").read_bytes()
    assert blob.endswith(ubi)
    assert 0 < len(ubi) <= IMAGE_LIMIT <= SLOT_LEN
    print(f"Factory wrapper SHA-256 {sha256(blob).hexdigest()} ({length:,} bytes)")
    print(f"Nine stock model-region records match. UBI SHA-256 {sha256(ubi).hexdigest()}")
    return ubi


def check_ubi(raw):
    assert len(raw) % PEB_SIZE == 0
    blocks = {}
    sequence_nums = set()
    for offset in range(0, len(raw), PEB_SIZE):
        block = raw[offset:offset + PEB_SIZE]
        ec = block[:64]
        assert ec[:5] == b"UBI#\x01", f"unexpected EC header at {offset}"
        assert_ubi_crc(ec, 60, ("EC", offset))
        vid_off, data_off, image_seq = unpack_from(">3I", ec, 16)
        assert (vid_off, data_off) == (2048, 4096)
        sequence_nums.add(image_seq)
        vid = block[vid_off:vid_off + 64]
        assert vid[:5] == b"UBI!\x01", f"unexpected VID header at {offset}"
        assert_ubi_crc(vid, 60, ("VID", offset))
        vol_id, leb = unpack_from(">2I", vid, 8)
        data_len, _, _, crc = unpack_from(">4I", vid, 20)
        data = block[data_off:]
        assert 0 <= data_len <= len(data)
        if vid[5] == 2:
            assert (zlib.crc32(data[:data_len]) ^ 0xFFFFFFFF) == crc
        assert (vol_id, leb) not in blocks, (vol_id, leb)
        blocks[(vol_id, leb)] = data
    assert len(sequence_nums) == 1
    assert {key[0] for key in blocks} == {VTABLE_ID, 0, 1}
    assert {key[1] for key in blocks if key[0] == VTABLE_ID} == {0, 1}
    vtable = blocks[(VTABLE_ID, 0)]
    assert vtable == blocks[(VTABLE_ID, 1)]
    volumes = {}
    for vol_id in range(128):
        offset = vol_id * RECORD_LEN
        record = vtable[offset:offset + RECORD_LEN]
        assert_ubi_crc(record, RECORD_LEN - 4, f"volume-table record {vol_id}")
        reserved, align, pad, kind, update_marker, name_len = unpack_from(">IIIBBH", record)
        if reserved:
            assert 0 < name_len <= 127 and (align, pad, kind, update_marker) == (1, 0, 1, 0)
            name = record[16:16 + name_len].decode("ascii")
            volumes[vol_id] = name, reserved, record[144]
    assert {vol_id: name for vol_id, (name, _, _) in volumes.items()} == {
        0: "kernel", 1: "rootfs", 2: "rootfs_data",
    }
    assert volumes[2][2] == 1, "rootfs_data must autoresize"

    def join_volume(vol_id):
        lebs = sorted(leb for vol, leb in blocks if vol == vol_id)
        assert lebs == list(range(len(lebs)))
        assert volumes[vol_id][1] >= len(lebs)
        return b"".join(blocks[(vol_id, leb)] for leb in lebs)

    print(f"{len(raw) // PEB_SIZE} of {SLOT_LEN // PEB_SIZE} physical eraseblocks")
    print(f"Both volume tables and all EC/VID CRCs verified. Volumes {volumes}")
    return join_volume(0), join_volume(1)


def fdt_get(fit, kind, node, prop):
    return check_output(["fdtget", "-t", kind, fit, node, prop], text=True).strip()


def check_fit(work, fit_path, kernel_version):
    config = fdt_get(fit_path, "s", "/configurations", "default")
    assert config == "config@al02-c11"
    config_node = f"/configurations/{config}"
    props = check_output(["fdtget", "-l", fit_path, "/images"], text=True).splitlines()
    names = {}
    for logical, entry_type in (("kernel", "kernel"), ("fdt", "flat_dt")):
        node = fdt_get(fit_path, "s", config_node, logical)
        base = f"/images/{node}"
        assert fdt_get(fit_path, "s", base, "type") == entry_type
        output = work / (logical + ".data")
        run(
            ["dumpimage", "-T", "flat_dt", "-p", str(props.index(node)), "-o", output, fit_path],
            check=True, stdout=-1,
        )
        blob = output.read_bytes()
        seen_hashes = set()
        for hash_node in check_output(["fdtget", "-l", fit_path, base], text=True).splitlines():
            if not hash_node.startswith("hash"):
                continue
            path = base + "/" + hash_node
            algorithm = fdt_get(fit_path, "s", path, "algo")
            expected = bytes(int(value, 16) for value in fdt_get(fit_path, "bx", path, "value").split())
            actual = zlib.crc32(blob).to_bytes(4, "big") if algorithm == "crc32" else new(algorithm, blob).digest()
            assert expected == actual, (logical, algorithm)
            seen_hashes.add(algorithm)
        assert len(seen_hashes) >= 2
        if logical == "kernel":
            assert fdt_get(fit_path, "s", base, "arch") == "arm64"
            assert fdt_get(fit_path, "s", base, "compression") == "lzma"
            assert fdt_get(fit_path, "x", base, "load") == fdt_get(fit_path, "x", base, "entry") == "41000000"
            kernel = lzma.decompress(blob, format=lzma.FORMAT_ALONE)
            assert kernel[0x38:0x3C] == b"ARM\x64"
            assert f"Linux version {kernel_version} ".encode() in kernel
        names[logical] = output
    dtb = names["fdt"]
    assert BOARD in fdt_get(dtb, "s", "/", "compatible").split()
    assert "root=/dev/ubiblock0_1" in fdt_get(dtb, "s", "/chosen", "bootargs-append").split()
    source = check_output(["dtc", "-q", "-I", "dtb", "-O", "dts", dtb], text=True)
    (work / "be550.dts").write_text(source)
    assert source.count('qcom,calibration-variant = "TP-Link-Archer-BE550-v1"') == 2
    assert 'pci17cb,1109' in source and 'qcom,ipq9574-wifi' in source
    print(f"FIT {config}, Linux {kernel_version}, matching NAND root and radio DT entries")


def check_sysupgrade(sysupgrade, build, work, fit, squash):
    prefix = "sysupgrade-tplink_archer-be550-v1"
    with tarfile.open(sysupgrade) as archive:
        assert archive.getnames() == [prefix, f"{prefix}/CONTROL", f"{prefix}/kernel", f"{prefix}/root"]
        assert archive.extractfile(f"{prefix}/CONTROL").read() == b"BOARD=tplink_archer-be550-v1\n"
        assert archive.extractfile(f"{prefix}/kernel").read() == fit
        tar_root = archive.extractfile(f"{prefix}/root").read()
        assert tar_root[:len(squash)] == squash
        assert set(tar_root[len(squash):]) <= {0}
    metadata = work / "sysupgrade.json"
    run([build / "staging_dir/host/bin/fwtool", "-i", metadata, sysupgrade], check=True)
    info = json.loads(metadata.read_bytes())
    assert info["supported_devices"] == [BOARD]
    assert info["version"]["target"] == "qualcommbe/ipq95xx"
    print(f"Sysupgrade SHA-256 {sha256(sysupgrade.read_bytes()).hexdigest()}")
    print("Sysupgrade FIT and filesystem payload match factory exactly. Device metadata verified.")


def decode_tlvs(data, magic):
    assert data.startswith(magic)
    offset = (len(magic) + 3) & ~3
    entries = {}
    while offset < len(data):
        tag, size = unpack_from("<II", data, offset)
        offset += 8
        assert tag not in entries and offset + size <= len(data)
        entries[tag] = data[offset:offset + size]
        offset += (size + 3) & ~3
    assert offset == len(data)
    return entries


def verify_radio(squash_path, stock, build):
    def root_cat(path):
        return check_output(["unsquashfs", "-cat", squash_path, path])

    wifi = stock / "rootfs/lib/firmware/IPQ9574/WIFI_FW/qcn9224"
    firmware = root_cat(RADIO_PATH + "firmware-2.bin")
    fw = decode_tlvs(firmware, b"QCOM-ATH12K-FW\0")
    assert set(fw) == {0, 1, 2, 3, 4}
    assert fw[1] == b"\x03"
    assert fw[2] == fw[4] == (wifi / "amss_dualmac.bin").read_bytes()
    assert fw[3] == (wifi / "m3.bin").read_bytes()
    assert firmware == (build / "files" / RADIO_PATH / "firmware-2.bin").read_bytes()
    board = root_cat(RADIO_PATH + "board-2.bin")
    assert board == (build / "files" / RADIO_PATH / "board-2.bin").read_bytes()
    sections = decode_tlvs(board, b"QCA-ATH12K-BOARD\0")
    assert set(sections) == {0, 1}
    bdf = decode_tlvs(sections[0], b"")
    regdb = decode_tlvs(sections[1], b"")
    assert bdf[0].rstrip(b"\0") == b"bus=pci,qmi-chip-id=0,qmi-board-id=255,variant=TP-Link-Archer-BE550-v1"
    assert regdb[0].rstrip(b"\0") == b"bus=pci,qmi-chip-id=0,qmi-board-id=255"
    assert bdf[1] == (wifi / "bdwlan.b1006").read_bytes()
    assert regdb[1] == (wifi / "regdb.bin").read_bytes()
    print(f"5/6 GHz API2 container matches signed stock payloads. SHA-256 {sha256(firmware).hexdigest()}")
    print(f"5/6 GHz board and regulatory blobs match stock. SHA-256 {sha256(board).hexdigest()}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("factory", "raw_ubi", "sysupgrade", "build", "work"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--stock", type=Path, help="Verify exact 5/6 GHz files against your extracted stock image")
    parser.add_argument("--kernel", default="6.18.66")
    args = parser.parse_args()
    work = args.work.resolve()
    work.mkdir(parents=True, exist_ok=True)
    build = args.build.resolve()
    stock = args.stock.resolve() if args.stock else None
    raw = check_wrapper(args.factory.resolve(), stock, work, build)
    assert raw == args.raw_ubi.read_bytes(), "wrapper changed the packaged UBI bytes"
    fit_volume, root_volume = check_ubi(raw)
    fit_len = unpack_from(">I", fit_volume, 4)[0]
    squash_len = unpack_from("<Q", root_volume, 40)[0]
    assert len(fit_volume) > fit_len > 64 and len(root_volume) > squash_len > 96
    assert fit_volume[:4] == b"\xd0\x0d\xfe\xed" and root_volume[:4] == b"hsqs"
    assert set(fit_volume[fit_len:]) == set(root_volume[squash_len:]) == {255}
    fit, squash = fit_volume[:fit_len], root_volume[:squash_len]
    fit_path, squash_path = work / "factory.fit", work / "factory.squashfs"
    fit_path.write_bytes(fit)
    squash_path.write_bytes(squash)
    print(f"FIT SHA-256 {sha256(fit).hexdigest()}")
    print(f"SquashFS SHA-256 {sha256(squash).hexdigest()}")
    check_fit(work, fit_path, args.kernel)
    check_sysupgrade(args.sysupgrade.resolve(), build, work, fit, squash)
    if stock:
        verify_radio(squash_path, stock, build)
    else:
        files = check_output(["unsquashfs", "-ls", squash_path], text=True).splitlines()
        for file in files:
            assert not re.search(r"ath12k/QCN9274/hw2\.0/(?:board-2|firmware-2)\.bin(?:\.zst)?$", file), file
        print("Public image omits the stock 5/6 GHz board and firmware files.")


if __name__ == "__main__":
    main()

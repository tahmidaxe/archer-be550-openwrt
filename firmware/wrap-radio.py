#!/usr/bin/env python3
"""Assemble OpenWrt's QCN9274 containers from owner-supplied stock components."""

import argparse
from hashlib import sha256
from pathlib import Path
from struct import pack


STOCK_DIGESTS = {
    "amss_dualmac.bin": "cdcd14150b0023588bd8f7c7951fa5498b3a4a1e962384697940b6453bb02305",
    "m3.bin": "e8f084f73cdb0a0f8bf26f8d7f44d7b575b96dd2f64d78577ed92316aeaca7d0",
    "bdwlan.b1006": "69a346c9bc4b5aa011fbf04f876591117b234d677a7bff0ea091c535290f8588",
    "regdb.bin": "c5c8b1bdffec70582f6ea7a4459699d78d710c21d8c393ceef62a70373893250",
}
OUTPUT_DIGESTS = {
    "board-2.bin": "62c7fc255a3a14775e08d4d4e2bbe95038e702500fa7d7c500957ab4fd705c0c",
    "firmware-2.bin": "6f819ff72f76a7553816e7a88409d2ee905006795306e3f256d13f0819b65d6f",
}


def align(value, fill):
    return value + fill * (-len(value) % 4)


def entry(tag, value, fill):
    return pack("<II", tag, len(value)) + align(value, fill)


def matches(name, data, expected):
    if sha256(data).hexdigest() != expected:
        raise SystemExit(f"Digest mismatch: {name}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stock_components", type=Path)
    parser.add_argument("output_directory", type=Path)
    args = parser.parse_args()

    parts = {}
    for name, digest in STOCK_DIGESTS.items():
        data = (args.stock_components / name).read_bytes()
        matches(name, data, digest)
        parts[name] = data

    amss = parts["amss_dualmac.bin"]
    firmware = align(b"QCOM-ATH12K-FW\0", b"w") + b"".join(
        entry(tag, data, b"w")
        for tag, data in [
            (0, bytes.fromhex("c3146c6a")),
            (3, parts["m3.bin"]),
            (2, amss),
            (4, amss),
            (1, b"\x03"),
        ]
    )
    chip = b"bus=pci,qmi-chip-id=0,qmi-board-id=255"
    variant = chip + b",variant=TP-Link-Archer-BE550-v1"
    board_data = entry(0, variant, b"m") + entry(1, parts["bdwlan.b1006"], b"m")
    reg_data = entry(0, chip, b"m") + entry(1, parts["regdb.bin"], b"m")
    board = (
        align(b"QCA-ATH12K-BOARD\0", b"m")
        + entry(0, board_data, b"m")
        + entry(1, reg_data, b"m")
    )

    outputs = {"board-2.bin": board, "firmware-2.bin": firmware}
    for name, data in outputs.items():
        matches(name, data, OUTPUT_DIGESTS[name])
    args.output_directory.mkdir()
    for name, data in outputs.items():
        (args.output_directory / name).write_bytes(data)
        print(f"{OUTPUT_DIGESTS[name]}  {name}")


if __name__ == "__main__":
    main()

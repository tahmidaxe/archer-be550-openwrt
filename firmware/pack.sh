#!/usr/bin/env bash
set -euo pipefail

if (( $# != 3 )); then
    echo "Usage: $0 OPENWRT_BUILD STAGED_ROOTFS EMPTY_OUTPUT_DIRECTORY" >&2
    exit 2
fi

build=$(realpath "$1")
root=$(realpath "$2")
out=$(realpath -m "$3")
mkdir -p -- "$out"
if [[ -n $(find "$out" -mindepth 1 -maxdepth 1 -print -quit) ]]; then
    echo "Output directory must be empty" >&2
    exit 2
fi

export PATH="$build/staging_dir/host/bin:$PATH"
export TOPDIR="$build"
export LC_ALL=C
fit="$build/build_dir/target-aarch64_cortex-a53_musl/linux-qualcommbe_ipq95xx/tplink_archer-be550-v1-uImage.itb"
factory="$out/web-ui-factory.bin"
upgrade="$out/sysupgrade.bin"
raw="$out/factory.ubi"
squash="$out/root.squashfs"
board=tplink_archer-be550-v1
target=qualcommbe/ipq95xx
original=$(find "$build/bin/targets/$target" -maxdepth 1 -type f \
    -name "*-$board-squashfs-sysupgrade.bin" -print -quit)

test -n "$original"
test -s "$fit"
test -s "$root/etc/be550-release"
mksquashfs4 "$root" "$squash" -nopad -noappend -root-owned -comp xz \
    -Xpreset 9 -Xe -Xlc 0 -Xlp 2 -Xpb 2 -b 256k \
    -p '/dev d 755 0 0' -p '/dev/console c 600 0 0 5 1' \
    -no-xattrs -block-readers 4 -small-readers 4

"$build/scripts/ubinize-image.sh" --kernel "$fit" --rootfs "$squash" "$raw" \
    -p 128KiB -m 2048
if (( $(stat -c %s "$raw") > 43008 * 1024 )); then
    echo "UBI exceeds the BE550 image size limit" >&2
    exit 1
fi

support='SupportList:\r\n'
for region in 55530000 43410000 45550000 41550000 4A500000 41530000 53470000 4B520000 494E0000; do
    support+=" {product_name:Archer BE550,product_ver:1.0.0,special_id:$region}\r\n"
done
python3 "$build/scripts/tplink-mkimage-2023.py" --create "$factory" \
    --rootfs "$raw" --support "$support"

sh "$build/scripts/sysupgrade-tar.sh" --board "$board" --kernel "$fit" \
    --rootfs "$squash" "$upgrade"
fwtool -i "$out/sysupgrade-metadata.json" "$original"
fwtool -I "$out/sysupgrade-metadata.json" "$upgrade"
apk --root "$root" --repositories-file /dev/null --no-network list --installed | sort > "$out/packages.txt"
(
    cd -- "$out"
    sha256sum web-ui-factory.bin sysupgrade.bin > SHA256SUMS
)

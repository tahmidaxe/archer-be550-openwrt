#!/usr/bin/env bash
set -euo pipefail

if (( $# < 3 || $# > 4 )); then
    echo "Usage: $0 OPENWRT_BUILD VANTAGE_APK_DIR CLEAN_ROOTFS [RADIO_DIR]" >&2
    exit 2
fi

project=$(cd -- "$(dirname -- "$0")" && pwd)
build=$(realpath "$1")
apks=$(realpath "$2")
root=$(realpath "$3")
radio="$root/lib/firmware/ath12k/QCN9274/hw2.0"

(
    cd -- "$apks"
    sha256sum -c <<'SUMS'
f75c78b5470b1565c256f6d1268b203730fec029ee88c2168b31a100f5478c8d  luci-app-vantage-1.3.8-r1.apk
78218f6ec7c38059e57038bdc8f60ce2e2cf9e176a85b63b7bd04ded7a1e2e9d  luci-theme-vantage-1.3.8-r1.apk
SUMS
)

test -f "$root/lib/apk/db/installed"
test -f "$root/usr/share/ucode/luci/dispatcher.uc"
"$build/staging_dir/host/bin/apk" --root "$root" --arch aarch64_cortex-a53 \
    --repositories-file /dev/null --no-network --no-scripts --allow-untrusted add \
    "$apks/luci-app-vantage-1.3.8-r1.apk" "$apks/luci-theme-vantage-1.3.8-r1.apk"

cp -a "$project/ui/." "$root/"
chmod 0755 "$root/etc/uci-defaults/98-be550-web"
chmod 0644 "$root/usr/share/rpcd/ucode/luci.vantage"

theme="$root/www/luci-static/be550"
for asset in vantage.css icons.css icons fonts logo.svg text.js login.js; do
    test -e "$root/www/luci-static/vantage/$asset"
    ln -sfn "../vantage/$asset" "$theme/$asset"
done

variant=public-wired
if (( $# == 4 )); then
    (
        cd -- "$4"
        sha256sum -c <<'SUMS'
62c7fc255a3a14775e08d4d4e2bbe95038e702500fa7d7c500957ab4fd705c0c  board-2.bin
6f819ff72f76a7553816e7a88409d2ee905006795306e3f256d13f0819b65d6f  firmware-2.bin
SUMS
    )
    install -d "$radio"
    install -m 0644 "$4/board-2.bin" "$4/firmware-2.bin" "$radio/"
    variant=owner-radio-files
else
    rm -f -- "$radio/board-2.bin" "$radio/firmware-2.bin"
    for archive in "$radio/board-2.bin.zst" "$radio/firmware-2.bin.zst"; do
        test ! -e "$archive"
    done
fi

printf 'BE550_RELEASE=0.1.0\nBE550_VARIANT=%s\n' "$variant" > "$root/etc/be550-release"

# Validation

The v0.1.0 release kernel is the verified 6.18.66 FIT. The new root filesystem contains the userspace update set and BE550 interface. The factory and sysupgrade paths use the same kernel and filesystem bytes.

| Check | Coverage |
| --- | --- |
| Factory and sysupgrade images | TP-Link wrapper checksum, nine supported stock model-region records, two UBI volume tables, eraseblock CRCs, FIT configuration and hashes, SquashFS length and matching sysupgrade payloads and metadata. |
| A/B upgrade simulation | 57 cases per image. Includes both starting slots, stock slots, malformed inputs, failed create/write/readback operations, selector readback and cleanup. The fixture uses emulated target BusyBox and mock NAND operations. |
| Software smoke checks | ARM64 OpenWrt from the released filesystem in a disposable loopback-only namespace. Checks BusyBox, UCI, dnsmasq, ucode, Vantage RPC registration, LuCI login, the HTTPS cookie and logout, and SSH host-key exchange. |
| Browser | Vantage rendered with fictional network data. Desktop and mobile screenshots are included, with SSID and All clients selection exercised from the dashboard. |
| Radio inputs | The public image omits the stock 5/6 GHz files. The owner build's files were checked against its source stock payloads. Association, real RF performance and the new build's flash/recovery on hardware remain community test items. |

## Repeat the offline tests

With OpenWrt host tools from your local build and `fdtget`, `unsquashfs`, `qemu-aarch64-static`, `gcc`, `openssl` and Python available, run the commands below from the repository. Use absolute paths if invoking them from another directory. For the owner variant, pass `--stock /path/to/unpacked-stock` to the verifier.

```sh
python3 firmware/qa/verify-image.py out/web-ui-factory.bin out/factory.ubi \
  out/sysupgrade.bin /path/to/openwrt build/qa
unsquashfs -no-exit-code -d build/qa/root build/qa/factory.squashfs
python3 firmware/qa/test-upgrade.py build/qa/root out/sysupgrade.bin out/web-ui-factory.bin
bash firmware/qa/smoke-arm64.sh out/root.squashfs
```

The simulated tests exercise flash sequencing with fixture volumes. Hardware testing is needed to validate the stock updater, NAND, radios, boot selector and recovery as a complete system.

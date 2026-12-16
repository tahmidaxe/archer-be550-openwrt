# Build or repackage the firmware

Use a Linux host with the [OpenWrt build prerequisites](https://openwrt.org/docs/guide-developer/toolchain/install-buildsystem) and a local filesystem for the build. The release reuses the verified 6.18.66 FIT kernel and rebuilds the root filesystem and containers. The stable OpenWrt release and all local board patches are pinned in this repository.

1. Obtain [OpenWrt v25.12.6](https://github.com/openwrt/openwrt/archive/refs/tags/v25.12.6.tar.gz). The release archive used here has SHA-256 `f5ff8258572a82df960470608ceb025655a42bc94b8e7e2a77a4373db46263d9`. See [source.md](source.md) for the commit and package source.
2. From the unpacked source directory, run `git apply --check /path/to/repo/firmware/openwrt-25.12.6-be550.patch`, then apply it with `git apply`. Copy [config.seed](../firmware/config.seed) to `.config` and [feeds.conf](../firmware/feeds.conf) to `feeds.conf`. Run `./scripts/feeds update -a`, `./scripts/feeds install -a`, `make defconfig`, `make download`, then `make -j"$(nproc)"`.
3. Copy the generated `build_dir/target-aarch64_cortex-a53_musl/root-qualcommbe` to a staging directory. Stage the signed userspace package updates in [package-updates.tsv](../firmware/package-updates.tsv) using the build's host APK tool. Use its official OpenWrt signing keys, `--root`, `--arch aarch64_cortex-a53`, `--no-scripts` and an isolated copy of the root filesystem. Keep the build's kernel and kernel modules paired.
4. Download the [two Vantage APKs](https://github.com/anothaDev/luci-theme-vantage/releases/tag/v1.3.8). Run `bash firmware/prepare-root.sh OPENWRT_BUILD VANTAGE_APK_DIR STAGED_ROOTFS`. This verifies both APK hashes before unpacking them and applies the editable UI overlay and first-boot defaults.
5. Run `bash firmware/pack.sh OPENWRT_BUILD STAGED_ROOTFS EMPTY_OUTPUT_DIRECTORY`. The packer derives the kernel and board metadata from the same local BE550 build. It produces the factory-web and sysupgrade images with checksums and a package manifest. Repeat the checks in [validation.md](validation.md).

## Owner-supplied 5 GHz and 6 GHz files

The public image is intended for wired maintenance and testing. Its build includes the OpenWrt 2.4 GHz driver and firmware. The separate ath12k radio used for 5 GHz, 6 GHz and MLO needs an owner-supplied firmware and board pair for QCN9274 hardware 2.0.

| File | SHA-256 of the pair used for the reference build |
| --- | --- |
| `board-2.bin` | `62c7fc255a3a14775e08d4d4e2bbe95038e702500fa7d7c500957ab4fd705c0c` |
| `firmware-2.bin` | `6f819ff72f76a7553816e7a88409d2ee905006795306e3f256d13f0819b65d6f` |

The reference files were prepared from the Archer BE550 v1.0 stock 1.3.1 package. If you have extracted that image's `rootfs/lib/firmware/IPQ9574/WIFI_FW/qcn9224/` directory, build the pair with `python3 firmware/wrap-radio.py STOCK_COMPONENTS NEW_OUTPUT_DIRECTORY`. The utility validates the four original components and the two resulting container hashes. It preserves the original firmware, board and regulatory content.

Pass the matching pair's directory as the last argument to `prepare-root.sh`. The script checks the hashes before installing the files under `/lib/firmware/ath12k/QCN9274/hw2.0/`. Keep your router's calibration data and configure its actual regulatory country in LuCI. [TP-Link stock firmware downloads](https://www.tp-link.com/us/support/download/archer-be550/v1/).

# Installation and recovery

This prerelease is for the **TP-Link Archer BE550 hardware v1.0**. Check the product label and the stock status page before choosing a file. Start with a wired computer and a spare unit or a maintenance window. Save your configuration and the correct regional stock firmware first. Use the [TP-Link hardware support page](https://www.tp-link.com/us/support/download/archer-be550/v1/) and the [OpenWrt recovery overview](https://openwrt.org/docs/guide-user/troubleshooting/failsafe_and_factory_reset) to prepare a fallback.

## Check the download

Download `SHA256SUMS` and the image into one directory. Run `sha256sum -c SHA256SUMS --ignore-missing` on Linux, or compare Windows `Get-FileHash .\web-ui-factory.bin -Algorithm SHA256` with the corresponding entry. Confirm the output actually includes the selected image.

| Starting point | Release file | Procedure |
| --- | --- | --- |
| TP-Link stock 1.3.1 on hardware v1.0 | `web-ui-factory.bin` | Use **System → Firmware Update → Local Update**. Proceed only if the stock UI accepts the image normally. Keep Ethernet and power connected through the reboot. |
| An existing compatible BE550 OpenWrt build | `sysupgrade.bin` | Back up through **System → Backup / Flash Firmware**. Run the normal image check, for example `sysupgrade -T /tmp/sysupgrade.bin`. Upgrade through LuCI when the check passes. Review the compatibility and keep-settings prompt before proceeding. |

Stop at the first image, hardware or region mismatch. Keep the known-good image and current settings available for recovery. Other hardware revisions and stock releases need independent validation.

## First boot and reporting

- Reconnect over Ethernet and renew the client DHCP lease. A clean install uses router address `192.168.1.1`. An upgrade that retains configuration should continue to use its saved LAN address.
- Set an administrator password on first setup. Configure wireless country and credentials, and use the [radio build instructions](build.md#owner-supplied-5-ghz-and-6-ghz-files) if you need 5 GHz, 6 GHz or MLO. Manage the device from LAN and use trusted HTTPS for saved sessions.
- Confirm the dashboard, System Details, LAN DHCP and Internet access. Note both hardware and starting firmware in your report, plus which image path you used. Use the [hardware test template](https://github.com/tahmidaxe/archer-be550-openwrt/issues/new?template=hardware-test.yml).

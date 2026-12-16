# Archer BE550 OpenWrt

An experimental OpenWrt 25.12.6 build for the **TP-Link Archer BE550 hardware v1.0**, with the Vantage dashboard as the default LuCI page. Version **v0.1.0** is a prerelease for community hardware testing. Start with a wired connection. The public image needs owner-supplied QCN9274 firmware and board files for 5 GHz, 6 GHz and MLO. [Release downloads](https://github.com/tahmidaxe/archer-be550-openwrt/releases/tag/v0.1.0) · [Build and radio files](docs/build.md).

![Vantage dashboard with link health, topology, traffic and radios from a demonstration network](docs/images/dashboard.png)

## Features

| Area | What you can do |
| --- | --- |
| Dashboard | See uplink, CPU, memory, Wi-Fi, signal and storage at a glance. Follow links through the topology to individual radios, SSIDs and wired ports. Live traffic and radio cards show link rates and airtime when the device reports them. |
| Client views | Open an individual SSID tab, the **Wired** tab, or the final **All clients** tab. Search by device name, address or SSID and open the device drawer for signal, link rates and traffic. |
| MLO | The band badge follows the frequency information reported for each station on subsequent dashboard polls. Where the driver reports multiple associated bands, the dashboard can show them together. |
| Navigation and layout | Login lands on the dashboard. **Status → System Details** opens the system view. The BE550 theme uses responsive typography, larger controls and Vantage's Appearance menu for text size, color theme and motion. |
| Sign-in | **Remember Me** is opt-in on HTTPS. Closing and reopening the browser can keep the active session. Logging out revokes it, and restarting the router's session service can end it. |
| Upgrades | The board port checks the inactive slot, validates the intended image, and verifies both NAND components before changing the boot selector. A maintained uHTTPd revision and 40 userspace updates are included. The Linux version is 6.18.66. |
| Network administration | LuCI Network pages manage LAN addressing, DHCP reservations and host names, SSIDs, wireless visibility and firewall settings. Defaults are generic OpenWrt LAN settings. |

![Clients view with separate SSID tabs, Wired, and All clients](docs/images/clients.png)

See [interface walkthrough](docs/interface.md) for the mobile view and the HTTPS Remember Me option. Screenshots use fictional client names and network data.

## Install or test

1. Confirm the hardware label reads **Archer BE550 v1.0**. Back up your current configuration and prepare a wired connection and a recovery method before installing a prerelease.
2. Verify the downloads against `SHA256SUMS`. Use `web-ui-factory.bin` from the supported stock **1.3.1** Local Update page. Use `sysupgrade.bin` only for an existing compatible BE550 OpenWrt installation after its normal image check passes.
3. Follow the [install and recovery notes](docs/install.md), then share your hardware results in [a test report](https://github.com/tahmidaxe/archer-be550-openwrt/issues/new?template=hardware-test.yml).

Validation covers the stock-web container and regional records, UBI structures, FIT and SquashFS integrity, the normal ARM64 LuCI and SSH paths, and **57 simulated upgrade cases per image**. A previous build booted on a physical BE550. This repackage awaits its own hardware flash, recovery and radio tests. See [validation notes](docs/validation.md).

[Open an issue](https://github.com/tahmidaxe/archer-be550-openwrt/issues/new/choose) or [contribute a pull request](CONTRIBUTING.md). The backport credits [OpenWrt PR #25470](https://github.com/openwrt/openwrt/pull/25470), [OpenWrt 25.12.6](https://openwrt.org/releases/25.12/notes-25.12.6) and [Vantage 1.3.8](https://github.com/anothaDev/luci-theme-vantage/releases/tag/v1.3.8). This is a community build. See [source and licensing](docs/source.md).

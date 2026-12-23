# REHAU RE.GUARD 2.0 – unofficial local Home Assistant integration
Version 0.1.0

[Deutsch](README_DE.md) · [Known limitations (German)](BEKANNTE_EINSCHRAENKUNGEN.md) · [MIT license](LICENSE)

## Installation

### Recommended: Home Assistant Marketplace

[Open in Marketplace](https://my.home-assistant.io/redirect/marketplace_repository/?owner=RSRehau&repository=rehau-reguard-local&category=integration)

If the link does not open your Home Assistant, go to Settings → Marketplace, choose Custom repositories from the menu, add `https://github.com/RSRehau/rehau-reguard-local` as an integration, and install it. Authorize GitHub if prompted. Restart Home Assistant if requested. Then go to Settings → Devices & services → Add integration, search for REHAU and enter the device's private IPv4 address. The integration does not discover devices automatically. The public catalog listing is pending.

### Alternative: manual installation

Copy `custom_components/rehau_local` into your HA configuration directory, restart HA and add the integration as described above.

Tested on HA Core 2026.12.3, HA OS 18.4, firmware `2.7.2 $3100.1021 2 19` (RC2/RC3). The 0.1.0 Marketplace installation, configuration retention and fresh setup with sensor readings were confirmed on the test instance. Other firmware is not validated; writes are restricted to the tested firmware. No external Python dependencies.

## Features
Read total water consumption, flow, pressure, temperature, backup battery, firmware, error/event codes, valve position, presence and temporary deactivation. Read presence/absence limits, stored deactivation duration and automatic absence settings. Flow limit scaling is unverified and displayed as raw values.

## Manual control
Disabled by default. Enable manual control in integration options. Use Developer tools > Actions, as an administrator physically present at the device. Select a target and explicitly set `confirm` to true. For multiple devices specify the host. Action targets remain German:

| Action | Targets |
|---|---|
| `rehau_local.set_presence` | `Anwesend`, `Abwesend` |
| `rehau_local.set_valve` | `Offen`, `Geschlossen` |
| `rehau_local.set_temporary_deactivation` | `Temporär`, `Reaktivieren` |

Do not automate these actions. Admin context is not proof of physical presence. Temporary deactivation suspends protection; use the duration previously set in the manufacturer app. No automatic reopening or repeated writes. Never open a valve if leakage or the reason for closure is unclear. If confirmation fails, check the device/app on site; do not retry blindly. Concurrent app/cloud changes cannot be ruled out. Local HTTP is unencrypted and unauthenticated by this integration; use only a trusted LAN, never expose the interface to the internet.

## Known limitations
Limits, deactivation duration and automatic absence settings are read-only. Local changes to limits were later overwritten; duration changed through the device web interface reverted to the app setting within minutes. Automatic absence duration reverted from 48 to 24 hours within 8 minutes 38 seconds. App/cloud synchronization is suspected, not proven. Duration is a stored setting, not a countdown. Automatic absence means hours without water withdrawal; reaction mapping is plausible but not fully isolated. Actual automatic absence and automatic deactivation expiry were not tested over their full duration.

Drip leak test scheduling worked via the app but not reliably locally. Manual test initiation was possible locally, but its result was only reliably identified in the app. Neither function is included. Garden irrigation is omitted and untested. Cloud independence is not established; a separate controlled cloud-disconnection investigation is planned for 2.0, not this release.

Unofficial project, not endorsed by REHAU. Not a substitute for the device, maintenance or manufacturer app. Manufacturer manual: https://www.rehau.com/downloads/796562/re-guard.pdf

The integration is free and open source under the MIT license. Its original icon is included in the integration directory under `brand/`. Marketplace listing is pending.

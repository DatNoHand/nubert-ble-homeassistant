# Nubert BLE for Home Assistant

A custom Home Assistant integration for **Nubert nuPro X-4000 / X-2** and **nuPro XS-7500**,
controlled locally over BLE. The original X-2 protocol was reverse-engineered from the official
app's Bluetooth traffic; XS-7500 command mappings and the proxy transport are based on the
owner's hardware tests. There is no vendor API or public protocol documentation.

X-4000 speakers advertise as `nubert X-2 <suffix>`; the XS-7500 advertises as `nubert X-BASE`.
The integration automatically selects a profile using those names and allows a manual override.

> **AI-assisted disclosure.** This integration, including the protocol reverse-engineering, the integration code, and this documentation, was built in collaboration with Claude Sonnet 5 (Anthropic), directed and reviewed by a human throughout. Every opcode in [`docs/protocol.md`](docs/protocol.md) was validated against the real speaker before being marked confirmed. Open an issue if something doesn't match your unit.

## Features

| Function | X-4000 / X-2 | XS-7500 |
|---|---|---|
| Power, volume, mute, input selection | Supported | Supported with XS-7500 input codes and power polarity |
| Live volume updates | Supported | Confirmed over ESPHome, including immediate HDMI-CEC changes |
| Bass, Mid-High, Balance, Highpass, crossover, 5-band EQ | Supported | Not exposed; unverified |
| Loudness, Analog gain, presets, save preset, Bluetooth pairing trigger | Supported | Not exposed; unverified |

Model profiles centralize command support, input encoding/decoding, power semantics and status
decoding. Unknown input codes have no source label; XS-7500 code `0x09` is not offered.

## Requirements

Home Assistant **2026.11.0 or newer**, with its Bluetooth integration and either a **local Linux/BlueZ adapter** or
an **active ESPHome Bluetooth proxy** with a free connection slot.

ESPHome connections first use the regular Bleak `start_notify` API. If it reports the specific
missing-CCCD error, this integration tries an isolated proxy subscription without writing a
CCCD. It does not patch Home Assistant, Bleak or ESPHome. The fallback uses private
bleak-esphome attributes, guarded at runtime; future incompatible backends fail the connection
and retry instead of silently running without notifications. See the
[transport notes](docs/protocol.md#esphome-missing-cccd-fallback) for versions and references.

The test baseline uses the BLE library versions from **Home Assistant 2026.11.0**. The
XS-7500/ESPHome bidirectional transport was successfully tested with `v0.2.0-beta.1`:
connection, available entities, HA volume writes and immediate HDMI-CEC volume updates.
The new model selection/migration and corrected commands in beta 2 still need an in-HA
acceptance run. See the [hardware test record](docs/hardware-tests.md).

**Will not work on macOS.** The Nubert X-2 exposes no CCCD descriptor on its control characteristic. CoreBluetooth refuses to subscribe without one, BlueZ tolerates it fine. See [`docs/protocol.md`](docs/protocol.md) for the full write-up.

## Installation

**Marketplace / HACS**: add this fork as a custom integration repository and install
"Nubert BLE" (previously "Nubert X-2"). Enable pre-releases to select a beta. The repository
is not claimed to be catalog-approved; static packaging checks do not replace installation testing.

**Manual**: copy `custom_components/nubert_ble/` into your `config/custom_components/` and restart Home Assistant. The integration auto-discovers the speaker via Bluetooth, or can be added manually with its MAC address.

### Model selection and migration

Choose **Automatic (Bluetooth name)** during discovery or manual address setup. If the name
is unknown, select **X-2 / nuPro X-4000** or **nuPro XS-7500** explicitly. You can change this
later using the entry's **Configure** button; saving the options reloads the integration.

Version 1 entries (including beta 1) migrate to version 2. A recognized advertised name takes
precedence over the saved title; a recognized title works when the speaker is offline.
Otherwise the entry remains Automatic and retries setup until its model is recognized.
Choose a model manually if it remains unknown. Existing explicit selections and other entry
data/options are retained. The domain, address-based unique IDs and entity unique IDs remain
unchanged; no entry needs to be deleted. Back up your HA configuration before testing; beta 1
cannot load version 2 entries without restoring the earlier configuration.

The XS-7500 media player keeps its existing ID. Unverified X-2 DSP/preset/pairing entities
created for an XS-7500 by beta 1 are no longer provided; old registry entries may remain
unavailable. The integration does not delete them. X-2 retains all its existing platforms.

## Known limitations

- **Only one BLE connection is allowed at a time.** If the official app connects, Home Assistant loses the connection and vice versa. Entities go `unavailable` and recover automatically once the connection is free again.
- **Power readback is unverified.** State follows successful HA writes. XS-7500 starts with
  unknown power state; X-2 preserves its previous default of "on". Being BLE-reachable does
  not establish the XS-7500's power state. Power echo values are not interpreted without a
  verified status source.
- **XS-7500 source and mute readback:** HA writes update state optimistically. Decoding the
  actual XS-7500 source/mute notifications awaits captured status frames; the profile does
  not assume X-2 echo opcodes for them. Unknown status values are ignored or shown as unknown.
  Only volume status fields are currently enabled in the XS-7500 profile.
- **The currently active X-2 preset number** is write-optimistic too: no reliable slot-index
  readback is verified. The supported DSP parameters changed by the preset read back live.
- Owners of a stereo pair get two separate devices/config entries. No stereo grouping.

## Roadmap

- **Nubert nuSub XW-900** support. Same app ecosystem, protocol not yet reverse-engineered against this model. Contributions/capture files welcome.

## Protocol documentation

[`docs/protocol.md`](docs/protocol.md): the full reverse-engineered reference. Opcodes, formulas, status-blob subcodes, and BLE transport quirks.

## Development

```
python3 -m venv .venv
.venv/bin/pip install -r requirements-test.txt
.venv/bin/python -m pytest tests/
```

On Windows, use `.venv/Scripts/python -m pip install -r requirements-test.txt` and
`.venv/Scripts/python -m pytest tests/`.

The existing protocol tests cover encode/decode logic. Transport and lifecycle tests use real
Bleak/ESPHome backend classes with a mocked proxy network API, including subscription failure,
callback signatures, disconnect, unload, cancellation and reconnect. No hardware or Home
Assistant runtime is required. The HA imports in lifecycle tests are stubbed, so these tests
do not establish full Home Assistant compatibility.

### XS-7500 proxy acceptance test (manual)

1. Back up HA, install beta 2 and restart; keep the existing config entry. Close
   X-Remote/nRF Connect so the BLE connection is free. Check that the selected model is
   XS-7500 and the media-player ID is unchanged. Check the manual override in Configure.
2. Enable debug logging for `custom_components.nubert_ble`. On affected ESPHome connections,
   check for `Nubert notifications: ESPHome missing-CCCD fallback active`. A connection alone
   (or entities becoming available) does not prove that status is arriving.
3. Check whether a volume value is received after connecting. Change volume with the physical
   remote or HDMI-CEC and verify that HA follows. Record whether updates are immediate and
   whether mute follows; do not assume X-2 status layouts apply to the XS-7500.
4. Check all nine input choices against the real input, then power on/off and mute/unmute.
   Check whether external source/mute changes produce readback; write success alone does not
   verify their notification format. Do not send unidentified input code `0x09`.
5. Restart the proxy, then verify automatic recovery and further volume updates. Reload and
   unload the integration and confirm the proxy connection slot is released.
6. Also check a local BlueZ/X-2 connection to confirm the regular notify path and full X-2
   control set still work.

Report versions, notify mode, errors and anonymized status frames if decoding fails. Remove
addresses, device names identifying physical units, proxy hostnames and credentials before
sharing logs. This repository does not deploy to HA automatically.

## License

MIT

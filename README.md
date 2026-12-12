# Nubert X-2 for Home Assistant

A custom Home Assistant integration for the **Nubert nuControl X-2** streaming preamplifier/speaker, controlled over its BLE GATT interface. There is no vendor API or public documentation for this protocol. It was reverse-engineered from scratch by capturing and decoding the official Nubert app's own Bluetooth traffic.

Tested against a **Nubert nuPro X-4000** stereo pair. The speakers advertise over BLE as `nubert X-2 <serial>` regardless of the retail model name.

> **AI-assisted disclosure.** This integration, including the protocol reverse-engineering, the integration code, and this documentation, was built in collaboration with Claude Sonnet 5 (Anthropic), directed and reviewed by a human throughout. Every opcode in [`docs/protocol.md`](docs/protocol.md) was validated against the real speaker before being marked confirmed. Open an issue if something doesn't match your unit.

## Features

- **`media_player`**: power on/off, volume set/step, mute, source select, sound mode select for presets.
- **`number`**: Bass, Mid-High, Balance, Highpass, Subwoofer crossover, and all 5 EQ bands.
- **`switch`**: Loudness, Analog gain.
- **`select`**: Preset, and Save to Preset.
- **`button`**: activate Bluetooth pairing mode.
- Live state sync via BLE indications. Switching presets re-polls the full state afterward, since the device never announces what changed.

## Requirements

Home Assistant with its Bluetooth integration and either a **local Linux/BlueZ adapter** or
an **active ESPHome Bluetooth proxy** with a free connection slot.

ESPHome connections first use the regular Bleak `start_notify` API. If it reports the specific
missing-CCCD error, this integration tries an isolated proxy subscription without writing a
CCCD. It does not patch Home Assistant, Bleak or ESPHome. The fallback uses private
bleak-esphome attributes, guarded at runtime; future incompatible backends fail the connection
and retry instead of silently running without notifications. See the
[transport notes](docs/protocol.md#esphome-missing-cccd-fallback) for versions and references.

All 41 tests pass with the BLE library versions from **Home Assistant 2026.11.0**, and also
with bleak-esphome 4.1.0 substituted for 4.0.0. Full HA
runtime/Marketplace validation and a physical XS-7500 proxy test are still pending.

**Will not work on macOS.** The Nubert X-2 exposes no CCCD descriptor on its control characteristic. CoreBluetooth refuses to subscribe without one, BlueZ tolerates it fine. See [`docs/protocol.md`](docs/protocol.md) for the full write-up.

## Installation

**HACS**: add this repository as a custom repository, then install "Nubert X-2".

**Manual**: copy `custom_components/nubert_ble/` into your `config/custom_components/` and restart Home Assistant. The integration auto-discovers the speaker via Bluetooth, or can be added manually with its MAC address.

## Known limitations

- **XS-7500 / `nubert X-BASE` support is work in progress.** This change only addresses the
  missing-CCCD transport failure. Model selection, the XS-7500 input list, power polarity and
  status decoding are deferred until real status reception works. Existing power/source
  controls still use X-2 semantics; do not use them to validate an XS-7500. Service-UUID
  discovery and manual address setup remain unchanged. See the [implementation plan](docs/implementation-plan.md).
- **Only one BLE connection is allowed at a time.** If the official app connects, Home Assistant loses the connection and vice versa. Entities go `unavailable` and recover automatically once the connection is free again.
- **Power is write-only.** No readback opcode exists for it, so the UI is optimistic and defaults to "on" once connected.
- **The currently active preset number** is write-optimistic too. No opcode reports which of the 3 slots is active. Everything the preset actually changes (bass, EQ, highpass, etc.) reads back live, just not the slot index itself.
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

1. Install the changed integration manually in your test HA and restart; keep the existing
   config entry. Close X-Remote/nRF Connect so the BLE connection is free.
2. Enable debug logging for `custom_components.nubert_ble`. On affected ESPHome connections,
   check for `Nubert notifications: ESPHome missing-CCCD fallback active`. A connection alone
   (or entities becoming available) does not prove that status is arriving.
3. Check whether a volume value is received after connecting. Change volume with the physical
   remote or HDMI-CEC and verify that HA follows. Record whether updates are immediate and
   whether mute follows; do not assume X-2 status layouts apply to the XS-7500.
4. Restart the proxy, then verify automatic recovery and further volume updates. Reload and
   unload the integration and confirm the proxy connection slot is released.
5. Also check a local BlueZ/X-2 connection to confirm the regular notify path still works.

Report versions, notify mode, errors and anonymized status frames if decoding fails. Remove
addresses, device names identifying physical units, proxy hostnames and credentials before
sharing logs. This repository does not deploy to HA automatically.

## License

MIT

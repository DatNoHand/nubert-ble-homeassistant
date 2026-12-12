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
| Bass, Mid-High, Balance, Highpass, crossover | Supported | Full ranges below, device-authoritative readback |
| Loudness, Analog gain, recall presets 1–3 | Supported | Supported with device-authoritative readback |
| 5-band EQ | Supported | Five number entities; indexed writes change only one band |
| Wide Sound, Channel, Display content/light, Auto power | Not added | Enabled by default |
| Save preset | Supported | Separate explicit save action for slots 1–3 |
| Bluetooth pairing trigger | Supported | Blocked: `2F0101` displayed **Reset all** |

Model profiles centralize command support, input encoding/decoding, power semantics and status
decoding. Unknown input codes have no source label; XS-7500 code `0x09` is not offered.

XS-7500 controls use the owner-supplied protocol ranges:

| Control | Offered values |
|---|---|
| Bass, Mid-High, Balance | −10 to +10 dB, 0.5 dB steps |
| Highpass | 10 to 140 Hz, 1 Hz steps |
| Subwoofer crossover | 20 to 140 Hz, 1 Hz steps |
| EQ: 60 Hz, 240 Hz, 1 kHz, 3.5 kHz, 16 kHz | −6 to +6 dB, 1 dB steps |
| Wide Sound | Levels 0–4; independent of Loudness |
| Channel | Stereo / Mono |
| Display content | Volume / Logo |
| Display light | Normal / Auto dim / Auto off |
| Auto power | Off / On |
| Loudness | Off / On |
| Analog gain | 0 / +6 dB (switch) |
| Recall preset | 1, 2, 3; no slot 0 |

For **Balance**, −2 means the device displayed **Right −2 dB**, while +2 means **Left −2 dB**.
The XS entity name says which channel is quieter; the existing encoder is not inverted.
Negative balance shifts left by attenuating the right channel; positive shifts right by
attenuating the left channel. Values outside the declared ranges/steps are rejected.

The XS-7500 is the source of truth: writes alone do not set HA state. A common model decoder
handles standalone notifications and bulk fields, including EQ. Unknown fields/invalid values
are ignored. All states, including power and EQ, begin unknown until reported by the speaker.
EQ writes address only the selected band; other bands are never copied or replaced with
flat/default values. Commands are sent only for explicit control actions, never to restore HA
settings on connection. The [protocol reference](docs/protocol.md) records TX/RX evidence separately.

After subscribing on start, reload or reconnect, the integration reads its model's status
queries. A fresh connection discards the previous snapshot. Notifications received before
entities register are retained and replayed on registration. A confirmed preset recall from
either HA or the remote invalidates affected settings and uses the same coalesced read path.
Preset `0` means custom/no active preset, not a fourth recall option. Query responses cannot
recursively trigger another refresh. Unsolicited preset events during a read get a trailing pass.
Preset zero is displayed as **Custom / Individuell**; choosing that display-only option sends
no recall command. The **Refresh status / Status aktualisieren** button uses the same read path
and keeps confirmed values while new replies arrive. A repeated bulk active-preset value is
not treated as another recall. An actual recall can invalidate the affected sound settings;
power, source and configuration settings are retained. Reconnection starts a fresh snapshot.

Main controls remain under **Controls**. Channel, Display content/light, Auto power, Refresh
status and Save to preset are grouped under **Configuration**. EQ labels use `EQ 1: 60 Hz`
through `EQ 5: 16 kHz` for a short, ascending alphabetical order. Existing entity IDs and unique
IDs are preserved; an existing user-customized entity name is not overwritten.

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
Beta 2 was also successfully tested for power, bidirectional volume, mute/unmute and input
selection. Beta 5 hardware tests also confirmed Wide Sound, Channel, Auto power, Display
content/light, the extended queries, initial synchronization, preset recall through HA and
the physical device, and automatic reconnect with complete status refresh.
See the [hardware test record](docs/hardware-tests.md).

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

The XS-7500 media player keeps its existing ID. Beta 3 restores the verified DSP number/switch
and recall-preset entities using the same address/key unique IDs as beta 1. Beta 5 restores
the five XS EQ number entities with the existing address/key unique IDs and adds setting
selects plus Auto power. Beta 6 restores the separate save-preset select with its original
`_save_preset_select` unique-ID suffix and adds a refresh button. XS pairing entities remain
absent; old registry entries for them may remain unavailable.
The integration does not delete them. X-2 retains all its existing platforms.

Model choices, the unresolved-model message and balance-direction text are localized in
English and German. Device input labels and numeric preset IDs remain unchanged to preserve
service calls and automations.

## Known limitations

- **Only one BLE connection is allowed at a time.** If the official app connects, Home Assistant loses the connection and vice versa. Entities go `unavailable` and recover automatically once the connection is free again.
- **Missing status remains unknown.** There is no assumed power-on or flat EQ state. The
  XS-7500 waits for actual RX data even after a successful HA write. The X-2 has no confirmed
  power readback and retains its explicit-write optimistic core controls; its initial power
  is now unknown too. X-2 command formats, DSP ranges, EQ formula and status queries are retained.
- Startup and recall use the hardware-tested **extended XS status queries**: the
  three existing bulk queries plus a fourth for EQ, Channel, Display content and Preset.
  Missing replies leave the corresponding values unknown. No inferred control writes are used
  to discover capabilities, initialize settings or poll status.
- **Preset Save has no confirmed XS acknowledgement.** Choosing a save slot sends one command
  for that explicit action. The select remains unknown rather than implying a successful save;
  it does not change the active recall slot, retry automatically or save during refresh.
- **Potentially destructive pairing opcode:** `2F0101` displayed “Reset all” on XS-7500.
  The entire `0x012F` opcode is blocked there, including payload `00`. No XS pairing button
  is created. Unknown/unresolved models cannot start communication or send any writes; the
  constructor no longer silently assumes X-2. Select the correct model explicitly.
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

### BLE packet diagnosis

Enable only DEBUG logging for the device to inspect remote changes without probing writes:

```yaml
logger:
  default: info
  logs:
    custom_components.nubert_ble.device: debug
```

`TX HEX` logs validated outgoing commands and the existing status queries. `RX HEX` logs
all received bytes before parsing and model filtering, including unknown opcodes and malformed
packets. `RX bulk subcode=0x.. value=..` also shows unsupported and multi-byte fields in full.
An XS bass echo now also updates the matching state through the profile decoder.
Malformed/unrecognized packets do not
change state or notify entities.

Packet messages do not add device addresses. Only positively identified authentication data
should be redacted; no authentication fields have been identified in the documented protocol
so far. Unknown opcodes, payload contents and lengths do not trigger heuristic redaction.
Received and sent packets are shown completely in HEX, including bulk status payloads.
All packet tracing is DEBUG-only; there is no extra polling, capability probe or authentication
write. Share only anonymized logs; other HA/library connection logs may still contain addresses.

### XS-7500 proxy acceptance test (manual)

1. Back up HA, install beta 6 and restart; keep the existing config entry. Close
   X-Remote/nRF Connect so the BLE connection is free. Check that the selected model is
   XS-7500 and the media-player ID is unchanged. Check the manual override in Configure.
2. Enable debug logging for `custom_components.nubert_ble`. On affected ESPHome connections,
   check for `Nubert notifications: ESPHome missing-CCCD fallback active`. A connection alone
   (or entities becoming available) does not prove that status is arriving.
3. Before connecting, set distinctive values on the device. Confirm that initial bulk replies
   populate every affected HA entity without using any control in HA. Repeat after a reload
   and reconnect, with settings changed while disconnected. Unreported fields must stay unknown.
   Change volume through HDMI-CEC and confirm immediate updates.
4. Check all nine input choices against the real input, then power on/off and mute/unmute.
   Verify external source/mute/power changes through the confirmed RX decoder. Do not send
   unidentified input code `0x09`.
5. Test the full tone/frequency ranges and balance direction. Test Loudness independently
   of Wide Sound, then Channel, Display content/light and Auto power. Test each EQ band;
   verify that a 16 kHz +2 dB action sends `11020408`, all four other bands remain unchanged,
   and the full RX response updates HA. The obsolete `1105...` write must never appear.
6. Recall presets 1–3 through HA and the remote. Check one coalesced status refresh and actual
   parameter readback; confirm `480100` clears the active preset without another recall.
7. Test the separate Configuration save selector for slots 1–3, then recall the saved slot
   explicitly to check the actual result. Save selection must not claim success or change the
   active recall state. Press Refresh status repeatedly and check one coalesced read pass,
   retained confirmed values and correct Configuration/Controls grouping. Check Custom/Individuell
   and ascending short EQ labels. Do not send `2F01..` or unidentified inputs.
8. Restart the proxy, then verify automatic recovery and further volume updates. Reload and
   unload the integration and confirm the proxy connection slot is released.
9. Also check a local BlueZ/X-2 connection to confirm the regular notify path and full X-2
   control set still work.

Report versions, notify mode, errors and anonymized status frames if decoding fails. Remove
addresses, device names identifying physical units, proxy hostnames and credentials before
sharing logs. This repository does not deploy to HA automatically.

## License

MIT

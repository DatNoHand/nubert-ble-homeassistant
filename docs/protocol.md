# Nubert BLE protocol

Model profiles in `models.py` separate confirmed XS-7500 behavior from the original
X-4000/X-2 implementation. Hardware evidence is recorded in [hardware-tests.md](hardware-tests.md).
The vendor has no public BLE specification; its manual describes setting scope, not opcodes.

## Wire format and model differences

Commands use `[opcode: uint16 little-endian][payload]`; for example `0x0211` plus band/value
is `11 02 index raw`. Do not reinterpret the second opcode byte as a generic length field:
Loudness writes remain **`2B02vv`**, with one boolean payload byte.
Scalar RX is normally `tag 01 value`; full EQ RX is `10 05 B1 B2 B3 B4 B5`.
All command bytes and raw values below are hexadecimal; frequency ranges are decimal Hz.

| Function | TX bytes | XS RX tag / bulk subcode | Values and model differences |
|---|---|---|---|
| Power | `1F01vv` | `1E` | XS `00` on / `01` off; X-2 opposite, no verified X-2 power RX |
| Volume | `0B01vv` | `0A` | dB = raw - 100, -100..0 dB |
| Mute | `4B01vv` | `4A` | `00` off / `01` on |
| Input | `0F01vv` | `0E` | Profile-specific list below |
| Bass | `2101vv` | `20` | dB = (raw - 20)/2; XS -10..+10, X-2 -5..+5, step 0.5 dB |
| Mid-High | `2301vv` | `22` | Same tone formula/ranges |
| Balance | `2501vv` | `24` | Same formula; negative = right attenuated / shift left |
| Highpass | `2701vv` | `26` | Direct Hz, 10..140 |
| Subwoofer crossover | `2901vv` | `28` | Direct Hz, 20..140 |
| Loudness | `2B02vv` | `2A` | Boolean; independent of Wide Sound |
| Analog gain | `3301vv` | `32` | `00` = 0 dB, `01` = +6 dB |
| Wide Sound | `7501vv` | `74` | XS levels `00`..`04` |
| Channel | `3701vv` | `36` | XS `00` stereo / `01` mono |
| Display content | `4301vv` | `42` | XS `00` volume / `01` logo |
| Display light | `4501vv` | `44` | XS `00` normal / `01` auto dim / `02` auto off |
| Auto power | `1B01vv` | `1A` | XS boolean |
| EQ band | `1102<index><raw>` | `10`, five bytes | XS dB = raw - 6, -6..+6 in 1 dB steps; X-2 dB = (raw - 6)*5/6 |
| Recall preset | `4901vv` | `48` | Slots `01`..`03`; XS RX `00` means Custom/Individuell |
| Save preset | `4701vv` | No verified acknowledgement | Slots `01`..`03`; saving alone does not activate the slot |

All listed XS TX/RX mappings are owner-verified through beta 6, including each indexed EQ
band and save/recall with restored EQ. That does not independently test every value in every
range. The 20 Hz crossover lower bound was observed on the device, not in an RX HEX capture.
Wide Sound, Channel, Display and Auto power are XS capabilities, not assumed for X-2.
The X-2 profile retains its original subset of RX fields and explicit-write optimistic core
states; only its input has a separately supported echo beyond the shared scalar fields.

| Raw input | XS-7500 | X-4000 / X-2 |
|---|---|---|
| `00` | AUX | AUX |
| `01` | Bluetooth | Bluetooth |
| `02` | Wireless | XLR |
| `03` | Coaxial 1 | AES |
| `04` | Coaxial 2 | Coax 1 |
| `05` | Optical 1 | Coax 2 |
| `06` | Optical 2 | Optical 1 |
| `07` | USB | Optical 2 |
| `08` | Port (HDMI-ARC) | USB |
| `09` | Unidentified; not offered | Port |

EQ indices `00`..`04` mean 60 Hz, 240 Hz, 1 kHz, 3.5 kHz and 16 kHz respectively.
Example: **`11020408` = 16 kHz +2 dB on XS**. Only the changed band is written; other bands
are neither copied nor defaulted. RX updates all five bands together, neutral `10050606060606`.
The obsolete full-state TX `1105...` failed on hardware and is rejected. No indexed XS RX
format is inferred from the indexed TX. The full RX decoder and EQ bulk query remain active.

## State synchronization and preset scope

After subscribing, XS sends the original three bulk queries plus the fourth extension:

```text
860d1e0a2022340e44604a6258c6e8
86042628321a
86072220242a749395
860410364248
```

X-2 uses the first three and its verified dedicated EQ query `400110`. XS never sends that
X-2-only trigger. Queries are spaced by 0.3 seconds. No status request writes HA settings back.

Bulk RX is `86 length (tag value-length value)...`, with an exact outer length. An entirely
zero suffix is padding, including odd-length padding: the owner capture
`860c740100000000000000000000` decodes Wide Sound zero. Invalid nonzero tails, unknown tags,
invalid values or malformed EQ frames cannot update state. Standalone and bulk fields use
the same profile decoder; repeated tags use the final raw occurrence, then value validation.

State has two separate aspects: the last confirmed value and a set of `pending_status` field
names awaiting RX. Refresh requests do not erase confirmed values. Only valid received fields
clear their pending flag, even if the value is unchanged; a query write completing, a timeout
or an unknown response never marks values fresh. A completed pass can therefore leave fields
pending. Genuinely unseen fields remain unknown. Disconnect marks entities unavailable;
new connections start a fresh snapshot. Early RX is retained and replayed to late listeners.

A confirmed recall from HA or the device reuses the central read path. Duplicate requests
are coalesced; new recalls during an in-flight read can request a trailing pass. Repeated bulk
active-preset snapshots do not cause feedback loops. `480100` means no active preset and
sends no recall-zero command; unknown `E40100` is ignored. The last confirmed sound settings
remain visible throughout recall while pending flags distinguish them from refreshed values.

An explicit XS save action sends `4701nn` **once**, then `4901nn` **once**, awaiting each GATT
write. Only real `4801nn` feedback updates the active preset and requests the central refresh.
No save acknowledgement exists: the save selector never claims success, and recall feedback
only proves which slot loaded, not whether the preceding save persisted. Failure never retries
the save automatically. X-2 retains its original save action and last-selected action display.

The [Nubert XS-7500 manual, sections 2 and 4.4, pages 10-12](https://www.nubert.de/media/95/25/b4/1656339489/nupro-xs-7500-manual.pdf#page=12)
distinguishes preset contents from global device controls. Presets store Sound-menu settings
(Bass, Mid-High, Balance, Loudness, Wide Sound, EQ), highpass, crossover and analog gain; the
manual also lists X-Room Calibration, which this integration does not control. Power, volume,
mute, input, Channel, Display and Auto power lie outside that documented preset-save list.
Owner tests specifically confirm saved EQ restoration. UI Configuration placement does not
change preset scope: Balance and Analog gain are there for organization but belong to presets.
The speaker performs storage; HA never builds/replays a saved settings snapshot.

## Safety and diagnostics

XS **`2F0101` displayed Reset all**. The complete `0x012F` opcode remains blocked, including
`2F0100`; pairing and factory reset are not implemented. Manual pairing produced no recognizable
BLE status notification, so there is no inferred pairing-state decoder. X-2 retains its original
`2F0100` pairing trigger. Unknown/unresolved models cannot connect or send commands. Validation
at the final write boundary prevents callers bypassing model restrictions. There is no automatic
capability probing through unknown writes.

All incoming/outgoing bytes are logged as `RX HEX` / `TX HEX` exclusively at DEBUG level,
before profile filtering. Parsed bulk subcodes and complete values include unsupported data.
No blanket redaction is applied to unknown opcodes or multi-byte values. Only positively
identified authentication fields should be redacted; none is identified in this protocol.
The integration sends no passcode. Enable packet logging only when needed and anonymize shared
logs, including addresses logged by Home Assistant and its Bluetooth libraries:

```yaml
logger:
  default: info
  logs:
    custom_components.nubert_ble.device: debug
    custom_components.nubert_ble.notifications: debug
```

## BLE transport

Service: `8e2ceaaa-0e27-11e7-93ae-92361f002671`; control characteristic:
`8e2cece4-0e27-11e7-93ae-92361f002671`. Discover the handle on each connection; never hard-code it.
Writes require `response=True`. The device uses indications despite its notify declaration and
can omit the CCCD. BlueZ tolerates this; CoreBluetooth does not. Only one BLE management client
can be connected. Reconnect uses capped backoff and failed sessions are disconnected before retry.

`notifications.py` first tries public `BleakClient.start_notify`. Only the specific missing-CCCD
error, an actual ESPHome backend, a discovered characteristic without CCCD and compatible runtime
attributes permit the fallback. Private access stays inside that adapter; no global patches,
`skip_cccd` option or device-specific enabling writes are assumed.

The raw proxy API receives `(handle, bytearray)`, translated to Bleak's `(characteristic, bytearray)`.
Returned stop/remove functions are registered in `_notify_cancels`. Explicit cleanup stops the
remote subscription and removes the callback; link loss removes local callbacks without network
calls. Cleanup is idempotent and late callbacks are ignored. Pending subscriptions are shielded,
awaited through the bounded 10-second API timeout and cleaned before unload completes.

Test baseline: Bleak 3.0.2, bleak-retry-connector 4.7.1, bleak-esphome 4.0.0, aioesphomeapi 46.25.0.
HA supplies the production BLE stack. Private-backend changes remain a compatibility risk.
References retained for the isolated workaround:

- [bleak-esphome issue #447](https://github.com/Bluetooth-Devices/bleak-esphome/issues/447)
- [awox_ble raw registration](https://github.com/cibkp89/awox_ble/blob/main/custom_components/awox_ble/device.py)
- [Connect.Z alternative](https://github.com/jakob8st8rm4nn/home-assistant-awox-connect-z/blob/main/custom_components/awox_connect_z/client.py)
- [bleak-esphome 4.0.0](https://github.com/Bluetooth-Devices/bleak-esphome/blob/v4.0.0/src/bleak_esphome/backend/client.py)
- [aioesphomeapi 46.25.0](https://github.com/esphome/aioesphomeapi/blob/v46.25.0/aioesphomeapi/client.py)

## Compatibility review against the original X-2 implementation

Compared with upstream `2983be2`, X-2 retains its input order, power polarity, scalar encoders,
tone/EQ limits, indexed EQ writes, original three bulk queries, dedicated EQ query, preset
actions and `2F0100` pairing trigger. Existing entity unique-ID suffixes and the integration
domain are unchanged; version-1 entries migrate to model-aware version 2. UI names and some
entity categories change, while user-customized entity names and existing entity IDs remain.

This is not identical state behavior: power and EQ no longer default to on/flat, and a new
connection resets the snapshot. X-2 power, mute, input and preset writes update optimistically
after a successful GATT write; this does not prove a physical state or successful preset save.
Power and active-preset RX are not inferred for X-2. Its save action still displays the last
selected slot and does not automatically recall it. Boolean RX now accepts only 0/1, EQ values
must be in range, and malformed/inexact-length frames are rejected instead of partially applied.
These differences are covered by automated checks; no new physical X-2 regression run is claimed.

The original HA minimum was 2024.1.0. The proposal supports 2026.11.0+, matching the native
[Marketplace baseline](https://contributors.home-assistant.io/marketplace/) and the BLE API
versions listed above. This is a conservative supported baseline, not a claim that the BLE
protocol requires 2026.11: local brands were introduced in 2026.3 and direct `probatio` imports
depend on the validation engine introduced in
[2026.9](https://contributors.home-assistant.io/blog/2026/09/30/probatio-validation-engine/).
Older releases were not validated with this integration; restoring their support would require
separate dependency/runtime checks, outside this release's scope. Local unit tests run on
Python 3.13 with HA boundaries stubbed; HA 2026.11 itself requires Python 3.14.2+ and was not
started as a full runtime in this workspace.

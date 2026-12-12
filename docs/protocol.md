# Nubert X-2 BLE Control Protocol

Reverse-engineered BLE GATT control protocol for the Nubert nuPro X-4000 active speaker. The
device advertises as `nubert X-2 <serial>` (`nubert X-2` is the internal platform name used by the
app and firmware, not a retail model designation). No vendor documentation or public API exists
for this protocol.

The original tables below describe X-4000/X-2. The XS-7500 differences and their evidence are
listed separately; command confirmation must not be interpreted as confirmation of readback.

## XS-7500 / X-BASE model profile

The owner confirmed bidirectional volume communication through an ESPHome proxy with beta 1:
HA volume writes work and external HDMI-CEC changes are reflected immediately. The same owner
tested the following input, power and mute commands directly. Beta 2 implements those mappings
in `models.py`; end-to-end beta 2 model/migration testing is still pending.

Input command bytes are `[0x0F][0x01][value]`: the existing 16-bit little-endian opcode is
`0x010F` (the command byte is `0x0F`, followed by the existing `0x01` header byte).

| Value | XS-7500 input | Full command |
|---|---|---|
| `0x00` | AUX | `0F0100` |
| `0x01` | Bluetooth | `0F0101` |
| `0x02` | Wireless | `0F0102` |
| `0x03` | Coaxial 1 | `0F0103` |
| `0x04` | Coaxial 2 | `0F0104` |
| `0x05` | Optical 1 | `0F0105` |
| `0x06` | Optical 2 | `0F0106` |
| `0x07` | USB | `0F0107` |
| `0x08` | Port (HDMI-ARC) | `0F0108` |

`0x09` is unidentified, excluded from the input list, and decoded as an unknown source.
The X-2 profile retains its original ten-input mapping, where `0x09` is Port.

| Action | XS-7500 command (owner-tested) | X-2 command (existing behavior) |
|---|---|---|
| On | `1F0100` | `1F0101` |
| Off | `1F0101` | `1F0100` |
| Mute | `4B0101` | `4B0101` |
| Unmute | `4B0100` | `4B0100` |

Power payload encoding and value decoding are profile-specific. Neither profile has a
verified power status source, so a guessed `0x011E` echo is not used to set power state.
Power is optimistic after successful writes; initial state is unknown on XS-7500, while
X-2 keeps its legacy assumption of on. This does not claim that a readback opcode cannot exist.

Input labels are decoded with the active profile and out-of-range values are unknown.
The X-2 `0E01<value>` input and `4A01<value>` mute echo handlers are not enabled for XS-7500
until those notification formats are verified. Successful HA input and mute writes update
state optimistically. The profile's input/power value decoders define model semantics but
do not establish notification opcodes. Beta 2 acceptance must capture external source and
mute changes separately. No power or input bulk-status subcode is guessed.

Only volume status fields are enabled for XS-7500 bulk decoding. The existing three bulk
queries used in the successful beta 1 test are retained, but this does not verify each queried
subcode. The dedicated EQ trigger is omitted; EQ/DSP/preset/pairing commands and entities are
not exposed on XS-7500 without evidence. X-2 retains its original controls and readback.
The CCCD transport adapter is unchanged. See [hardware test status](hardware-tests.md).

## Transport

- Single GATT service, single characteristic, value handle `0x000c`.
- Service UUID: `8e2ceaaa-0e27-11e7-93ae-92361f002671`
- Characteristic UUID: `8e2cece4-0e27-11e7-93ae-92361f002671`
- Client to speaker: ATT Write Request (`0x12`, requires `0x13` Write Response) to handle `0x000c`.
  Write Command (no response) is not accepted.
- Speaker to client: ATT Handle Value Indication (`0x1d`, requires `0x1e` Confirmation from the
  client). The characteristic's declared GATT property is `notify`, but the device always uses
  indications rather than notifications in practice.
- The characteristic exposes zero GATT descriptors; no CCCD is present. This is a device-side
  property, not a client artifact.
- CCCD absence makes CoreBluetooth (macOS) refuse to enable notify/indicate on this characteristic
  (`start_notify()` fails with `CBATTErrorDomain code=10`). BlueZ (Linux) enables indications on
  this characteristic without a CCCD. Bluetooth pairing does not change this behavior on either
  stack. ESPHome proxies have a separate subscription fallback described below; CoreBluetooth
  is not covered by it.
- Every "set" write produces an indication carrying the applied value, keyed by `opcode - 1` (see
  Packet format). This gives per-command confirmation without polling.

### ESPHome missing-CCCD fallback

The transport adapter in `custom_components/nubert_ble/notifications.py` first calls public
`BleakClient.start_notify`. It falls back only on the missing-CCCD `BleakError`, an actual
`ESPHomeClient` backend, a discovered Nubert control characteristic without a CCCD, and the
expected runtime capabilities. Handles come from service discovery on every connection.

The raw `aioesphomeapi.bluetooth_gatt_start_notify(address, handle, callback, timeout)` callback
receives `(handle, bytearray)`. The adapter translates this to the public Bleak callback's
`(characteristic, bytearray)`. It registers the returned stop/remove pair in the backend's
`_notify_cancels` for link-loss cleanup. Explicit teardown uses the returned stop coroutine
directly, then removes the callback; a lost connection only removes the local callback.
Removal is idempotent and late callbacks are ignored. Pending raw subscriptions are shielded
from task cancellation, awaited through their 10-second API timeout and cleaned up before
unload finishes. The device disconnects failed sessions before retrying.

Private accesses are restricted to `_backend`, `_client`, `_address_as_int` and
`_notify_cancels` in this adapter. Incompatible layouts and unrelated failures propagate to
the connection retry loop. No `skip_cccd` option is assumed, no globals are patched, and no
vendor-specific enabling byte or passcode is sent by the fallback.

References:

- [bleak-esphome issue #447](https://github.com/Bluetooth-Devices/bleak-esphome/issues/447)
  explains why REMOTE_CACHING subscriptions are undone when CCCD lookup fails. Its proposed
  `skip_cccd` option is not an implemented API in the versions reviewed here.
- [awox_ble reference](https://github.com/cibkp89/awox_ble/blob/main/custom_components/awox_ble/device.py)
  demonstrates raw registration and storing the cleanup pair. Its device-specific enabling
  write belongs to a different protocol and is not evidence for a Nubert command.
- [Connect.Z reference](https://github.com/jakob8st8rm4nn/home-assistant-awox-connect-z/blob/main/custom_components/awox_connect_z/client.py)
  contains a second raw notification workaround (`_async_start_status_notify`). It selects
  raw registration before calling the public API when the descriptor is absent. Here the
  public API is always tried first, as required for preserving working adapters.
- The [bleak-esphome 4.0.0 backend](https://github.com/Bluetooth-Devices/bleak-esphome/blob/v4.0.0/src/bleak_esphome/backend/client.py)
  defines notification ownership and disconnect cleanup. The
  [aioesphomeapi 46.25.0 client](https://github.com/esphome/aioesphomeapi/blob/v46.25.0/aioesphomeapi/client.py)
  defines the two returned cleanup functions.

API baseline: the [HA 2026.11.0 package constraints](https://github.com/home-assistant/core/blob/2026.11.0/homeassistant/package_constraints.txt)
pin Bleak 3.0.2 and bleak-retry-connector 4.7.1; its
[ESPHome manifest](https://github.com/home-assistant/core/blob/2026.11.0/homeassistant/components/esphome/manifest.json)
pins bleak-esphome 4.0.0 and aioesphomeapi 46.25.0. These are pinned only in test requirements;
the integration keeps its existing dependency declaration and lets HA supply its BLE stack.
The full 41-test suite also passes with bleak-esphome 4.1.0 substituted for 4.0.0;
no `skip_cccd` API is assumed there either.

Beta 1 now also has owner-reported physical XS-7500 volume reception and control through an
ESPHome proxy. This does not verify the additional X-2 fields below for XS-7500.
See README for the expanded beta 2 manual acceptance test.

## Packet format

```
[opcode: uint16 LE][payload: N bytes]
```

- Set opcodes have an odd low byte.
- The corresponding get/echo opcode is `set_opcode - 1` (even low byte); its payload is the
  new/current value.
- A separate opcode family (`0x86` prefix) requests a bulk status blob, returned as repeated
  `[subcode: u8][len: u8][value: len bytes]` tuples in a single indication.

## Opcode map

| Opcode (LE) | Function | Payload |
|---|---|---|
| `0x010B` | Volume | 1 byte. `dB = value - 100` |
| `0x010F` | Input select | 1 byte, 0-indexed: `0` AUX, `1` Bluetooth, `2` XLR, `3` AES, `4` Coax 1, `5` Coax 2, `6` Optical 1, `7` Optical 2, `8` USB, `9` Port |
| `0x011F` | Power on/off (X-2) | 1 byte, `0x01` on / `0x00` off; XS-7500 has opposite polarity |
| `0x0121` | Bass | 1 byte. `dB = (value - 20) * 0.5`, range 10-30 (-5..+5 dB) |
| `0x0123` | Mid-High | 1 byte. `dB = (value - 20) * 0.5`, range 10-30 (-5..+5 dB) |
| `0x0125` | Balance | 1 byte. `dB = (value - 20) * 0.5`, center 20 |
| `0x0127` | Highpass frequency | 1 byte, Hz, range 10-140 |
| `0x0129` | Sub crossover frequency | 1 byte, Hz, range 20-140 |
| `0x012F` | Bluetooth pairing mode | 1 byte, `0x00` (one-shot trigger) |
| `0x0133` | Analog gain | 1 byte, boolean (`0x01` = +6 dB, `0x00` = 0 dB) |
| `0x0140` | Query 5-band EQ | 1 byte, `0x10` (trigger; see EQ readback section) |
| `0x0147` | Save preset | 1 byte, target preset slot index (not a fixed trigger byte) |
| `0x0149` | Preset select | 1 byte, preset index |
| `0x014B` | Mute | 1 byte, boolean |
| `0x0211` | 5-band EQ | 2 bytes: `[band_index 0-4][value]`. `dB = (value - 6) * (5/6)`, range 0-12 (-5..+5 dB) |
| `0x022B` | Loudness | 1 byte, boolean |

## Status blob (bulk readback)

Three status-query byte strings are used, corresponding to distinct parameter groups:

```
860d1e0a2022340e44604a6258c6e8
86042628321a
86072220242a749395
```

Each returns repeated `[subcode: u8][len: u8][value]` tuples in a single indication. Querying all
three and merging by subcode gives the full readable state.

| Subcode | Mirrors opcode | Function |
|---|---|---|
| `0x0a` | `0x010B` | Volume |
| `0x20` | `0x0121` | Bass |
| `0x22` | `0x0123` | Mid-High |
| `0x24` | `0x0125` | Balance |
| `0x26` | `0x0127` | Highpass |
| `0x28` | `0x0129` | Sub crossover |
| `0x2a` | `0x022B` | Loudness |
| `0x32` | `0x0133` | Analog gain |
| `0x4a` | `0x014B` | Mute |

Input has the per-command echo described in Packet format. Power and the active preset
have no reliably confirmed readback in the existing implementation and remain optimistic;
do not infer their status format from the opcode pairing rule.

## 5-band EQ readback

The 5-band EQ (`0x0211`) is not carried by the bulk status blob under any subcode. It uses a
separate mechanism: writing `0x0140` with payload `0x10`, or writing any EQ band, produces an
indication shaped:

```
[subcode: 0x10][len: 0x05][band0][band1][band2][band3][band4]
```

containing all 5 live band values. `0x0140` is a pure query trigger; it has no other observed
effect on device state.

## Unresolved fields

| Field | Observed | Notes |
|---|---|---|
| Opcode `0x0048` | no payload | Even low byte suggests a get-style query; paired set opcode would be `0x0049` (Preset). Possibly re-queries the active preset. |
| Status subcode `0x00` | empty value | Present in every status blob response; likely a separator/marker rather than a parameter. |
| Status subcodes `0x1a`, `0x1e` | constant `0x00` | Did not change under any mapped parameter. |
| Status subcodes `0x34`, `0x44` | constant `0x02` | Ruled out as Input (stayed constant across 3 input switches). Untested against Preset. |

## Operational notes

- Only one BLE connection to the device is accepted at a time. A second client's connection
  attempt evicts the first; there is no coexistence.
- Two physical units may be present in range as a stereo pair, each independently addressable and
  independently controllable. BLE scans filtered by device name can match either unit; pin to a
  specific address once identified.
- The device's BLE address differs by host stack: CoreBluetooth (macOS) exposes a host-generated
  UUID rather than the underlying MAC; BlueZ (Linux) exposes the real MAC. These are not
  interchangeable between hosts.

## Reference implementation

- `custom_components/nubert_ble/` (in `nubert-ble-homeassistant`) — production integration
  implementing this protocol.
- `scripts/nubert_parse_btsnoop.py` — parses a PacketLogger BTSnoop capture into an ATT command
  timeline.
- `scripts/nubert_map_status.py` — BlueZ-only status-blob delta probing tool, used to derive the
  subcode map above.
- `scripts/nubert_replay.py` — single-command write replay (write-only; no live readback on
  CoreBluetooth, see Transport).

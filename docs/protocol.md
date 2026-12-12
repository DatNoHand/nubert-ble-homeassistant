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
in `models.py`; its power, volume, mute and input controls have since passed owner hardware tests.
That report does not separately establish every migration/override path.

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

Beta 5 adds the owner-confirmed RX mappings below. XS power `1E0100` means on and
`1E0101` means off; input `0E01vv` and mute `4A01vv` use the XS mapping and boolean values.
Individual notifications and bulk subcodes share the same model decoder. Unsupported or
invalid values do not change state. X-2 command polarity and codecs remain independent.
No power or EQ default is fabricated on either model; XS state is derived solely from RX.
The CCCD transport adapter is unchanged. See [hardware test status](hardware-tests.md).

### XS-7500 DSP writes verified for beta 3

These are historical owner-tested individual values. Beta 3 restricted writes to exactly
these values; beta 5 uses the subsequently supplied full ranges below. The existing tone
encoder `(value - 20) * 0.5` matches the observations; integer-Hz and boolean encoders also
match. Write evidence remains separate from the later confirmed RX evidence.

| Control | Verified command bytes | Observed result |
|---|---|---|
| Bass | `210110`, `210114`, `210118` | −2, 0, +2 dB |
| Mid-High | `230110`, `230114`, `230118` | −2, 0, +2 dB |
| Balance | `250110`, `250114`, `250118` | Right −2 dB, 0.0 dB, Left −2 dB |
| Loudness | `2B0200`, `2B0201` | Off, On |
| Highpass | `270128`, `27013C`, `270150` | 40, 60, 80 Hz |
| Subwoofer crossover | `29013C`, `290150`, `290164` | 60, 80, 100 Hz |
| Analog gain | `330100`, `330101` | 0, +6 dB |
| Recall preset | `490101`, `490102`, `490103` | Preset 1, 2, 3 |

Balance's signed value encodes **which channel is attenuated**: negative is right quieter,
positive is left quieter according to the observed display. It must not be relabeled as
negative pan-left or pan-right without clarifying attenuation. Equivalently, negative shifts
left (right attenuated), positive shifts right (left attenuated). The raw direction is preserved.
The specialized entity translation changes its label but not its `balance` unique-ID suffix.

Beta 5 no longer makes optimistic XS state changes after writes: device notifications win.
`490100` showed no recognizable action and is not offered or accepted by the XS writer.
Beta 6 adds an explicit save-preset action; Bluetooth pairing and reset remain excluded.

### Confirmed RX and TX evidence (updated for beta 6)

The owner supplied all RX mappings and the ranges below as practically confirmed. TX entries
marked **not hardware-verified** are enabled for the owner's next physical tests.
Their regular control entities are enabled by default;
they are written only after explicit user/control actions, never at connection or during refresh.

| Function | TX format | RX tag/subcode | Values / TX evidence |
|---|---|---|---|
| Power | `1F01vv` | `1E` | `00` on, `01` off; write verified |
| Volume | `0B01vv` | `0A` | raw = dB + 100, −100..0 dB; write verified |
| Mute | `4B01vv` | `4A` | `00` off, `01` on; write verified |
| Input | `0F01vv` | `0E` | `00`..`08`, mapping above; write verified |
| Bass | `2101vv` | `20` | raw `00`..`28`; individual writes above verified |
| Mid-High | `2301vv` | `22` | raw `00`..`28`; individual writes above verified |
| Balance | `2501vv` | `24` | raw `00`..`28`; individual writes above verified |
| Loudness | **`2B02vv`** | `2A` | `00` off, `01` on; write verified; retain `02` TX header |
| Wide Sound | `7501vv` | `74` | `00`..`04`; **write verified in beta 5 hardware tests** |
| Equalizer | `1102<index><raw>` | `10` (full five bands) | index `00`..`04`, raw `00`..`0C`; **not hardware-verified** |
| System highpass | `2701vv` | `26` | 10..140 Hz, 1 Hz steps; individual writes above verified |
| Subwoofer crossover | `2901vv` | `28` | 20..140 Hz, 1 Hz steps; individual writes above verified |
| Analog gain | `3301vv` | `32` | `00` 0 dB, `01` +6 dB; write verified |
| Channel | `3701vv` | `36` | `00` stereo, `01` mono; **write verified in beta 5 hardware tests** |
| Recall preset | `4901vv` | `48` | `01`..`03`; write verified; RX `00` = custom/no active preset |
| Save preset | `4701vv` | No verified acknowledgement | slots `01`..`03`; **not hardware-verified** |
| Display content | `4301vv` | `42` | `00` volume, `01` logo; **write verified in beta 5 hardware tests** |
| Display light | `4501vv` | `44` | `00` normal, `01` auto dim, `02` auto off; **write verified in beta 5 hardware tests** |
| Auto power | `1B01vv` | `1A` | `00` off, `01` on; **write verified in beta 5 hardware tests** |

Command bytes, tags and raw values are hexadecimal; frequency ranges are decimal Hz. The
20 Hz subwoofer lower bound was confirmed at the device, not in the received HEX capture.
The owner-supplied full ranges are accepted; the historic individual write captures do not
independently prove every possible value in those ranges.

Tone/balance encode `round(dB * 2 + 20)`, decode `(raw - 20) / 2`, range −10..+10 dB in
0.5 dB steps. Frequency values are direct unsigned integers. Loudness and Wide Sound are
independent; a combined notification updates both without conflating them.

EQ RX is `10 05 B1 B2 B3 B4 B5`, in order 60 Hz, 240 Hz, 1 kHz, 3.5 kHz, 16 kHz.
Each raw band decodes as `raw - 6` dB (−6..+6, whole dB), with neutral `10050606060606`.
All five raw values are stored together. **The beta 5 `11 05 B1 B2 B3 B4 B5` TX format failed
the hardware test and is removed/blocked.** Beta 6 reuses the original integration's indexed
`11 02 <index> <raw>` write, with XS raw = dB + 6. Index `00` = 60 Hz, `01` = 240 Hz,
`02` = 1 kHz, `03` = 3.5 kHz, `04` = 16 kHz. Example: **`11020408` = 16 kHz +2 dB**.
Only that band is transmitted; there is no read-modify-write of the other four bands, so
their values can remain unknown. The indexed XS write still requires hardware verification;
the existing full RX decoder and EQ bulk query are retained. X-2 keeps its indexed format
and its own different EQ dB formula. XS does not infer a new indexed RX echo from this TX.

The explicit save action sends `470101`, `470102` or `470103`, exactly once per action.
It is a separate Configuration select with the original `_save_preset_select` unique ID.
There is no verified save acknowledgement: a GATT write response is transport acceptance,
not evidence that the slot was saved. XS does not display a successful save, update the active
preset, issue an automatic recall or retry the save. No save command is part of startup,
refresh, reconnect or preset-recall processing.

### Initial and preset status synchronization

After notification subscription, start/reload/reconnect run the original three bulk queries
and the additional XS query **`860410364248`** (EQ, Channel, Display content, Preset).
The owner confirmed this extended query, initial synchronization, recalls through HA and the
device, and automatic reconnect with complete status refresh in beta 5 hardware tests.
Wide Sound `74`, Display light `44` and Auto power `1A` are in the original
queries. The legacy X-2 `400110` EQ trigger is not used on XS-7500.

Bulk RX is `86 <length> <tag> <value-length> <value> ...`. An entirely zero suffix is
padding, including an odd number of zero bytes. The exact owner capture
`860c740100000000000000000000` decodes Wide Sound as zero. Nonzero malformed tails or
incorrect outer lengths remain rejected; unknown tags cannot mutate state. EQ's five-byte
value uses the same decoder whether standalone or nested in bulk.

Connection setup starts with an unknown snapshot, subscribes before querying, and never
writes saved or assumed HA settings back. Late entity listeners receive the retained snapshot;
subsequent updates notify every registered entity. No reply means unknown, not zero or flat.

Confirmed `480101`..`480103` (or corresponding bulk values) indicate a loaded preset. Since
recall does not individually announce changed DSP parameters, it invalidates stale settings
and requests the same read sequence. The event is independent of which HA entity or physical
remote initiated it. Concurrent requests and duplicate confirmations are coalesced. A new
standalone recall during an in-flight read schedules a trailing pass; preset fields in query
responses do not recursively request more reads. `480100` records custom/no active preset,
is displayed as Custom/Individuell, offers no recall-zero write and does not trigger a recall
refresh. Selecting the display-only `custom` option sends nothing. Unknown `E40100` is ignored.

The Configuration refresh button calls the same coalesced read path. Ordinary refreshes keep
last confirmed values, including while requests are in flight or an active preset is repeated
in a delayed bulk reply. Initial or unchanged bulk preset status is not a new recall. An actual
recall only invalidates affected DSP/EQ state; power, input and configuration status remain
available. New connections still discard the old snapshot to avoid presenting disconnected
state as newly confirmed. Missing or invalid fields cannot invent values.

### Potentially destructive opcode: `0x012F`

**Do not replay `2F0101` on XS-7500.** The owner observed the display **“Reset all”**.
This establishes potentially destructive behavior, not that a complete factory reset was
performed. It is not a verified XS Bluetooth-pairing command. The entire opcode is explicitly
blocked for XS, including `2F0100`; no pairing entity is supplied.
Manual Bluetooth pairing on the device produced no recognizable BLE status notification in
the owner's hardware test. No pairing-state decoder or pairing/reset command is inferred.

The X-2 implementation retains its original pairing button payload `2F0100`. The owner also
reports `2F0101` as pairing behavior on X-4000. Neither observation transfers to XS-7500.
Unknown/unresolved models have no default X-2 profile and cannot connect, prime or write.
The final packet-writing boundary enforces the model policy, so a direct packet call cannot
bypass the block. The integration never writes unknown opcodes to discover capabilities.

### DEBUG diagnostics and unknown frames

The existing status queries and validated control writes are logged as `TX HEX`; incoming
bytes are logged completely as `RX HEX` **before** parsing and profile filtering, including
unknown opcodes and malformed packets. Every parsed
bulk subcode is logged separately, including unsupported ones. A scalar example is
`RX bulk subcode=0x20 value=18`, which also decodes as +2 dB bass on XS-7500.
Duplicate TLV fields retain their original order in the RX trace.

Unknown packet bodies and multi-byte bulk values are printed in full HEX, without blanket
redaction. Only positively identified authentication data should be redacted; no authentication
fields have been identified in the documented protocol, so no guessed opcode or content filters
are applied. No authentication operation is added. All trace messages use DEBUG and omit
identifying device metadata. Existing external
HA/library error messages should still be anonymized before sharing.

Malformed bulk lengths/TLVs and non-exact EQ layouts are rejected. Unrecognized or model-filtered
packets cannot change state or trigger entity updates. Diagnostic logging never enables a
decoder or sends an experimental command. README describes enabling the logger.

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
See README for the current manual acceptance test.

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

# Hardware test status

This record distinguishes owner-reported physical tests from local automated validation.
It contains no physical addresses, proxy hostnames, credentials or device-specific serials.

## v0.2.0-beta.1: XS-7500 through an ESPHome Bluetooth proxy

The owner reported a successful real test with a Nubert nuPro XS-7500 advertising as
`nubert X-BASE`:

| Check | Result |
|---|---|
| BLE connection | Passed |
| Entity availability | Passed |
| Set volume from Home Assistant | Passed |
| External HDMI-CEC volume changes | Reflected immediately in Home Assistant |
| Input selection transport | Works; beta 1 labels/mapping were still X-2 |
| Bidirectional communication with missing-CCCD fallback | Confirmed by the checks above |

The exact HA, ESPHome firmware and installed BLE-library versions were not supplied in that
report. Do not infer firmware versions from the local test requirements. Proxy restart,
unload/slot release and physical X-2 regression checks were not included in the report.

Separately, the owner confirmed XS-7500 input values `0x00` through `0x08`, on/off
`1F0100` / `1F0101`, and mute/unmute `4B0101` / `4B0100` using direct BLE commands.
`0F0109` remains unidentified. These are command tests, not status-frame captures.

## v0.2.0-beta.2: owner-reported successful core controls

Profiles, automatic detection, model override, entry migration, input/power payloads and
profile-aware decoding have automated tests. The original transport tests are retained, and
the CCCD adapter is unchanged from beta 1. Home Assistant boundaries in flow/entity tests
are stubbed; no full HA runtime or Marketplace installation test is claimed.

The owner reported successful beta 2 hardware tests for power on/off, bidirectional volume,
mute/unmute and input selection. These results verify the write/control behavior. They do
not provide source, mute, power or DSP status frames. Migration/override, proxy restart and
unload were not separately enumerated in the report.

## v0.2.0-beta.3: evidence matrix

"Write verified" means the owner tested the listed command/value on the real XS-7500.
"Readback verified" means external changes are reflected in HA, not merely an optimistic
update after a write. "Unverified" does not mean the feature cannot exist.

| Function | Write status | Readback status | Beta 3 behavior |
|---|---|---|---|
| Volume | Write verified (beta 1/2) | Readback verified, including HDMI-CEC | Existing bidirectional path |
| Power | Write verified (beta 2) | Unverified | Optimistic |
| Mute/unmute | Write verified (beta 2) | Unverified | Optimistic |
| Inputs 0..8 | Write verified (beta 2) | Unverified | Optimistic; code 9 excluded |
| Bass, Mid-High | Write verified: −2, 0, +2 dB | Unverified | Discrete number controls; optimistic |
| Balance | Write verified: Right −2, 0, Left −2 dB | Unverified | Raw signed values −2, 0, +2; explicit attenuation label |
| Loudness | Write verified: off/on | Unverified | Switch; optimistic |
| Highpass | Write verified: 40/60/80 Hz | Unverified | Discrete number control; optimistic |
| Subwoofer crossover | Write verified: 60/80/100 Hz | Unverified | Discrete number control; optimistic |
| Analog gain | Write verified: 0/+6 dB | Unverified | Switch; optimistic |
| Recall preset | Write verified: slots 1/2/3 | Unverified | Select/sound mode; clears stale optimistic DSP values |
| Preset value 0 | No recognizable action observed | Unverified | Not offered or accepted |
| 5-band EQ, save preset | Unverified | Unverified | Disabled |
| XS pairing opcode `2F0101` | Displayed “Reset all”; potentially destructive | Not a pairing verification | Entire `0x012F` opcode blocked, no button |

No complete numeric range is inferred from individual values. Original X-4000/X-2 controls,
range declarations and supported decoders are retained. The additional XS functions and
guards have local automated tests; beta 3 itself still requires an integrated hardware run.
No live commands, probes, reset tests or deployments were performed by this development run.

Still to verify separately:

- Upgrade/migration with the existing XS-7500 entry; model detection/override and unchanged IDs.
- Beta 3 DSP UI steps, balance label/direction and optimistic updates against the display.
- Repeat volume writes and HDMI-CEC updates with beta 3.
- Capture/verify input, mute, power and DSP notification formats through DEBUG logs.
- Proxy restart recovery, unload/slot release and X-4000/X-2 control regressions.

See the README acceptance procedure. EQ, save preset and Bluetooth pairing remain disabled.
Do not repeat the potentially destructive pairing-opcode experiment to verify the block;
its enforcement is tested against mocked transports.

## v0.2.0-beta.4: diagnostic logging only

Beta 4 removes blanket redaction of unknown RX payloads and multi-byte bulk values. All RX/TX
packets are logged in full HEX at DEBUG level; no authentication payload layout is currently
identified. Protocol behavior, verified capabilities and the evidence matrix above are unchanged.
Existing automated logging tests cover the updated policy. No new hardware run or additional
readback verification is claimed for beta 4.

## v0.2.0-beta.5: supplied protocol evidence and synchronization

The owner supplied practically confirmed XS-7500 RX mappings for power, volume, mute,
input, all tone controls, Loudness, Wide Sound, EQ, highpass/crossover, Analog gain, Channel,
Preset, Display content/light and Auto power. Tone/balance ranges are −10..+10 dB in
0.5 dB steps, EQ −6..+6 dB in whole dB, highpass 10..140 Hz and crossover 20..140 Hz.
The crossover lower bound was observed on the device, not in a received HEX capture.
Confirmed RX is readback evidence; command and range evidence is separated in the
[current protocol table](protocol.md#confirmed-rx-and-tx-evidence-updated-for-beta-6).

Local tests exercise the common standalone/bulk decoder, zero padding, unknown/invalid
frames, device-authoritative state, complete EQ writes, default-enabled controls, early
notifications, listener replay/removal, real Bleak/ESPHome subscription boundaries, start,
reload, reconnect, cancellation and coalesced recall refreshes. The CCCD adapter is unchanged.
No physical commands, deployment or full HA runtime were used in development.

Still to test on the real device through HA:

- Initial synchronization of all entities after startup/reload/reconnect with changed settings;
  confirm the additional `860410364248` response and raw EQ/Channel/Display/Preset fields.
- All new controls and RX confirmation, full ranges, correct balance direction, independent
  Loudness/Wide Sound, and preservation of four EQ bands when changing the fifth.
- Recall through both HA controls and the physical remote, followed by actual DSP readback;
  custom preset zero, duplicate confirmations and no query feedback loop.
- Proxy restart, unload/slot release and physical X-2 regressions. Confirm no writes restore
  old HA values on any connection; missing fields must remain unknown.

Existing unique IDs and config entries are retained. The README contains the acceptance steps.
Preset Save, XS pairing and reset remain excluded; do not repeat reset-opcode experiments.

## v0.2.0-beta.6: beta 5 hardware results and targeted corrections

The owner confirmed XS-7500 TX `75` (Wide Sound), `37` (Stereo/Mono), `1B` (Auto power),
`43` (Display content) and `45` (Display light). Extended bulk queries, initial state
synchronization, preset recall through HA and at the device, and automatic reconnect with
complete status refresh passed the real-device tests. This report does not enumerate every
possible raw value or every HA/ESPHome version.

The full EQ `1105...` write did not work. Beta 6 replaces it with the original indexed
format and retains the complete RX/bulk path. The replacement and the explicit save-preset
action have their separate TX verification status in the protocol table. The owner observed
no recognizable BLE status notification from manual Bluetooth pairing at the device.

Local validation adapts the existing EQ, save, entity-category and synchronization tests.
One additional scenario covers the new refresh button, concurrent presses, retention of
confirmed state and a delayed repeated bulk preset reply. No CCCD changes or physical
commands were made during development; the HA boundary remains stubbed on Windows.

Remaining real-device checks for beta 6:

- Indexed EQ, especially 16 kHz +2 dB (`11020408`), full RX update and unchanged other bands.
- Explicit saves to slots 1–3, checked through a separate subsequent recall; no claimed
  confirmation or automatic save/recall/retry.
- Refresh button with stable visible state, Configuration grouping, Custom/Individuell and
  short ascending EQ names. Existing IDs and user-customized names must remain intact.
- Repeat automatic lifecycle/recall synchronization and X-2 controls as regressions.

XS pairing and factory reset remain blocked. No HA deployment or merge into main was performed.

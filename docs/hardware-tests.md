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

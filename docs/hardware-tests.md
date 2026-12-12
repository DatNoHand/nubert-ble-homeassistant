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

## v0.2.0-beta.2: model-aware integration

Profiles, automatic detection, model override, entry migration, input/power payloads and
profile-aware decoding have automated tests. The original transport tests are retained, and
the CCCD adapter is unchanged from beta 1. Home Assistant boundaries in flow/entity tests
are stubbed; no full HA runtime or Marketplace installation test is claimed.

Still to verify on hardware:

- Upgrade/migration with the existing XS-7500 entry; model detection/override and unchanged IDs.
- All nine input labels against the physical device; on/off and mute/unmute from HA.
- Repeat volume writes and HDMI-CEC updates with beta 2.
- Capture/verify input and mute notification formats. Power status remains unverified.
- Proxy restart recovery, unload/slot release and X-4000/X-2 control regressions.

See the README acceptance procedure. DSP, EQ, loudness, analog gain, presets and pairing
trigger behavior on XS-7500 remain unverified and are not exposed by its profile.

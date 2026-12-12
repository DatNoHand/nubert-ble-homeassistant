# Hardware evidence and remaining checks

Owner-reported tests use a Nubert nuPro XS-7500 advertising as `nubert X-BASE` through an
ESPHome Bluetooth proxy. Exact HA/ESPHome firmware versions were not supplied. Local test
requirements are a development baseline, not evidence of installed device versions.

| Area | Write/control evidence | Readback / lifecycle evidence |
|---|---|---|
| BLE / missing CCCD | Successful bidirectional transport since beta 1 | Entities available, immediate HDMI-CEC volume updates |
| Power, mute, inputs | Confirmed with beta 2 | Confirmed RX mappings and subsequent synchronization tests |
| Bass, Mid-High, Balance, filters, Loudness, analog gain | Owner-supplied commands/ranges | Confirmed RX mappings; Loudness independent of Wide Sound |
| Wide Sound, Channel, Display content/light, Auto power | Confirmed in beta 5 hardware tests | Initial state and subsequent RX reflected in HA |
| All five indexed EQ bands | Confirmed in beta 6; other bands preserved | Full five-band RX and bulk path work |
| Preset Save / Recall | Confirmed in beta 6, including restored EQ | Save has no recognizable RX acknowledgement; saving alone does not activate |
| Automatic start/reload/reconnect/recall reads | Confirmed through beta 6 | Full status refresh after HA and device recalls and automatic reconnect |
| Manual refresh / UI / translations | Confirmed with beta 6 | Configuration groups and new entities work |
| XS pairing / reset | Not implemented; `2F0101` displayed Reset all | Manual pairing produced no recognizable BLE status notification |

Historic `1105...` full EQ writes failed and are rejected. The 20 Hz crossover lower bound
was seen on the device, not in an RX HEX capture. Individual writes and supplied ranges do
not mean that every numeric value or firmware version has been tested. Global/preset scope
and source attribution are in the [protocol reference](protocol.md#state-synchronization-and-preset-scope).

The owner reports that beta 7 works in the integrated hardware tests performed so far.
No separate per-case results or additional firmware versions were supplied. The beta 7
acceptance scope is recorded below without treating each item as individually verified:

- Last confirmed values stay visible during recall and manual reads; new RX updates each
  entity. Missing fields are not treated as fresh; disconnect remains unavailable and
  reconnect does not restore cached HA settings to the speaker.
- Explicit XS Save sends save once then recalls the same slot. Active preset and sound state
  follow actual RX; the save selector does not claim successful storage or retry the save.
- Alphabetical Tone/Ton groups, unprefixed Preset/Klangprofil, Balance and Analog gain under
  Configuration; existing entity IDs, unique IDs and customized names survive the upgrade.

Remaining regression checks: repeat X-2, proxy restart and unload/connection-slot release tests.

Automated tests cover pure codecs, model guards, device-authoritative state/freshness,
entity updates, migration, translations, cancellation and reconnect. Real Bleak/ESPHome classes
use a mocked proxy API; HA boundaries are stubbed on Windows. Local results do not replace
full HA/Marketplace installation or physical regression checks. No HA deployment is automated.

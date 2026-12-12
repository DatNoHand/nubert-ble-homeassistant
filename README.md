# Nubert BLE for Home Assistant

Local BLE control for **Nubert nuPro X-4000 / X-2** and **nuPro XS-7500**, including
active ESPHome Bluetooth proxies. The original X-2 implementation is preserved;
XS-7500 support is based on owner hardware tests. This is a community integration.
Fork of [DatNoHand/nubert-ble-homeassistant](https://github.com/DatNoHand/nubert-ble-homeassistant).

## Installation and model selection

Requires **Home Assistant 2026.11.0+**, Bluetooth integration and either Linux/BlueZ
or an active ESPHome proxy with a free connection slot. Only one BLE management
connection is possible: close X-Remote/nRF Connect when using Home Assistant.
The missing-CCCD workaround is ESPHome-specific; it does not fix CoreBluetooth/macOS.

- **Marketplace/HACS:** add this fork as a custom integration repository, select
  Nubert BLE and enable pre-releases to install a beta. Catalog approval is not claimed.
- **Manual:** copy `custom_components/nubert_ble/` into HA's `config/custom_components/`
  directory and restart. Add Nubert BLE through Settings > Devices & services.

Automatic detection recognizes `nubert X-2 <suffix>` and `nubert X-BASE` (XS-7500).
If ambiguous, select the model explicitly during setup or through **Configure**.
Saving the model option reloads the entry. Unknown models cannot connect or send commands.
Existing entries migrate without changing the domain `nubert_ble`, address or unique IDs;
do not delete/recreate entries for an update. Back up HA before upgrading.

## Functions

| Function | X-4000 / X-2 | XS-7500 |
|---|---|---|
| Power, volume, mute, inputs | Original model semantics | Verified, including HDMI-CEC volume updates |
| Bass / Mid-High / Balance | -5..+5 dB, 0.5 dB | -10..+10 dB, 0.5 dB |
| Five-band EQ | Original indexed codec | Verified indexed writes, -6..+6 dB, 1 dB |
| Highpass / subwoofer crossover | 10..140 / 20..140 Hz | Same Hz ranges and 1 Hz steps |
| Loudness / analog gain | Supported | Verified; analog gain 0/+6 dB |
| Recall / save slots 1-3 | Original controls | Verified; explicit save then activates that slot |
| Wide Sound, Channel, Display, Auto power | Not added | Verified; enabled by default |
| Bluetooth pairing | Original trigger | Excluded, along with factory reset |

XS inputs are AUX, Bluetooth, Wireless, Coaxial 1/2, Optical 1/2, USB and Port (HDMI-ARC).
Code `09` is unidentified and excluded. Negative balance attenuates the right channel
(shifts left); positive attenuates the left channel (shifts right).
Loudness and Wide Sound are independent. See [protocol details and evidence](docs/protocol.md).

XS state comes from actual RX feedback. Start, reload, reconnect, confirmed preset recall
and the **Refresh status** button share one coalesced read path. Last confirmed values stay
visible during refresh; internally, pending fields remain pending until valid RX arrives.
Missing replies or failed reads never turn cached values into newly confirmed values.
A lost connection makes entities unavailable; a new connection starts with unknown state.
No cached HA settings are written back to initialize the speaker.

Explicit XS **Save preset** sends save once, then recall once. Only actual preset RX triggers
status synchronization. There is no save acknowledgement, so the save selector remains
unknown; loading a slot does not independently confirm that the preceding save succeeded.
Preset raw zero is shown as **Custom / Individuell**, with no recall-zero write.

## Entity names and configuration

Klangprofil / Preset stays unprefixed. Sound controls use short alphabetically ordered groups:
**Ton/Tone 1** Bass and Mid-High, **2** Loudness and Wide Sound, **3 EQ 1-5** ascending from
60 Hz to 16 kHz, and **4** Highpass and Subwoofer. The media player keeps its device name.
Sliders and step sizes are unchanged; there are no custom cards or child devices.

**Configuration:** Balance, Analog gain, Channel, Display content/light, Auto power,
Save preset and Refresh status. Other sound controls remain under **Controls**.
On reload, HA updates the integration-provided names and categories using the existing
unique IDs. Existing entity IDs and user-customized names are retained; customized names
can naturally change the sort order. This uses HA's [normal entity registration](https://github.com/home-assistant/core/blob/dev/homeassistant/helpers/entity_registry.py),
without rewriting IDs or resetting user preferences. English and German translations are included.

## Diagnostics and limitations

Enable complete packet traces when needed:

```yaml
logger:
  default: info
  logs:
    custom_components.nubert_ble.device: debug
    custom_components.nubert_ble.notifications: debug
```

`TX HEX`, `RX HEX` and bulk subcode/value messages are DEBUG-only and retain unknown payloads.
Only positively identified authentication data should be redacted; none is identified in the
documented protocol. Anonymize logs before sharing, including HA/library address information.

- XS `2F01..` is strictly blocked: `2F0101` displayed **Reset all**. Manual device pairing
  produced no recognizable BLE status notification; no pairing/reset operation is inferred.
- X-2 power/preset readback remains unverified; its explicit-write optimistic core behavior
  is retained. XS controls wait for actual feedback. No default on/flat state is fabricated.
- The isolated ESPHome CCCD fallback depends on guarded private backend attributes. It first
  tries regular `start_notify`; incompatible layouts fail and reconnect rather than silently
  operating without reception. [Transport/API references](docs/protocol.md#ble-transport).
- Owner hardware tests passed through beta 6; the new save-then-activate sequence and retained
  values during recall still need an integrated beta 7 run. [Hardware evidence](docs/hardware-tests.md).

## Development

Install `requirements-test.txt` in a virtual environment and run `python -m pytest tests/`.
The tests use real Bleak/ESPHome classes with a mocked proxy API and stub HA boundaries;
they do not replace a full HA runtime, Marketplace installation or physical regression run.
No automatic HA deployment is performed. License: [MIT](LICENSE).

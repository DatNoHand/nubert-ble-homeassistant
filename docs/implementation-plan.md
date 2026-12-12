# XS-7500 and ESPHome implementation plan

## Repository review

The repository contains five entity platforms, one address-based config flow (version 1),
one persistent `NubertDevice` per config entry, shared constants and pure protocol helpers.
`__init__.py` starts/stops the device while loading/unloading platforms. Entities subscribe
to device listeners and mostly rely on BLE push state; power/preset are optimistic.
Discovery matches the service UUID, not a model name. There is no model profile abstraction.
`media_player.py` uses a global X-2 input list and hard-coded power payloads.
`device.py` decodes bulk blobs, echoes and EQ pushes using shared X-2 assumptions.

The initial test suite has 15 pure protocol tests and no connection or config-flow tests.
There was no test dependency file or CI workflow. The manifest declares
`bleak-retry-connector>=3.0.0`, depends on HA Bluetooth and keeps domain `nubert_ble`.
`hacs.json` declares HA 2024.1.0 as its existing minimum; this transport change does not
raise it or establish coverage of every HA version since then. MIT license retained.
No repository AGENTS.md instructions were found. All tracked source/config/documentation
files were reviewed; no HA deployment was performed.

The local Python is 3.13.4. Initially installed Bleak 1.1.1/aioesphomeapi 42.7.0 are not
the HA 2026.11 baseline. A repository-local `.venv` is used for the pinned API tests in
`requirements-test.txt`; global packages are not changed. See the protocol document for
upstream versions and reference implementation links.

## Stage 1: notification transport only

| Files | Change | Risk / validation |
|---|---|---|
| `custom_components/nubert_ble/notifications.py` (new) | Public notify first; narrowly gated ESPHome raw subscribe; adapt callback; own stop/remove lifecycle | Private backend attributes may change. Guard shape and backend type, propagate failures, test real backend APIs. |
| `custom_components/nubert_ble/device.py` | Per-connection subscription; finally cleanup, await shutdown; reject stale disconnects | Avoid proxy slot/callback leaks on failed priming, cancellation, unload or reconnect. Test these paths. |
| `tests/conftest.py`, `tests/test_notifications.py`, `tests/test_device.py`, `requirements-test.txt` (new) | Network-free transport/lifecycle regression suite with real BLE libraries | HA core imports are stubbed; does not replace Linux/HA acceptance checks. Preserve existing protocol tests. |
| `README.md`, `docs/protocol.md`, this plan | Supported transport path, API evidence, acceptance procedure and limits | Do not imply XS-7500 protocol verification from unrelated lamp workarounds. |

Stage 1 does not change model discovery, entries, entity IDs, input codes, power/mute,
status decoding or opcode queries. The raw workaround must not copy the lamp protocol's
`0x01` write to its characteristic. No passcode requirement is inferred.

Validation: all 41 tests pass with the pinned HA 2026.11 BLE API baseline and with
bleak-esphome 4.1.0 substituted for 4.0.0 (15 original protocol tests plus 26 transport and
lifecycle cases). Python compilation and `git diff --check` pass. Full HA runtime,
Marketplace validation and physical speaker/proxy acceptance remain pending.

Gate for stage 2: real XS-7500 over ESPHome receives initial and external volume updates,
recovers after proxy restart and releases the connection on unload. Also recheck the
regular X-2/BlueZ path. Transport subscription success alone does not satisfy this gate.
The acceptance procedure is in README; results must be recorded before claiming support.

## Stage 2: deferred until the real-device gate passes

| Files | Planned work | Risks / required tests |
|---|---|---|
| New model profile module; `const.py`, `media_player.py`, `device.py`, `protocol.py` | Preserve X-2 defaults; separate XS-7500 input mapping, power payloads and status decoding | User-reported XS-7500 inputs 0..8 differ from X-2, power polarity is reversed. Keep input 9 unsupported. Verify status echoes/bulk fields independently. |
| `config_flow.py`, `manifest.json`, `strings.json`, `translations/en.json` | Recognize `nubert X-BASE`; allow explicit model selection/override | Name/service matching may be ambiguous. Preserve address unique IDs, domain and existing v1 entries; test discovery, duplicates and migration/default behavior. |
| Entity platforms and tests | Route model-dependent behavior through profiles; retain X-4000/X-2 functionality | Wrong power or source writes can be valid but harmful to use. Test exact confirmed payloads for each profile and unknown status values. |
| README, protocol docs, metadata/checks | Separate original X-2 evidence, user-tested XS-7500 commands and newly captured status evidence; validate HA/Marketplace packaging | Do not call unexplored opcodes verified. Keep `hacs.json` and MIT license; verify full HA 2026.11+ runtime and packaging separately. |

User-reported XS-7500 evidence is the input payload sequence AUX, Bluetooth, Wireless,
Coaxial 1/2, Optical 1/2, USB, Port (HDMI-ARC) for `0F01` values `00` through `08`;
`1F0100` on / `1F0101` off; `4B0101` mute / `4B0100` unmute. This plan records that
report, not additional hardware verification. `0F0109` remains unidentified and excluded.
Immediate X-Remote HDMI-CEC volume updates motivate checking unsolicited status reception,
but do not establish its wire format. No new or speculative opcode is required in stage 1.

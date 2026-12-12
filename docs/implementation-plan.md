# XS-7500 and ESPHome implementation plan

## Repository review before implementation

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
lifecycle cases). Python compilation and `git diff --check` passed. Full HA runtime and
Marketplace validation remain pending. The owner has since reported a successful physical
XS-7500/ESPHome beta 1 test; see [hardware-tests.md](hardware-tests.md).

The owner confirmed connection, available entities, HA volume writes and immediate HDMI-CEC
volume updates and authorized stage 2. Proxy restart, unload/slot release and physical X-2
regression checks were not included in that report and remain acceptance work. This is
stronger evidence than subscription success alone, without implying those other checks passed.

## Stage 2: implemented for v0.2.0-beta.2

| Files | Implementation | Risks / required tests |
|---|---|---|
| `models.py`, `model_config.py`, `media_player.py`, `device.py` | Immutable profiles preserve X-2 controls and separate XS-7500 source/power semantics, supported opcodes and status fields | Input 9 excluded for XS. Input/power value decoders do not invent status sources. XS input/mute echo opcodes stay disabled until verified; volume transport is physically confirmed. |
| `__init__.py`, `config_flow.py`, `manifest.json`, translation JSON | Name-based discovery, explicit override, v1-to-v2 migration; latest advertised name precedes title; unknown entries stay automatic and retry | Domain, address/entry/entity identity retained. Duplicate, override, offline and migration paths have tests with HA boundaries stubbed. OptionsFlowWithReload handles option changes. |
| Entity platforms and tests | Gate unsupported functions using profile capabilities and reject unsupported writes; keep all X-2 platforms | XS exposes basic media controls only. Old extra XS registry entities are not deleted and may remain unavailable. Test actual outgoing packets, profile-aware readback and failed-write state handling. |
| README, protocol/hardware docs, metadata | Separate evidence from beta 1 and pending beta 2 acceptance; version `0.2.0-beta.2`, label Nubert BLE, HA minimum 2026.11.0 | Current HA options/forms APIs use OptionsFlowWithReload and Probatio. Pin the real validator in tests. Preserve `hacs.json` and MIT license. Full HA/Marketplace and beta 2 hardware acceptance remain pending. |

User-reported XS-7500 evidence is the input payload sequence AUX, Bluetooth, Wireless,
Coaxial 1/2, Optical 1/2, USB, Port (HDMI-ARC) for `0F01` values `00` through `08`;
`1F0100` on / `1F0101` off; `4B0101` mute / `4B0100` unmute. This plan records that
report, not additional hardware verification. `0F0109` remains unidentified and excluded.
The successful beta 1 report establishes external HDMI-CEC volume reception through the
integration, but supplies no new raw input/mute/power status frames. Stage 2 therefore keeps
power optimistic, exposes no unverified XS DSP controls, retains the proven bulk queries and
omits the dedicated EQ trigger for XS. `notifications.py` is unchanged.

## Stage 3: verified DSP writes and diagnostics for v0.2.0-beta.3

The owner reported successful beta 2 power, bidirectional volume, mute and input tests and
provided discrete DSP write observations. `models.py` now holds finite write controls for
the tested tone/balance/Hz values, Loudness, Analog gain and preset recall 1–3. Existing
encoders are reused; neither full value ranges nor readback fields are inferred. XS DSP
state follows successful writes and is invalidated on recall. The number platform applies
profile-specific steps/labels without changing unique-ID suffixes.

`2F0101` displayed “Reset all” on XS; the entire pairing opcode is blocked at the final
write boundary. Unresolved devices no longer default to X-2 and cannot connect, prime or
write. X-2's original pairing button, DSP ranges, EQ and save-preset support are retained.
No capability probing or live command execution is part of development.

`diagnostics.py` supplies DEBUG-only RX traces before model filtering and per-subcode bulk
logs, including unsupported scalar fields. Validated TX commands/queries are traced by the
single write boundary. In beta 3, unclassified bodies and multi-byte bulk values were redacted; malformed
or unknown packets do not alter state or notify listeners. Profile readback gating is unchanged.
The CCCD adapter remains unchanged. Model-selector and balance labels use EN/DE translations;
tests compare all translation keys, placeholders and selector IDs.

See the hardware-test evidence matrix and beta 3 README procedure. Local tests do not replace
the pending integrated beta 3 hardware/Marketplace installation checks.

## Stage 4: full DEBUG packet traces for v0.2.0-beta.4

Remove the beta 3 blanket RX redaction: log every received packet in full HEX before parsing
and filtering, and every parsed bulk value regardless of length or supported subcode. TX
already logs complete packets at the existing write boundary. No authentication fields are
identified in the documented protocol; do not infer them from unknown opcodes or data lengths.
Only positively identified authentication data should be redacted. Keep DEBUG-only logging,
write restrictions, parsing, state updates and the CCCD adapter unchanged. Adapt existing
diagnostic tests and rerun the full suite; no additional test cases are needed.

## Stage 5: model-aware authoritative synchronization for v0.2.0-beta.5

- `models.py` / `const.py`: confirmed XS RX fields, full owner-supplied ranges, separate
  model EQ formats, explicit action-only setting writes, and the extended read query.
- `protocol.py` / `diagnostics.py`: tolerate all-zero bulk padding without skipping corrupt
  nonzero data; retain full DEBUG HEX traces and unchanged unknown-packet handling.
- `device.py`: reset snapshots before subscription, one shared decode/update/notify path,
  listener replay, coalesced lifecycle/recall reads, cancellation on cleanup and no XS optimism.
- Entity platforms: preserve IDs, full-range numbers, five EQ numbers, default-enabled new
  setting selects/Auto power, and no direct state assignments that can override RX.
- EN/DE translations, README, protocol evidence and hardware-test record: update together.
- Tests: adapt prior assumptions and cover representative boundaries, all RX fields in both
  forms, early/late entity updates, reload/reconnect, recall races, EQ preservation and guards.

The owner's follow-up explicitly enables all inferred TX controls in beta 5 without an
experimental toggle. Their hardware verification status is recorded only in the protocol
reference. No control command is sent automatically to probe or initialize capabilities.
Main risks are extended-query responses, inferred control formats and runtime HA behavior;
the real-device acceptance run remains separate from local tests. No CCCD changes, merge to
main or HA deployment are part of this stage.

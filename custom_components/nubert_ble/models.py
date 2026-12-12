"""Model capabilities and wire semantics, independent of Home Assistant and BLE I/O."""
from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from . import const, protocol

CONF_MODEL = "model"
MODEL_AUTO = "auto"
MODEL_X2 = "x2"
MODEL_XS7500 = "xs_7500"


def _boolean(value: int) -> bool | None:
    return bool(value) if value in (0, 1) else None


@dataclass(frozen=True)
class StatusField:
    opcode: int
    subcode: int
    attribute: str
    decode: Callable[[int], float | int | bool | None]


@dataclass(frozen=True)
class WriteControl:
    """Finite owner-tested write values; this is deliberately not a readback decoder."""

    opcode: int
    attribute: str
    values: tuple[float | int | bool, ...]
    encode: Callable[[Any], int] = int
    translation_key: str | None = None

    @property
    def payload_values(self) -> dict[bytes, float | int | bool]:
        return {bytes([self.encode(value)]): value for value in self.values}

    def validate_value(self, value: float) -> None:
        if value not in self.values:
            raise ValueError("Value has not been verified for this model")


@dataclass(frozen=True)
class ModelProfile:
    id: str
    name: str
    inputs: tuple[str, ...]
    power_on_value: int
    power_off_value: int
    supported_opcodes: frozenset[int]
    status_fields: tuple[StatusField, ...]
    # No power status source is verified on either model. Do not infer it from writes.
    power_status_opcode: int | None = None
    input_echo_opcode: int | None = const.OPCODE_INPUT - 1
    status_queries: tuple[bytes, ...] = const.STATUS_QUERIES
    initial_power_on: bool | None = True
    blocked_opcodes: frozenset[int] = frozenset()
    write_controls: tuple[WriteControl, ...] = ()

    def supports(self, opcode: int) -> bool:
        return (
            self.id in (MODEL_X2, MODEL_XS7500)
            and opcode in self.supported_opcodes and opcode not in self.blocked_opcodes
        )

    def write_control(self, opcode: int) -> WriteControl | None:
        return next((control for control in self.write_controls if control.opcode == opcode), None)

    def validate_write(self, opcode: int, payload: bytes) -> None:
        if not self.supports(opcode):
            raise ValueError(f"Opcode {opcode:#06x} is not supported by {self.name}")
        expected_length = 2 if opcode == const.OPCODE_EQ_BAND else 1
        if len(payload) != expected_length:
            raise ValueError("Invalid control payload length")
        if opcode == const.OPCODE_INPUT and self.decode_input(payload[0]) is None:
            raise ValueError("Unknown input value")
        if (control := self.write_control(opcode)) is not None:
            if payload not in control.payload_values:
                raise ValueError("Payload has not been verified for this model")

    def optimistic_updates(self, opcode: int, payload: bytes) -> dict[str, Any]:
        if (control := self.write_control(opcode)) is None:
            return {}
        result = {control.attribute: control.payload_values[payload]}
        if opcode == const.OPCODE_PRESET:
            # Recall can invalidate every previously written DSP value. No readback is
            # verified on XS-7500, so do not present those stale values as live state.
            result.update({c.attribute: None for c in self.write_controls if c.opcode != opcode})
        return result

    def encode_input(self, source: str) -> bytes:
        return bytes([self.inputs.index(source)])

    def decode_input(self, value: int) -> str | None:
        return self.inputs[value] if 0 <= value < len(self.inputs) else None

    def encode_power(self, on: bool) -> bytes:
        return bytes([self.power_on_value if on else self.power_off_value])

    def decode_power(self, value: int) -> bool | None:
        """Interpret a power value; this does not establish a wire readback source."""
        if value == self.power_on_value:
            return True
        if value == self.power_off_value:
            return False
        return None

    def decode_status_blob(self, blob: dict[int, bytes]) -> dict[str, Any]:
        result = {}
        for field in self.status_fields:
            value = blob.get(field.subcode, b"")
            if len(value) == 1 and (decoded := field.decode(value[0])) is not None:
                result[field.attribute] = decoded
        return result

    def decode_echo(self, opcode: int, value: bytes) -> dict[str, Any]:
        if opcode == const.OPCODE_EQ_BAND - 1 and self.supports(const.OPCODE_EQ_BAND):
            if len(value) == 2 and 0 <= value[0] < const.EQ_BAND_COUNT:
                return {"eq_band": (value[0], value[1])}
        if len(value) != 1:
            return {}
        if self.input_echo_opcode is not None and opcode == self.input_echo_opcode:
            return {"input_index": value[0] if self.decode_input(value[0]) is not None else None}
        if self.power_status_opcode is not None and opcode == self.power_status_opcode:
            return {"power_on": self.decode_power(value[0])}
        for field in self.status_fields:
            if opcode == field.opcode - 1 and (decoded := field.decode(value[0])) is not None:
                return {field.attribute: decoded}
        return {}


_VOLUME = StatusField(const.OPCODE_VOLUME, const.STATUS_SUBCODE_VOLUME, "volume_db", protocol.volume_byte_to_db)
_MUTE = StatusField(const.OPCODE_MUTE, const.STATUS_SUBCODE_MUTE, "muted", _boolean)
_X2_FIELDS = (
    _VOLUME, _MUTE,
    StatusField(const.OPCODE_BASS, const.STATUS_SUBCODE_BASS, "bass_db", protocol.tone_byte_to_db),
    StatusField(const.OPCODE_MID_HIGH, const.STATUS_SUBCODE_MID_HIGH, "mid_high_db", protocol.tone_byte_to_db),
    StatusField(const.OPCODE_BALANCE, const.STATUS_SUBCODE_BALANCE, "balance_db", protocol.tone_byte_to_db),
    StatusField(const.OPCODE_HIGHPASS, const.STATUS_SUBCODE_HIGHPASS, "highpass_hz", int),
    StatusField(const.OPCODE_SUB_CROSSOVER, const.STATUS_SUBCODE_SUB_CROSSOVER, "sub_crossover_hz", int),
    StatusField(const.OPCODE_LOUDNESS, const.STATUS_SUBCODE_LOUDNESS, "loudness", _boolean),
    StatusField(const.OPCODE_ANALOG_GAIN, const.STATUS_SUBCODE_ANALOG_GAIN, "analog_gain", _boolean),
)
_BASIC_OPCODES = frozenset({const.OPCODE_VOLUME, const.OPCODE_INPUT, const.OPCODE_POWER, const.OPCODE_MUTE})
_XS_WRITES = (
    WriteControl(const.OPCODE_BASS, "bass_db", (-2.0, 0.0, 2.0), protocol.db_to_tone_byte),
    WriteControl(const.OPCODE_MID_HIGH, "mid_high_db", (-2.0, 0.0, 2.0), protocol.db_to_tone_byte),
    WriteControl(const.OPCODE_BALANCE, "balance_db", (-2.0, 0.0, 2.0), protocol.db_to_tone_byte, "balance_attenuation"),
    WriteControl(const.OPCODE_HIGHPASS, "highpass_hz", (40, 60, 80)),
    WriteControl(const.OPCODE_SUB_CROSSOVER, "sub_crossover_hz", (60, 80, 100)),
    WriteControl(const.OPCODE_LOUDNESS, "loudness", (False, True)),
    WriteControl(const.OPCODE_ANALOG_GAIN, "analog_gain", (False, True)),
    WriteControl(const.OPCODE_PRESET, "preset", (1, 2, 3)),
)

X2 = ModelProfile(
    id=MODEL_X2,
    name="X-2 / nuPro X-4000",
    inputs=tuple(const.INPUT_NAMES),
    power_on_value=1,
    power_off_value=0,
    supported_opcodes=_BASIC_OPCODES | frozenset({
        const.OPCODE_BASS, const.OPCODE_MID_HIGH, const.OPCODE_BALANCE, const.OPCODE_HIGHPASS,
        const.OPCODE_SUB_CROSSOVER, const.OPCODE_LOUDNESS, const.OPCODE_ANALOG_GAIN,
        const.OPCODE_EQ_BAND, const.OPCODE_EQ_QUERY, const.OPCODE_PRESET,
        const.OPCODE_SAVE_PRESET, const.OPCODE_BT_PAIRING,
    }),
    status_fields=_X2_FIELDS,
)
XS7500 = ModelProfile(
    id=MODEL_XS7500,
    name="nuPro XS-7500",
    inputs=(
        "AUX", "Bluetooth", "Wireless", "Coaxial 1", "Coaxial 2", "Optical 1",
        "Optical 2", "USB", "Port (HDMI-ARC)",
    ),
    power_on_value=0,
    power_off_value=1,
    supported_opcodes=_BASIC_OPCODES | frozenset(control.opcode for control in _XS_WRITES),
    status_fields=(_VOLUME,),
    input_echo_opcode=None,
    initial_power_on=None,
    # 2F0101 displayed "Reset all" on XS-7500. Block the entire opcode, including 00.
    blocked_opcodes=frozenset({const.OPCODE_BT_PAIRING}),
    write_controls=_XS_WRITES,
)
UNKNOWN = ModelProfile(
    id="unknown", name="Unknown", inputs=(), power_on_value=0, power_off_value=1,
    supported_opcodes=frozenset(), status_fields=(), status_queries=(), initial_power_on=None,
    input_echo_opcode=None, blocked_opcodes=frozenset({const.OPCODE_BT_PAIRING}),
)
PROFILES = {profile.id: profile for profile in (X2, XS7500)}
MODEL_CHOICES = (MODEL_AUTO, *PROFILES)


def detect_model(name: str | None) -> str | None:
    """Match complete known platform names, with optional suffix, not lookalikes."""
    if not name:
        return None
    name = " ".join(name.casefold().split())
    for pattern, model in ((r"nubert x-base(?:\s.*)?", MODEL_XS7500), (r"nubert x-2(?:\s.*)?", MODEL_X2)):
        if re.fullmatch(pattern, name):
            return model
    return None


def resolve_model(selection: str, *names: str | None) -> ModelProfile | None:
    if selection != MODEL_AUTO:
        return PROFILES.get(selection)
    for name in names:
        if (model := detect_model(name)) is not None:
            return PROFILES[model]
    return None


def migrate_model_data(data: Mapping[str, Any], title: str, name: str | None) -> dict[str, Any]:
    """Preserve all entry data and explicit models; unknown legacy entries stay automatic."""
    result = dict(data)
    if CONF_MODEL not in result:
        result[CONF_MODEL] = detect_model(name) or detect_model(title) or MODEL_AUTO
    return result

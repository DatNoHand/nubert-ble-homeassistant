"""Model payloads, capability boundaries and status interpretation."""
import importlib
from dataclasses import replace

import pytest


@pytest.fixture
def models(transport):
    return importlib.import_module("_nubert_transport_tests.models")


@pytest.mark.parametrize("model,on,off", [("x2", "1f0101", "1f0100"), ("xs_7500", "1f0100", "1f0101")])
def test_power_wire_semantics(models, model, on, off):
    profile = models.PROFILES[model]
    encode = models.protocol.encode_write
    opcode = models.const.OPCODE_POWER
    assert encode(opcode, profile.encode_power(True)).hex() == on
    assert encode(opcode, profile.encode_power(False)).hex() == off
    assert profile.decode_power(bytes.fromhex(on)[-1]) is True
    assert profile.decode_power(bytes.fromhex(off)[-1]) is False
    assert profile.decode_power(2) is None
    assert profile.power_status_opcode == (opcode - 1 if model == "xs_7500" else None)
    assert profile.decode_echo(opcode - 1, bytes.fromhex(on)[-1:]) == ({"power_on": True} if model == "xs_7500" else {})
    # A future verified status source uses this same profile's polarity.
    verified = replace(profile, power_status_opcode=opcode - 1)
    assert verified.decode_echo(opcode - 1, bytes.fromhex(on)[-1:]) == {"power_on": True}


@pytest.mark.parametrize("model,expected", [
    ("x2", ("AUX", "Bluetooth", "XLR", "AES", "Coax 1", "Coax 2", "Optical 1", "Optical 2", "USB", "Port")),
    ("xs_7500", ("AUX", "Bluetooth", "Wireless", "Coaxial 1", "Coaxial 2", "Optical 1", "Optical 2", "USB", "Port (HDMI-ARC)")),
])
def test_input_wire_semantics(models, model, expected):
    profile = models.PROFILES[model]
    assert profile.inputs == expected
    for code, name in enumerate(expected):
        assert profile.encode_input(name) == bytes([code])
        assert models.protocol.encode_write(models.const.OPCODE_INPUT, profile.encode_input(name)) == bytes([0x0F, 0x01, code])
        assert profile.decode_input(code) == name
        assert profile.decode_echo(0x010E, bytes([code])) == {"input_index": code}
    assert profile.decode_input(-1) is None
    assert profile.decode_input(len(expected)) is None
    assert profile.decode_echo(0x010E, bytes([len(expected)])) == ({"input_index": None} if model == "x2" else {})
    with pytest.raises(ValueError):
        profile.encode_input("Unidentified input")


@pytest.mark.parametrize("name,expected", [
    ("nubert X-BASE", "xs_7500"), ("NUBERT x-base", "xs_7500"),
    (" nubert   X-BASE test ", "xs_7500"), ("nubert X-2", "x2"),
    ("nubert X-2 test", "x2"), ("nubert X-BASEMENT", None),
    ("nubert X-20", None), ("unknown", None), (None, None), ("", None),
])
def test_detection(models, name, expected):
    assert models.detect_model(name) == expected


def test_override_and_unknown_resolution(models):
    assert models.resolve_model("auto", "nubert X-BASE", "nubert X-2") is models.XS7500
    assert models.resolve_model("x2", "nubert X-BASE") is models.X2
    assert models.resolve_model("xs_7500", "unknown") is models.XS7500
    assert models.resolve_model("auto", "unknown") is None
    assert models.resolve_model("future_model", "nubert X-BASE") is None


def test_xs_excludes_unverified_functions_and_unknown_inputs(models):
    c, profile = models.const, models.XS7500
    assert profile.supported_opcodes == frozenset({
        c.OPCODE_VOLUME, c.OPCODE_INPUT, c.OPCODE_POWER, c.OPCODE_MUTE,
        c.OPCODE_BASS, c.OPCODE_MID_HIGH, c.OPCODE_BALANCE, c.OPCODE_LOUDNESS,
        c.OPCODE_HIGHPASS, c.OPCODE_SUB_CROSSOVER, c.OPCODE_ANALOG_GAIN, c.OPCODE_PRESET,
        c.OPCODE_EQ_BAND, c.OPCODE_SAVE_PRESET, c.OPCODE_WIDE_SOUND, c.OPCODE_CHANNEL, c.OPCODE_DISPLAY_CONTENT,
        c.OPCODE_DISPLAY_LIGHT, c.OPCODE_AUTO_POWER,
    })
    assert profile.decode_input(9) is None
    assert profile.decode_status_blob({0x0A: b"\x2e", 0x20: b"\x14", 0x4A: b"\x01"}) == {"volume_db": -54.0, "bass_db": 0.0, "muted": True}
    assert profile.decode_echo(c.OPCODE_BASS - 1, b"\x14") == {"bass_db": 0.0}
    assert profile.initial_power_on is None


def test_legacy_status_fields_and_malformed_values(models):
    p = models.X2
    blob = {0x0A: b"\x2e", 0x20: b"\x15", 0x22: b"\x16", 0x24: b"\x14", 0x26: b"\x50", 0x28: b"\x64", 0x2A: b"\x01", 0x32: b"\x00", 0x4A: b"\x01"}
    assert p.decode_status_blob(blob) == {
        "volume_db": -54.0, "bass_db": 0.5, "mid_high_db": 1.0, "balance_db": 0.0,
        "highpass_hz": 80, "sub_crossover_hz": 100, "loudness": True,
        "analog_gain": False, "muted": True,
    }
    for field in p.status_fields:
        assert p.decode_echo(field.opcode - 1, blob[field.subcode]) == {field.attribute: field.decode(blob[field.subcode][0])}
    assert p.decode_status_blob({0x0A: b"", 0x4A: b"\xff"}) == {}
    assert p.decode_echo(0x010A, b"") == {}
    assert p.decode_echo(0x0210, b"\x04\x06") == {"eq_band": (4, 6)}
    assert p.decode_echo(0x0210, b"\x05\x06") == {}


@pytest.mark.parametrize("model", ["x2", "xs_7500"])
def test_mute_echo_and_unknown_values(models, model):
    p = models.PROFILES[model]
    assert p.decode_echo(0x014A, b"\x01") == {"muted": True}
    assert p.decode_echo(0x014A, b"\x00") == {"muted": False}
    assert p.decode_echo(0x014A, b"\x02") == {}

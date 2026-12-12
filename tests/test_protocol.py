"""Pure wire codec tests; module loading is shared with the transport fixtures."""
import pytest


def test_encode_write(protocol):
    assert protocol.encode_write(protocol.const.OPCODE_VOLUME, bytes([0x2E])) == bytes.fromhex("0b012e")
    assert protocol.encode_write(protocol.const.OPCODE_MUTE, bytes([0x01])) == bytes.fromhex("4b0101")


def test_parse_status_blob(protocol):
    payload = bytes.fromhex("860f1e01000a012e20011422011a340102")
    parsed = protocol.parse_status_blob(payload)
    assert parsed == {
        0x1E: bytes([0x00]),
        0x0A: bytes([0x2E]),
        0x20: bytes([0x14]),
        0x22: bytes([0x1A]),
        0x34: bytes([0x02]),
    }
    assert protocol.parse_status_blob(bytes.fromhex("0a012e")) is None


def test_parse_echo(protocol):
    opcode, value = protocol.parse_echo(bytes.fromhex("0a012e"))
    assert opcode == 0x010A
    assert value == bytes([0x2E])
    assert protocol.parse_echo(bytes.fromhex("860f1e0100")) is None


def test_parse_eq_bands_push(protocol):
    payload = bytes.fromhex("1005" + "0406060606")
    assert protocol.parse_eq_bands_push(payload) == bytes([0x04, 0x06, 0x06, 0x06, 0x06])
    assert protocol.parse_eq_bands_push(bytes.fromhex("1004" + "06060606")) is None
    assert protocol.parse_eq_bands_push(bytes.fromhex("0a012e")) is None


def test_volume_roundtrip(protocol):
    assert protocol.volume_byte_to_db(46) == -54.0
    assert protocol.db_to_volume_byte(-54.0) == 46


def test_tone_roundtrip(protocol):
    assert protocol.tone_byte_to_db(20) == 0.0
    assert protocol.tone_byte_to_db(21) == 0.5
    assert protocol.tone_byte_to_db(10) == -5.0
    assert protocol.tone_byte_to_db(30) == 5.0
    assert protocol.db_to_tone_byte(0.5) == 21
    assert protocol.db_to_tone_byte(-5.0) == 10


def test_tone_clamps_out_of_range(protocol):
    assert protocol.db_to_tone_byte(999) == 30
    assert protocol.db_to_tone_byte(-999) == 10


def test_eq_band_roundtrip(protocol):
    assert protocol.eq_band_byte_to_db(6) == 0.0
    assert protocol.eq_band_byte_to_db(0) == -5.0
    assert protocol.eq_band_byte_to_db(12) == 5.0
    assert protocol.db_to_eq_band_byte(0.0) == 6
    assert protocol.db_to_eq_band_byte(-5.0) == 0
    assert protocol.db_to_eq_band_byte(5.0) == 12


def test_encode_eq_band(protocol):
    assert protocol.encode_eq_band(0, 6) == bytes([0x00, 0x06])
    assert protocol.encode_eq_band(4, 11) == bytes([0x04, 0x0B])


def test_encode_eq_band_rejects_bad_index(protocol):
    with pytest.raises(ValueError):
        protocol.encode_eq_band(5, 6)


def test_clamp_hz(protocol):
    assert protocol.clamp_hz(200, protocol.const.HIGHPASS_MIN_HZ, protocol.const.HIGHPASS_MAX_HZ) == 140
    assert protocol.clamp_hz(0, protocol.const.HIGHPASS_MIN_HZ, protocol.const.HIGHPASS_MAX_HZ) == 10
    assert protocol.clamp_hz(80, protocol.const.HIGHPASS_MIN_HZ, protocol.const.HIGHPASS_MAX_HZ) == 80

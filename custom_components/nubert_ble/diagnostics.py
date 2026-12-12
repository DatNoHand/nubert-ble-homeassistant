"""DEBUG-only public protocol traces, before any model-specific filtering.

Unknown payloads might be credentials. Trace their headers/lengths but redact their
contents; public scalar status values (including unsupported subcodes) remain visible.
"""
import logging

from . import const, protocol

_PUBLIC_OPCODES = frozenset({
    const.OPCODE_VOLUME, const.OPCODE_INPUT, const.OPCODE_POWER, const.OPCODE_BASS,
    const.OPCODE_MID_HIGH, const.OPCODE_BALANCE, const.OPCODE_HIGHPASS,
    const.OPCODE_SUB_CROSSOVER, const.OPCODE_LOUDNESS, const.OPCODE_ANALOG_GAIN,
    const.OPCODE_PRESET, const.OPCODE_SAVE_PRESET, const.OPCODE_MUTE, const.OPCODE_EQ_QUERY,
})


def status_value_hex(value: bytes) -> str:
    """Single-byte public status scalars are the established bulk layout."""
    return value.hex() if len(value) <= 1 else f"[redacted {len(value)} bytes]"


def log_received(logger: logging.Logger, packet: bytes) -> None:
    if not logger.isEnabledFor(logging.DEBUG):
        return
    blob = protocol.parse_status_blob(packet)
    if blob is not None:
        parts = [packet[:2].hex()]
        fields = []
        offset = 2
        while offset < len(packet):
            subcode, length = packet[offset:offset + 2]
            value = packet[offset + 2:offset + 2 + length]
            fields.append((subcode, value))
            parts.append(bytes([subcode, len(value)]).hex() + status_value_hex(value))
            offset += 2 + length
        logger.debug("RX HEX %s", "".join(parts))
        for subcode, value in fields:
            logger.debug("RX bulk subcode=0x%02x value=%s", subcode, status_value_hex(value))
        return
    echo = protocol.parse_echo(packet)
    if (
        echo is not None and len(echo[1]) == 1
        and (echo[0] in _PUBLIC_OPCODES or echo[0] + 1 in _PUBLIC_OPCODES)
    ) or protocol.parse_eq_bands_push(packet) is not None:
        logger.debug("RX HEX %s", packet.hex())
    elif echo is not None and echo[0] == const.OPCODE_EQ_BAND - 1 and len(echo[1]) == 2:
        logger.debug("RX HEX %s", packet.hex())
    else:
        logger.debug("RX HEX %s [redacted unclassified payload; packet length=%d]", packet[:2].hex(), len(packet))

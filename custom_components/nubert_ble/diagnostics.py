"""DEBUG-only full packet traces, before any model-specific filtering.

No authentication fields have been identified in the documented protocol. Unknown
opcodes and multi-byte values are not evidence of authentication data.
"""
import logging

from . import protocol


def log_received(logger: logging.Logger, packet: bytes) -> None:
    if not logger.isEnabledFor(logging.DEBUG):
        return
    logger.debug("RX HEX %s", packet.hex())
    if protocol.parse_status_blob(packet) is not None:
        offset = 2
        while offset < len(packet):
            if not any(packet[offset:]):
                break
            subcode, length = packet[offset:offset + 2]
            value = packet[offset + 2:offset + 2 + length]
            logger.debug("RX bulk subcode=0x%02x value=%s", subcode, value.hex())
            offset += 2 + length

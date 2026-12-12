"""Packet traces stay at DEBUG, precede filtering, and cannot change unknown state."""
import asyncio
import importlib
import logging
from dataclasses import asdict
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest


def device_for(ha_runtime):
    models = importlib.import_module("_nubert_transport_tests.models")
    return ha_runtime.device_module.NubertDevice(object(), "private-device-id", models.XS7500)


def test_received_hex_and_unsupported_bulk_scalars(ha_runtime, caplog):
    device = device_for(ha_runtime)
    packet = bytes.fromhex("86090a012e200110fa017f")
    with caplog.at_level(logging.DEBUG, logger=ha_runtime.device_module.__name__):
        device._handle_indication(None, bytearray(packet))
    assert f"RX HEX {packet.hex()}" in caplog.text
    assert "subcode=0x20 value=10" in caplog.text
    assert "subcode=0xfa value=7f" in caplog.text
    assert device.state.volume_db == -54
    assert device.state.bass_db == -2.0
    assert "private-device-id" not in caplog.text
    assert all(record.levelno == logging.DEBUG for record in caplog.records)


@pytest.mark.parametrize("packet", [
    "200129", "fa017f", "", "ff", "86030a01", "86040a012e01",
    "86030a012eff", "1005060606060600", "10050d06060606", "1e0102",
])
def test_unknown_or_malformed_packets_cannot_update_or_notify(ha_runtime, caplog, packet):
    device = device_for(ha_runtime)
    before = asdict(device.state)
    listener = Mock()
    device.add_listener(listener)
    with caplog.at_level(logging.DEBUG, logger=ha_runtime.device_module.__name__):
        device._handle_indication(None, bytearray.fromhex(packet))
    assert asdict(device.state) == before
    listener.assert_not_called()
    assert f"RX HEX {packet}" in caplog.text


def test_rx_unknown_and_multibyte_bulk_payloads_are_fully_hex_logged(ha_runtime, caplog):
    device = device_for(ha_runtime)
    payload = bytes.fromhex("00112233445566778899aabbccddeeff")
    unknown = b"\xfe\x01" + payload
    field = bytes([0xFA, len(payload)]) + payload
    bulk = bytes([0x86, len(field)]) + field
    with caplog.at_level(logging.DEBUG, logger=ha_runtime.device_module.__name__):
        device._handle_indication(None, bytearray(unknown))
        device._handle_indication(None, bytearray(bulk))
    assert f"RX HEX {unknown.hex()}" in caplog.text
    assert f"RX HEX {bulk.hex()}" in caplog.text
    assert f"subcode=0xfa value={payload.hex()}" in caplog.text
    assert "redacted" not in caplog.text
    assert all(record.levelno == logging.DEBUG for record in caplog.records)


def test_tx_control_and_queries_are_hex_logged(ha_runtime, caplog, monkeypatch):
    async def run():
        device = device_for(ha_runtime)
        device._client = SimpleNamespace(is_connected=True, write_gatt_char=AsyncMock())
        monkeypatch.setattr(ha_runtime.device_module.asyncio, "sleep", AsyncMock())
        with caplog.at_level(logging.DEBUG, logger=ha_runtime.device_module.__name__):
            await device.async_write(0x0121, b"\x18")
            await device._prime_status()
        assert "TX HEX 210118" in caplog.text
        for packet in device.profile.status_queries:
            assert f"TX HEX {packet.hex()}" in caplog.text
        assert "TX HEX 400110" not in caplog.text
        assert "TX HEX 860410364248" in caplog.text
        assert "private-device-id" not in caplog.text
    asyncio.run(run())


def test_invalid_tx_is_rejected_before_logging(ha_runtime, caplog):
    async def run():
        device = device_for(ha_runtime)
        device._client = SimpleNamespace(is_connected=True, write_gatt_char=AsyncMock())
        secret = b"test-private-passcode"
        with caplog.at_level(logging.DEBUG, logger=ha_runtime.device_module.__name__):
            for opcode in (0x01FE, 0x010B, 0x012F):
                with pytest.raises(ValueError):
                    await device.async_write(opcode, secret)
        device._client.write_gatt_char.assert_not_awaited()
        assert not caplog.records
    asyncio.run(run())


def test_packet_tracing_is_disabled_above_debug(ha_runtime, caplog):
    async def run():
        device = device_for(ha_runtime)
        device._client = SimpleNamespace(is_connected=True, write_gatt_char=AsyncMock())
        with caplog.at_level(logging.INFO, logger=ha_runtime.device_module.__name__):
            device._handle_indication(None, bytearray.fromhex("0a012e"))
            await device.async_write(0x0121, b"\x14")
        assert not caplog.records
    asyncio.run(run())


def test_device_connection_errors_do_not_echo_sensitive_details(ha_runtime, caplog, monkeypatch):
    async def run():
        device = device_for(ha_runtime)
        secret = "test-private-passcode"
        ha_runtime.bluetooth.async_ble_device_from_address.return_value = object()

        async def failed_connect(*args):
            device._stopping = True
            raise ConnectionError(secret)

        monkeypatch.setattr(ha_runtime.device_module, "establish_connection", failed_connect)
        with caplog.at_level(logging.DEBUG, logger=ha_runtime.device_module.__name__):
            await device._connection_loop()
        assert "ConnectionError" in caplog.text
        assert secret not in caplog.text
        assert "private-device-id" not in caplog.text
    asyncio.run(run())

"""Connection ownership, reconnect and unload; no HA server or BLE radio needed."""
import asyncio
from unittest.mock import AsyncMock

import pytest
from bleak.exc import BleakError


def test_fallback_delivers_protocol_status_and_unloads(device_module, proxy_client, monkeypatch):
    async def run():
        proxy = proxy_client()
        monkeypatch.setattr(device_module, "establish_connection", AsyncMock(return_value=proxy.client))
        device = device_module.NubertDevice(object(), "00:00:00:00:00:01", device_module.PROFILES["x2"])
        primed = asyncio.Event()

        async def prime():
            handle, callback, _, _ = proxy.registrations[-1]
            callback(handle, bytearray.fromhex("0a012e"))
            primed.set()

        monkeypatch.setattr(device, "_prime_status", prime)
        proxy.client.disconnect = AsyncMock(side_effect=proxy.backend._async_ble_device_disconnected)
        await device.async_start()
        await asyncio.wait_for(primed.wait(), 1)
        assert device.state.available
        assert device.state.volume_db == -54.0
        await device.async_stop()
        assert not device.state.available
        assert device._client is None
        assert device._notifications is None
        assert device._connection_task is None
        proxy.client.disconnect.assert_awaited_once()
        proxy.registrations[-1][2].assert_awaited_once()
        proxy.registrations[-1][3].assert_called_once()
    asyncio.run(run())


@pytest.mark.parametrize("failure", ["start", "prime", "stop"])
def test_failed_connection_is_released_before_retry(device_module, proxy_client, monkeypatch, failure):
    async def run():
        proxy = proxy_client()
        device = device_module.NubertDevice(object(), "00:00:00:00:00:01", device_module.PROFILES["x2"])
        monkeypatch.setattr(device_module, "establish_connection", AsyncMock(return_value=proxy.client))
        if failure == "start":
            proxy.client.start_notify = AsyncMock(side_effect=BleakError("other error"))

        async def prime():
            if failure == "stop":
                proxy.registrations[-1][2].side_effect = BleakError("stop failed")
            raise BleakError("prime failed")

        monkeypatch.setattr(device, "_prime_status", prime)
        disconnected = asyncio.Event()

        async def disconnect():
            proxy.backend._async_ble_device_disconnected()
            device._stopping = True
            disconnected.set()

        proxy.client.disconnect = AsyncMock(side_effect=disconnect)
        await device.async_start()
        await asyncio.wait_for(disconnected.wait(), 1)
        await device._connection_task
        await device.async_stop()
        assert not device.state.available
        assert device._client is None
        proxy.client.disconnect.assert_awaited_once()
        assert not proxy.backend._notify_cancels
    asyncio.run(run())


def test_reconnect_uses_fresh_handle_and_ignores_old_callbacks(device_module, proxy_client, monkeypatch):
    async def run():
        first, second = proxy_client(handle=12), proxy_client(handle=44)
        device = device_module.NubertDevice(object(), "00:00:00:00:00:01", device_module.PROFILES["x2"])
        monkeypatch.setattr(device_module.const, "RECONNECT_BACKOFF_SECONDS", (0,))
        connected = asyncio.Event()
        attempts = 0

        async def establish(*args):
            nonlocal attempts
            attempts += 1
            return first.client if attempts == 1 else second.client

        monkeypatch.setattr(device_module, "establish_connection", establish)
        second.client.disconnect = AsyncMock(side_effect=second.backend._async_ble_device_disconnected)

        async def prime():
            if device._client is first.client:
                first.backend._async_ble_device_disconnected()
                device._disconnected_callback(first.client)
            else:
                second.registrations[-1][1](44, bytearray.fromhex("0a0132"))
                connected.set()

        monkeypatch.setattr(device, "_prime_status", prime)
        await device.async_start()
        await asyncio.wait_for(connected.wait(), 1)
        assert attempts == 2
        assert device.state.available
        assert device.state.volume_db == -50.0
        device._disconnected_callback(first.client)
        first.registrations[-1][1](12, bytearray.fromhex("0a0100"))
        assert device.state.available
        assert device.state.volume_db == -50.0
        await device.async_stop()
        first.registrations[-1][2].assert_not_awaited()
        first.registrations[-1][3].assert_called_once()
        second.registrations[-1][2].assert_awaited_once()
        second.registrations[-1][3].assert_called_once()
    asyncio.run(run())


def test_unload_during_regular_subscribe_disconnects(device_module, proxy_client, monkeypatch):
    async def run():
        proxy = proxy_client()
        entered = asyncio.Event()

        async def subscribe(*args):
            entered.set()
            await asyncio.Event().wait()

        proxy.client.start_notify = AsyncMock(side_effect=subscribe)
        proxy.client.disconnect = AsyncMock(side_effect=proxy.backend._async_ble_device_disconnected)
        monkeypatch.setattr(device_module, "establish_connection", AsyncMock(return_value=proxy.client))
        device = device_module.NubertDevice(object(), "00:00:00:00:00:01", device_module.PROFILES["x2"])
        await device.async_start()
        await asyncio.wait_for(entered.wait(), 1)
        await device.async_stop()
        proxy.client.disconnect.assert_awaited_once()
        assert device._client is None
        assert not device.state.available
    asyncio.run(run())

"""Transport regression tests against the real Bleak/ESPHome backend API."""
import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from bleak.exc import BleakError


def test_regular_notify_remains_preferred(transport, proxy_client):
    async def run():
        for options in ({"remote_caching": False}, {"cccd": True}):
            proxy = proxy_client(**options)
            received = Mock()
            notify = transport.NubertNotifications(proxy.client, received)
            await notify.async_start()
            assert proxy.api.bluetooth_gatt_start_notify.await_count == 1
            proxy.registrations[0][1](proxy.char.handle, bytearray(b"status"))
            received.assert_called_once_with(proxy.char, bytearray(b"status"))
            await notify.async_stop()
            proxy.registrations[0][2].assert_awaited_once()
            assert not proxy.backend._notify_cancels
    asyncio.run(run())


def test_missing_cccd_fallback_and_idempotent_cleanup(transport, proxy_client, caplog):
    async def run():
        proxy = proxy_client(handle=42)  # discovery handle, never hard-coded
        received = Mock()
        notify = transport.NubertNotifications(proxy.client, received)
        with caplog.at_level("DEBUG"):
            await notify.async_start()
        assert "fallback active" in caplog.text
        assert proxy.api.bluetooth_gatt_start_notify.await_count == 2
        proxy.api.bluetooth_gatt_stop_notify.assert_called_once_with(1, 42)
        proxy.api.bluetooth_gatt_write_descriptor.assert_not_called()
        proxy.api.bluetooth_gatt_write.assert_not_called()
        handle, callback, stop, remove = proxy.registrations[-1]
        callback(handle, bytearray(b"\x0a\x01\x2e"))
        received.assert_called_once_with(proxy.char, bytearray(b"\x0a\x01\x2e"))
        await notify.async_stop()
        await notify.async_stop()
        stop.assert_awaited_once()
        remove.assert_called_once()
        assert not proxy.backend._notify_cancels
        callback(handle, bytearray(b"late"))
        assert received.call_count == 1
    asyncio.run(run())


@pytest.mark.parametrize("error", [BleakError("permission denied"), TimeoutError(), RuntimeError()])
def test_other_errors_never_use_fallback(transport, proxy_client, error):
    async def run():
        proxy = proxy_client()
        proxy.client.start_notify = AsyncMock(side_effect=error)
        with pytest.raises(type(error)):
            await transport.NubertNotifications(proxy.client, Mock()).async_start()
        proxy.api.bluetooth_gatt_start_notify.assert_not_awaited()
    asyncio.run(run())


def test_other_backend_never_uses_fallback(transport):
    async def run():
        backend = SimpleNamespace(_client=Mock())
        client = SimpleNamespace(
            _backend=backend,
            start_notify=AsyncMock(side_effect=BleakError(transport._MISSING_CCCD)),
        )
        with pytest.raises(BleakError):
            await transport.NubertNotifications(client, Mock()).async_start()
        backend._client.bluetooth_gatt_start_notify.assert_not_called()
    asyncio.run(run())


@pytest.mark.parametrize("changed", ["registry", "api", "address", "descriptor", "occupied", "missing_char", "properties"])
def test_incompatible_backend_fails_closed(transport, proxy_client, changed):
    async def run():
        proxy = proxy_client(cccd=changed == "descriptor")
        proxy.client.start_notify = AsyncMock(side_effect=BleakError(transport._MISSING_CCCD))
        if changed == "registry":
            proxy.backend._notify_cancels = None
        elif changed == "api":
            proxy.backend._client = None
        elif changed == "address":
            proxy.backend._address_as_int = None
        elif changed == "occupied":
            proxy.backend._notify_cancels[proxy.char.handle] = (Mock(), Mock())
        elif changed == "missing_char":
            proxy.backend.services = type(proxy.backend.services)()
        elif changed == "properties":
            proxy.char.properties.clear()
        with pytest.raises(BleakError):
            await transport.NubertNotifications(proxy.client, Mock()).async_start()
        proxy.api.bluetooth_gatt_start_notify.assert_not_awaited()
        # Restore attributes for the real backend's destructor cleanup.
        proxy.backend._notify_cancels = {}
    asyncio.run(run())


def test_unexpected_disconnect_uses_backend_cleanup(transport, proxy_client):
    async def run():
        proxy = proxy_client()
        received = Mock()
        notify = transport.NubertNotifications(proxy.client, received)
        await notify.async_start()
        handle, callback, stop, remove = proxy.registrations[-1]
        proxy.backend._async_ble_device_disconnected()
        notify.disconnected()
        await notify.async_stop()
        stop.assert_not_awaited()
        remove.assert_called_once()
        assert not proxy.backend._notify_cancels
        callback(handle, bytearray(b"late"))
        received.assert_not_called()
    asyncio.run(run())


def test_raw_stop_error_still_removes_callback(transport, proxy_client):
    async def run():
        proxy = proxy_client()
        notify = transport.NubertNotifications(proxy.client, Mock())
        await notify.async_start()
        _, _, stop, remove = proxy.registrations[-1]
        stop.side_effect = BleakError("proxy gone")
        with pytest.raises(BleakError):
            await notify.async_stop()
        remove.assert_called_once()
        assert not proxy.backend._notify_cancels
    asyncio.run(run())


@pytest.mark.parametrize("disconnect", [False, True])
def test_cancel_pending_raw_subscription_cleans_result(transport, proxy_client, disconnect):
    async def run():
        proxy = proxy_client()
        proxy.client.start_notify = AsyncMock(side_effect=BleakError(transport._MISSING_CCCD))
        entered, release = asyncio.Event(), asyncio.Event()
        stop, remove, received = AsyncMock(), Mock(), Mock()

        async def pending(_address, _handle, callback, _timeout):
            entered.set()
            await release.wait()
            callback(proxy.char.handle, bytearray(b"late"))
            return stop, remove

        proxy.api.bluetooth_gatt_start_notify.side_effect = pending
        notify = transport.NubertNotifications(proxy.client, received)
        task = asyncio.create_task(notify.async_start())
        await entered.wait()
        task.cancel()
        await asyncio.sleep(0)
        if disconnect:
            proxy.backend._async_ble_device_disconnected()
        release.set()
        with pytest.raises(asyncio.CancelledError):
            await task
        await notify.async_stop()
        assert stop.await_count == (0 if disconnect else 1)
        remove.assert_called_once()
        received.assert_not_called()
        assert not proxy.backend._notify_cancels
    asyncio.run(run())


def test_raw_failure_propagates(transport, proxy_client):
    async def run():
        proxy = proxy_client()
        proxy.client.start_notify = AsyncMock(side_effect=BleakError(transport._MISSING_CCCD))
        proxy.api.bluetooth_gatt_start_notify.side_effect = TimeoutError("subscribe timeout")
        notify = transport.NubertNotifications(proxy.client, Mock())
        with pytest.raises(TimeoutError):
            await notify.async_start()
        await notify.async_stop()
        assert not proxy.backend._notify_cancels
    asyncio.run(run())


def test_disconnect_while_raw_subscribe_finishes(transport, proxy_client):
    async def run():
        proxy = proxy_client()
        proxy.client.start_notify = AsyncMock(side_effect=BleakError(transport._MISSING_CCCD))
        stop, remove = AsyncMock(), Mock()
        notify = transport.NubertNotifications(proxy.client, Mock())

        async def subscribe(*args):
            proxy.backend._async_ble_device_disconnected()
            notify.disconnected()
            return stop, remove

        proxy.api.bluetooth_gatt_start_notify.side_effect = subscribe
        with pytest.raises(BleakError, match="Disconnected during"):
            await notify.async_start()
        await notify.async_stop()
        remove.assert_called_once()
        stop.assert_not_awaited()
        assert not proxy.backend._notify_cancels
    asyncio.run(run())


def test_cancel_regular_subscribe_never_uses_fallback(transport, proxy_client):
    async def run():
        proxy = proxy_client()
        proxy.client.start_notify = AsyncMock(side_effect=asyncio.CancelledError())
        notify = transport.NubertNotifications(proxy.client, Mock())
        with pytest.raises(asyncio.CancelledError):
            await notify.async_start()
        await notify.async_stop()
        proxy.api.bluetooth_gatt_start_notify.assert_not_awaited()
    asyncio.run(run())

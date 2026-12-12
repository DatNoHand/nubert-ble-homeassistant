"""Per-connection notifications, including the isolated ESPHome missing-CCCD workaround.

Private bleak-esphome access is confined here. See docs/protocol.md for API versions
and upstream references. No backend methods or global classes are patched.
"""
from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable

from bleak import BleakClient
from bleak.backends.characteristic import BleakGATTCharacteristic
from bleak.exc import BleakError

from .const import CHAR_UUID

_LOGGER = logging.getLogger(__name__)
_CCCD_UUID = "00002902-0000-1000-8000-00805f9b34fb"
_MISSING_CCCD = "does not have a characteristic client config descriptor"
_StopNotify = Callable[[], Awaitable[None]]
_Registration = tuple[_StopNotify, Callable[[], None]]


class NubertNotifications:
    """Own one subscription; callbacks must be synchronous like NubertDevice's handler."""

    def __init__(
        self,
        client: BleakClient,
        callback: Callable[[BleakGATTCharacteristic, bytearray], None],
    ) -> None:
        self._client = client
        self._callback = callback
        self._enabled = True
        self._started = False
        self._raw_stop: _StopNotify | None = None
        self._raw_remove: Callable[[], None] | None = None
        self._registry: dict[int, _Registration] | None = None
        self._registration: _Registration | None = None
        self._handle: int | None = None

    def _deliver(self, sender: BleakGATTCharacteristic, data: bytearray) -> None:
        if self._enabled and self._client.is_connected:
            self._callback(sender, data)

    async def async_start(self) -> None:
        """Prefer the public API; fall back only for ESPHome's missing CCCD error."""
        try:
            await self._client.start_notify(CHAR_UUID, self._deliver)
        except BleakError as err:
            if _MISSING_CCCD not in str(err):
                raise
            # Optional dependency: local adapters never import bleak-esphome.
            try:
                from bleak_esphome.backend.client import ESPHomeClient
            except ImportError:
                raise err
            backend = getattr(self._client, "_backend", None)
            if not isinstance(backend, ESPHomeClient):
                raise
            characteristic = self._client.services.get_characteristic(CHAR_UUID)
            api = getattr(backend, "_client", None)
            address = getattr(backend, "_address_as_int", None)
            registry = getattr(backend, "_notify_cancels", None)
            if (
                characteristic is None
                or characteristic.get_descriptor(_CCCD_UUID) is not None
                or not {"notify", "indicate"}.intersection(characteristic.properties)
                or not callable(getattr(api, "bluetooth_gatt_start_notify", None))
                or not isinstance(address, int)
                or not isinstance(registry, dict)
                or characteristic.handle in registry
            ):
                _LOGGER.debug("ESPHome missing-CCCD fallback unavailable: incompatible backend")
                raise
            if not self._client.is_connected or not self._enabled:
                raise BleakError("Disconnected before ESPHome notification subscription")

            # aioesphomeapi passes (handle, data), whereas Bleak's public API passes
            # (characteristic, data). Do not use the backend's one-argument callback.
            pending = asyncio.create_task(api.bluetooth_gatt_start_notify(
                address, characteristic.handle,
                lambda _handle, data: self._deliver(characteristic, data), 10.0,
            ))
            try:
                result = await asyncio.shield(pending)
            except asyncio.CancelledError:
                # The API's pending subscribe may not clean up on cancellation.
                # Let its bounded request finish, then release the returned handles.
                self._enabled = False
                try:
                    stop, remove = await pending
                except Exception:
                    pass
                else:
                    try:
                        if self._client.is_connected:
                            await stop()
                    except Exception as cleanup_err:
                        _LOGGER.debug("Cancelled notification cleanup failed: %s", cleanup_err)
                    finally:
                        remove()
                raise
            stop, remove = result
            self._raw_stop = stop
            removed = False

            def remove_once() -> None:
                nonlocal removed
                if not removed:
                    removed = True
                    remove()

            self._raw_remove = remove_once
            self._handle = characteristic.handle
            self._registry = registry
            self._registration = (stop, remove_once)
            # bleak-esphome also removes the local callback on unexpected link loss.
            registry[self._handle] = self._registration
            if not self._client.is_connected or not self._enabled:
                self.disconnected()
                raise BleakError("Disconnected during ESPHome notification subscription")
            _LOGGER.debug("Nubert notifications: ESPHome missing-CCCD fallback active")
        self._started = True

    def disconnected(self) -> None:
        """Disable late callbacks immediately; no network calls on a lost link."""
        self._enabled = False
        if self._raw_remove is not None:
            self._raw_remove()

    async def async_stop(self) -> None:
        """Release proxy/local subscription, even if stop fails; safe to repeat."""
        self._enabled = False
        stop, self._raw_stop = self._raw_stop, None
        started, self._started = self._started, False
        if self._registry is not None:
            if self._registry.get(self._handle) is self._registration:
                self._registry.pop(self._handle)
        try:
            if self._client.is_connected:
                if stop is not None:
                    # Public stop_notify may attempt a nonexistent CCCD in future backends.
                    await stop()
                elif started:
                    await self._client.stop_notify(CHAR_UUID)
        finally:
            self.disconnected()

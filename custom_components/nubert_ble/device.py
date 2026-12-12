"""Persistent BLE connection and model-aware push state for one Nubert unit."""
from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass, field

from bleak import BleakClient
from bleak.backends.characteristic import BleakGATTCharacteristic
from bleak_retry_connector import establish_connection

from homeassistant.components import bluetooth
from homeassistant.core import HomeAssistant

from . import const, diagnostics, protocol
from .notifications import NubertNotifications
from .models import ModelProfile, PROFILES, UNKNOWN

_LOGGER = logging.getLogger(__name__)


@dataclass
class NubertState:
    """Live/optimistic state mirror for one Nubert unit."""

    volume_db: float | None = None
    muted: bool | None = None
    input_index: int | None = None
    # No confirmed power readback. The profile supplies the initial state: legacy X-2
    # assumes on when reachable; XS-7500 stays unknown until a successful HA power write.
    power_on: bool | None = True
    bass_db: float | None = None
    mid_high_db: float | None = None
    balance_db: float | None = None
    highpass_hz: int | None = None
    sub_crossover_hz: int | None = None
    loudness: bool | None = None
    analog_gain: bool | None = None
    preset: int | None = None  # write-optimistic only, no confirmed readback subcode
    eq_bands: list[int] = field(default_factory=lambda: [const.EQ_BAND_FLAT] * const.EQ_BAND_COUNT)
    available: bool = False


class NubertDevice:
    """Owns the single persistent GATT connection to one Nubert unit.

    The device only accepts one BLE management connection at a time (firmware limitation) -- if
    the official phone app connects, this loop will fail to (re)connect until it disconnects.
    Reconnection uses capped backoff rather than erroring loudly.
    """

    def __init__(self, hass: HomeAssistant, address: str, profile: ModelProfile | None = None) -> None:
        self.hass = hass
        self.address = address
        self.profile = profile or UNKNOWN
        self.state = NubertState(power_on=self.profile.initial_power_on)
        self._client: BleakClient | None = None
        self._notifications: NubertNotifications | None = None
        self._listeners: list[Callable[[], None]] = []
        self._connection_task: asyncio.Task | None = None
        self._stopping = False

    def add_listener(self, callback: Callable[[], None]) -> Callable[[], None]:
        self._listeners.append(callback)

        def remove() -> None:
            self._listeners.remove(callback)

        return remove

    def _notify_listeners(self) -> None:
        for cb in self._listeners:
            cb()

    async def async_start(self) -> None:
        if self.profile.id not in PROFILES:
            raise ValueError("Resolve the speaker model before starting BLE communication")
        self._stopping = False
        self._connection_task = asyncio.create_task(self._connection_loop())

    async def async_stop(self) -> None:
        self._stopping = True
        if self._connection_task:
            self._connection_task.cancel()
            with suppress(asyncio.CancelledError):
                await self._connection_task
            self._connection_task = None

    async def _connection_loop(self) -> None:
        backoff_idx = 0
        while not self._stopping:
            ble_device = bluetooth.async_ble_device_from_address(
                self.hass, self.address, connectable=True
            )
            if ble_device is None:
                await asyncio.sleep(const.RECONNECT_BACKOFF_SECONDS[backoff_idx])
                backoff_idx = min(backoff_idx + 1, len(const.RECONNECT_BACKOFF_SECONDS) - 1)
                continue
            try:
                self._client = await establish_connection(
                    BleakClient, ble_device, self.address, self._disconnected_callback
                )
                self._notifications = NubertNotifications(self._client, self._handle_indication)
                await self._notifications.async_start()
                if not self._client.is_connected:
                    raise ConnectionError("Disconnected while subscribing to Nubert status")
                self.state.available = True
                backoff_idx = 0
                self._notify_listeners()
                await self._prime_status()
                while self._client.is_connected and not self._stopping:
                    await asyncio.sleep(5)
            except Exception as err:  # noqa: BLE001 -- must keep retrying regardless of cause
                _LOGGER.debug("Nubert connection attempt failed (%s)", type(err).__name__)
            finally:
                self.state.available = False
                self._notify_listeners()
                await self._cleanup_connection()
            if not self._stopping:
                await asyncio.sleep(const.RECONNECT_BACKOFF_SECONDS[backoff_idx])
                backoff_idx = min(backoff_idx + 1, len(const.RECONNECT_BACKOFF_SECONDS) - 1)

    async def _cleanup_connection(self) -> None:
        notifications, self._notifications = self._notifications, None
        client, self._client = self._client, None
        try:
            if notifications is not None:
                await notifications.async_stop()
        except Exception as err:  # noqa: BLE001 -- still release the connection
            _LOGGER.debug("Nubert notification cleanup failed (%s)", type(err).__name__)
        finally:
            if client is not None and client.is_connected:
                try:
                    await client.disconnect()
                except Exception as err:  # noqa: BLE001 -- allow subsequent reconnect
                    _LOGGER.debug("Nubert disconnect failed (%s)", type(err).__name__)

    def _disconnected_callback(self, _client: BleakClient) -> None:
        if _client is not self._client:
            return
        if self._notifications is not None:
            self._notifications.disconnected()
        self.state.available = False
        self._notify_listeners()

    def _handle_indication(self, _sender: BleakGATTCharacteristic, data: bytearray) -> None:
        payload = bytes(data)
        diagnostics.log_received(_LOGGER, payload)
        changed = False
        blob = protocol.parse_status_blob(payload)
        if blob is not None:
            changed = self._apply_status_blob(blob)
        elif (eq_bands := protocol.parse_eq_bands_push(payload)) is not None:
            if self.profile.supports(const.OPCODE_EQ_BAND):
                self.state.eq_bands = list(eq_bands)
                changed = True
        else:
            echo = protocol.parse_echo(payload)
            if echo is not None:
                changed = self._apply_echo(*echo)
        if changed:
            self._notify_listeners()

    async def _prime_status(self) -> None:
        for query in self.profile.status_queries:
            if self._client is None or not self._client.is_connected:
                return
            await self._write_packet(query)
            await asyncio.sleep(0.3)
        if (
            not self.profile.supports(const.OPCODE_EQ_QUERY)
            or self._client is None or not self._client.is_connected
        ):
            return
        await self._write_packet(protocol.encode_write(const.OPCODE_EQ_QUERY, const.EQ_QUERY_TRIGGER))
        await asyncio.sleep(0.3)

    async def async_refresh_status(self) -> None:
        """Re-run the full status refresh (bulk queries + EQ-band push).

        Needed after a preset switch: the device changes several DSP parameters together, but
        only echoes parameters written directly by us -- it never proactively announces what a
        preset switch changed. Call this after writing OPCODE_PRESET so the number/switch
        entities catch up.
        """
        await asyncio.sleep(0.3)  # let the device settle into the new preset before polling
        await self._prime_status()

    def _apply_status_blob(self, blob: dict[int, bytes]) -> bool:
        updates = self.profile.decode_status_blob(blob)
        for attribute, value in updates.items():
            setattr(self.state, attribute, value)
        return bool(updates)

    def _apply_echo(self, opcode: int, value: bytes) -> bool:
        updates = self.profile.decode_echo(opcode, value)
        for attribute, decoded in updates.items():
            if attribute == "eq_band":
                band_index, band_value = decoded
                self.state.eq_bands[band_index] = band_value
            else:
                setattr(self.state, attribute, decoded)
        return bool(updates)

    async def _write_packet(self, packet: bytes) -> None:
        if self.profile.id not in PROFILES:
            raise ValueError("Resolve the speaker model before sending BLE packets")
        # This is the single transport write boundary, including status priming. Do
        # not let a future caller bypass the model's destructive-command block.
        if packet not in const.STATUS_QUERIES:
            self.profile.validate_write(int.from_bytes(packet[:2], "little"), packet[2:])
        if self._client is None or not self._client.is_connected:
            raise ConnectionError("Nubert is not connected")
        _LOGGER.debug("TX HEX %s", packet.hex())
        await self._client.write_gatt_char(const.CHAR_UUID, packet, response=True)

    async def async_write(self, opcode: int, payload: bytes = b"") -> None:
        self.profile.validate_write(opcode, payload)
        await self._write_packet(protocol.encode_write(opcode, payload))
        if updates := self.profile.optimistic_updates(opcode, payload):
            for attribute, value in updates.items():
                setattr(self.state, attribute, value)
            self._notify_listeners()

"""Model-aware media player (power, volume, mute and source)."""
from __future__ import annotations

from homeassistant.components.media_player import (
    MediaPlayerDeviceClass,
    MediaPlayerEntity,
    MediaPlayerEntityFeature,
    MediaPlayerState,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_ADDRESS
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import protocol
from .const import (
    DOMAIN,
    OPCODE_INPUT,
    OPCODE_MUTE,
    OPCODE_POWER,
    OPCODE_PRESET,
    OPCODE_VOLUME,
    PRESET_COUNT,
)
from .device import NubertDevice

SOUND_MODE_LIST = [str(i) for i in range(1, PRESET_COUNT + 1)]

SUPPORTED_FEATURES = (
    MediaPlayerEntityFeature.VOLUME_SET
    | MediaPlayerEntityFeature.VOLUME_STEP
    | MediaPlayerEntityFeature.VOLUME_MUTE
    | MediaPlayerEntityFeature.SELECT_SOURCE
    | MediaPlayerEntityFeature.SELECT_SOUND_MODE
    | MediaPlayerEntityFeature.TURN_ON
    | MediaPlayerEntityFeature.TURN_OFF
)

VOLUME_STEP_DB = 1.0


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    device: NubertDevice = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([NubertMediaPlayer(device, entry)])


class NubertMediaPlayer(MediaPlayerEntity):
    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_name = None
    _attr_translation_key = "speaker"
    _attr_device_class = MediaPlayerDeviceClass.RECEIVER
    _attr_supported_features = SUPPORTED_FEATURES
    _attr_sound_mode_list = SOUND_MODE_LIST

    def __init__(self, device: NubertDevice, entry: ConfigEntry) -> None:
        self._device = device
        self._attr_source_list = list(device.profile.inputs)
        self._attr_supported_features = SUPPORTED_FEATURES
        if device.profile.authoritative_state:
            self._attr_sound_mode_list = ["custom", *SOUND_MODE_LIST]
        if not device.profile.supports(OPCODE_PRESET):
            self._attr_supported_features &= ~MediaPlayerEntityFeature.SELECT_SOUND_MODE
            self._attr_sound_mode_list = None
        address = entry.data[CONF_ADDRESS]
        self._attr_unique_id = f"{address}_media_player"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, address)},
            name=entry.title,
            manufacturer="Nubert",
            model=device.profile.name,
        )

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(self._device.add_listener(self._handle_update, replay=True))

    def _handle_update(self) -> None:
        self.async_write_ha_state()

    @property
    def available(self) -> bool:
        return self._device.state.available

    @property
    def state(self) -> MediaPlayerState | None:
        # XS-7500 power comes only from confirmed device notifications.
        if self._device.state.power_on is False:
            return MediaPlayerState.OFF
        if self._device.state.power_on is True:
            return MediaPlayerState.ON
        return None

    @property
    def volume_level(self) -> float | None:
        db = self._device.state.volume_db
        if db is None:
            return None
        return max(0.0, min(1.0, (db + 100) / 100))

    @property
    def is_volume_muted(self) -> bool | None:
        return self._device.state.muted

    @property
    def source(self) -> str | None:
        idx = self._device.state.input_index
        return self._device.profile.decode_input(idx) if idx is not None else None

    @property
    def sound_mode(self) -> str | None:
        preset = self._device.state.preset
        return "custom" if preset == 0 else str(preset) if preset is not None else None

    async def async_turn_on(self) -> None:
        await self._device.async_write(OPCODE_POWER, self._device.profile.encode_power(True))

    async def async_turn_off(self) -> None:
        await self._device.async_write(OPCODE_POWER, self._device.profile.encode_power(False))

    async def async_set_volume_level(self, volume: float) -> None:
        db = volume * 100 - 100
        await self._device.async_write(OPCODE_VOLUME, bytes([protocol.db_to_volume_byte(db)]))

    async def async_mute_volume(self, mute: bool) -> None:
        await self._device.async_write(OPCODE_MUTE, bytes([1 if mute else 0]))

    async def async_select_source(self, source: str) -> None:
        if source not in self._device.profile.inputs:
            return
        value = self._device.profile.encode_input(source)
        await self._device.async_write(OPCODE_INPUT, value)

    async def async_select_sound_mode(self, sound_mode: str) -> None:
        if sound_mode == "custom":
            return
        preset_index = int(sound_mode)
        await self._device.async_write(OPCODE_PRESET, bytes([preset_index]))

    async def async_volume_up(self) -> None:
        current_db = self._device.state.volume_db
        if current_db is None:
            return
        await self.async_set_volume_level(
            protocol.db_to_volume_byte(current_db + VOLUME_STEP_DB) / 100
        )

    async def async_volume_down(self) -> None:
        current_db = self._device.state.volume_db
        if current_db is None:
            return
        await self.async_set_volume_level(
            protocol.db_to_volume_byte(current_db - VOLUME_STEP_DB) / 100
        )

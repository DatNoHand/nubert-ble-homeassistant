"""Model-aware tone, frequency and indexed EQ number entities."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace

from homeassistant.components.number import NumberEntity, NumberEntityDescription, NumberMode
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_ADDRESS, EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import const, protocol
from .device import NubertDevice


@dataclass(frozen=True, kw_only=True)
class NubertNumberDescription(NumberEntityDescription):
    opcode: int
    attribute: str = ""
    to_byte: Callable[[float], int] = int
    band_index: int | None = None


DESCRIPTIONS = tuple(
    NubertNumberDescription(
        key=key, translation_key=key, opcode=opcode, attribute=attribute,
        native_min_value=minimum, native_max_value=maximum, native_step=step,
        native_unit_of_measurement=unit, mode=NumberMode.SLIDER, to_byte=encode,
        entity_category=EntityCategory.CONFIG if key == "balance" else None,
    )
    for key, opcode, attribute, minimum, maximum, step, unit, encode in (
        ("bass", const.OPCODE_BASS, "bass_db", const.TONE_MIN_DB, const.TONE_MAX_DB,
         const.TONE_STEP_DB, "dB", protocol.db_to_tone_byte),
        ("mid_high", const.OPCODE_MID_HIGH, "mid_high_db", const.TONE_MIN_DB, const.TONE_MAX_DB,
         const.TONE_STEP_DB, "dB", protocol.db_to_tone_byte),
        ("balance", const.OPCODE_BALANCE, "balance_db", const.TONE_MIN_DB, const.TONE_MAX_DB,
         const.TONE_STEP_DB, "dB", protocol.db_to_tone_byte),
        ("highpass", const.OPCODE_HIGHPASS, "highpass_hz", const.HIGHPASS_MIN_HZ, const.HIGHPASS_MAX_HZ,
         1, "Hz", lambda hz: protocol.clamp_hz(round(hz), const.HIGHPASS_MIN_HZ, const.HIGHPASS_MAX_HZ)),
        ("sub_crossover", const.OPCODE_SUB_CROSSOVER, "sub_crossover_hz",
         const.SUB_CROSSOVER_MIN_HZ, const.SUB_CROSSOVER_MAX_HZ,
         1, "Hz", lambda hz: protocol.clamp_hz(round(hz), const.SUB_CROSSOVER_MIN_HZ, const.SUB_CROSSOVER_MAX_HZ)),
    )
) + tuple(
    NubertNumberDescription(
        key=f"eq_band_{i}", translation_key="eq_band", translation_placeholders={"band": str(i + 1)},
        opcode=const.OPCODE_EQ_BAND, band_index=i,
        native_min_value=-5, native_max_value=5, native_step=10 / 12,
        native_unit_of_measurement="dB", mode=NumberMode.SLIDER, to_byte=protocol.db_to_eq_band_byte,
    ) for i in range(const.EQ_BAND_COUNT)
)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    device: NubertDevice = hass.data[const.DOMAIN][entry.entry_id]
    async_add_entities(NubertNumber(device, entry, desc) for desc in DESCRIPTIONS if device.profile.supports(desc.opcode))


class NubertNumber(NumberEntity):
    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_icon = "mdi:tune-vertical"
    entity_description: NubertNumberDescription

    def __init__(self, device: NubertDevice, entry: ConfigEntry, description: NubertNumberDescription) -> None:
        if description.band_index is not None and device.profile.reads_eq:
            description = replace(
                description, translation_key="eq_frequency",
                native_min_value=-6, native_max_value=6, native_step=1, to_byte=lambda db: round(db + 6),
                translation_placeholders={"index": str(description.band_index + 1),
                    "band": ("60 Hz", "240 Hz", "1 kHz", "3.5 kHz", "16 kHz")[description.band_index]},
            )
            self._attr_icon = "mdi:equalizer"
        if (control := device.profile.write_control(description.opcode)) is not None:
            description = replace(description, native_min_value=min(control.values), native_max_value=max(control.values),
                                  native_step=control.values[1] - control.values[0], to_byte=control.encode)
        self.entity_description = description
        self._device = device
        address = entry.data[CONF_ADDRESS]
        self._attr_unique_id = f"{address}_{description.key}"
        self._attr_device_info = DeviceInfo(identifiers={(const.DOMAIN, address)})

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(self._device.add_listener(self.async_write_ha_state, replay=True))

    @property
    def available(self) -> bool:
        return self._device.state.available

    @property
    def native_value(self) -> float | None:
        desc = self.entity_description
        if desc.band_index is None:
            return getattr(self._device.state, desc.attribute)
        raw = self._device.state.eq_bands[desc.band_index]
        if raw is None:
            return None
        return raw - 6 if self._device.profile.reads_eq else protocol.eq_band_byte_to_db(raw)

    async def async_set_native_value(self, value: float) -> None:
        desc = self.entity_description
        if desc.band_index is not None and self._device.profile.reads_eq:
            if not -6 <= value <= 6 or value != round(value):
                raise ValueError("EQ requires whole dB values from -6 to +6")
        if (control := self._device.profile.write_control(desc.opcode)) is not None:
            control.validate_value(value)
        raw = desc.to_byte(value)
        payload = protocol.encode_eq_band(desc.band_index, raw) if desc.band_index is not None else bytes([raw])
        await self._device.async_write(desc.opcode, payload)

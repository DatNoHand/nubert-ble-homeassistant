"""Explicit status refresh and model-gated one-shot actions.

Save Preset lives in select.py instead -- see NubertSavePresetSelect -- since it's naturally a
"choose which slot" action rather than a single trigger.
"""
from __future__ import annotations

from dataclasses import dataclass

from homeassistant.components.button import ButtonEntity, ButtonEntityDescription
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_ADDRESS, EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN, OPCODE_BT_PAIRING
from .device import NubertDevice


@dataclass(frozen=True, kw_only=True)
class NubertButtonDescription(ButtonEntityDescription):
    opcode: int | None = None
    payload: bytes = b"\x01"


DESCRIPTIONS: tuple[NubertButtonDescription, ...] = (
    NubertButtonDescription(
        key="bt_pairing_mode",
        translation_key="bt_pairing_mode",
        opcode=OPCODE_BT_PAIRING,
        payload=bytes([0x00]),
    ),
    NubertButtonDescription(
        key="refresh_status", translation_key="refresh_status",
        entity_category=EntityCategory.CONFIG, icon="mdi:refresh",
    ),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    device: NubertDevice = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        NubertButton(device, entry, desc) for desc in DESCRIPTIONS
        if desc.opcode is None or device.profile.supports(desc.opcode)
    )


class NubertButton(ButtonEntity):
    _attr_has_entity_name = True
    _attr_should_poll = False
    entity_description: NubertButtonDescription

    def __init__(
        self, device: NubertDevice, entry: ConfigEntry, description: NubertButtonDescription
    ) -> None:
        self.entity_description = description
        self._device = device
        address = entry.data[CONF_ADDRESS]
        self._attr_unique_id = f"{address}_{description.key}"
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, address)})

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(self._device.add_listener(self.async_write_ha_state, replay=True))

    @property
    def available(self) -> bool:
        return self._device.state.available

    async def async_press(self) -> None:
        desc = self.entity_description
        if desc.opcode is None:
            await self._device.async_refresh_status(delay=0)
        else:
            await self._device.async_write(desc.opcode, desc.payload)

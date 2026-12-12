"""Read advertised model identity through Home Assistant's shared Bluetooth stack."""
from homeassistant.components import bluetooth
from homeassistant.core import HomeAssistant


def advertised_name(hass: HomeAssistant, address: str) -> str | None:
    info = bluetooth.async_last_service_info(hass, address, connectable=True)
    if info is not None and info.name:
        return info.name
    device = bluetooth.async_ble_device_from_address(hass, address, connectable=True)
    return device.name if device is not None else None

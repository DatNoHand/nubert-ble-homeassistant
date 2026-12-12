"""Load transport modules without starting Home Assistant or using BLE hardware."""
import importlib
import sys
import types
from pathlib import Path
from unittest.mock import AsyncMock, Mock

import pytest
from aioesphomeapi import APIClient, APIVersion, BluetoothProxyFeature
from bleak import BleakClient
from bleak.backends.characteristic import BleakGATTCharacteristic
from bleak.backends.device import BLEDevice
from bleak.backends.service import BleakGATTService, BleakGATTServiceCollection
from bleak_esphome.backend.client import ESPHomeClient, ESPHomeClientData


@pytest.fixture
def transport():
    # Separate namespace from the existing pure protocol tests.
    name = "_nubert_transport_tests"
    if name not in sys.modules:
        package = types.ModuleType(name)
        package.__path__ = [str(Path(__file__).parents[1] / "custom_components/nubert_ble")]
        sys.modules[name] = package
    return importlib.import_module(f"{name}.notifications")


@pytest.fixture
def proxy_client(transport):
    """Use real Bleak + ESPHomeClient; mock only the proxy's network API."""
    def create(*, remote_caching=True, cccd=False, handle=12):
        api = Mock(spec=APIClient)
        registrations = []

        async def subscribe(address, ble_handle, callback, timeout):
            stop, remove = AsyncMock(), Mock()
            registrations.append((ble_handle, callback, stop, remove))
            return stop, remove

        api.bluetooth_gatt_start_notify = AsyncMock(side_effect=subscribe)
        info = Mock()
        info.bluetooth_proxy_feature_flags_compat.return_value = (
            BluetoothProxyFeature.REMOTE_CACHING.value if remote_caching else 0
        )
        data = ESPHomeClientData(
            bluetooth_device=Mock(), client=api, device_info=info,
            api_version=APIVersion(1, 10), title="test proxy", scanner=Mock(),
        )
        ble_device = BLEDevice(
            "00:00:00:00:00:01", "test speaker", {"source": "test", "address_type": 0}
        )
        client = BleakClient(ble_device, backend=ESPHomeClient, client_data=data)
        backend = client._backend
        backend._is_connected = True
        service = BleakGATTService(None, 1, "8e2ceaaa-0e27-11e7-93ae-92361f002671")
        char = BleakGATTCharacteristic(None, handle, transport.CHAR_UUID, ["notify"], lambda: 20, service)
        services = BleakGATTServiceCollection()
        services.add_service(service)
        services.add_characteristic(char)
        if cccd:
            from bleak.backends.descriptor import BleakGATTDescriptor
            services.add_descriptor(BleakGATTDescriptor(None, handle + 1, transport._CCCD_UUID, char))
        backend.services = services
        return types.SimpleNamespace(
            client=client, backend=backend, api=api, char=char, registrations=registrations,
        )

    return create


@pytest.fixture
def device_module(transport, monkeypatch):
    # HA is not available on Windows; only its device lookup/core annotations are stubbed.
    ha = types.ModuleType("homeassistant")
    components = types.ModuleType("homeassistant.components")
    components.bluetooth = types.SimpleNamespace(async_ble_device_from_address=Mock(return_value=object()))
    core = types.ModuleType("homeassistant.core")
    core.HomeAssistant = object
    monkeypatch.setitem(sys.modules, "homeassistant", ha)
    monkeypatch.setitem(sys.modules, "homeassistant.components", components)
    monkeypatch.setitem(sys.modules, "homeassistant.core", core)
    return importlib.import_module("_nubert_transport_tests.device")

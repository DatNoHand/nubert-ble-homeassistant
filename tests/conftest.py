"""Load transport modules without starting Home Assistant or using BLE hardware."""
import importlib
import sys
import types
from pathlib import Path
from unittest.mock import AsyncMock, Mock
from dataclasses import dataclass
from enum import IntFlag, StrEnum, auto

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
def protocol(transport):
    return importlib.import_module("_nubert_transport_tests.protocol")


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


@pytest.fixture
def ha_runtime(device_module, monkeypatch):
    """Small HA boundaries for executing our flow, setup and entity code on Windows.

    Form validation uses real probatio. This is not a full HA runtime fixture.
    """
    core = sys.modules["homeassistant.core"]
    core.callback = lambda function: function
    components = sys.modules["homeassistant.components"]
    components.bluetooth = device_module.bluetooth
    monkeypatch.setattr(device_module.bluetooth, "async_last_service_info", Mock(return_value=None), raising=False)
    monkeypatch.setattr(device_module.bluetooth, "async_ble_device_from_address", Mock(return_value=None))
    bluetooth_module = types.ModuleType("homeassistant.components.bluetooth")
    bluetooth_module.BluetoothServiceInfoBleak = types.SimpleNamespace
    monkeypatch.setitem(sys.modules, bluetooth_module.__name__, bluetooth_module)

    class Flow:
        def __init_subclass__(cls, **kwargs):
            pass

        async def async_set_unique_id(self, unique_id, **kwargs):
            self.unique_id = unique_id

        def _abort_if_unique_id_configured(self):
            if self.unique_id in self.hass.existing_unique_ids:
                raise RuntimeError("already_configured")

        def async_create_entry(self, **kwargs):
            return {"type": "create_entry", **kwargs}

        def async_show_form(self, **kwargs):
            return {"type": "form", **kwargs}

    class OptionsFlowWithReload(Flow):
        automatic_reload = True

    entries = types.ModuleType("homeassistant.config_entries")
    entries.ConfigEntry = types.SimpleNamespace
    entries.ConfigFlow = Flow
    entries.ConfigFlowResult = dict
    entries.OptionsFlowWithReload = OptionsFlowWithReload
    monkeypatch.setitem(sys.modules, entries.__name__, entries)

    class Platform(StrEnum):
        MEDIA_PLAYER = "media_player"
        NUMBER = "number"
        SWITCH = "switch"
        SELECT = "select"
        BUTTON = "button"

    constants = types.ModuleType("homeassistant.const")
    constants.CONF_ADDRESS = "address"
    constants.Platform = Platform
    constants.EntityCategory = StrEnum("EntityCategory", {"CONFIG": "config"})
    monkeypatch.setitem(sys.modules, constants.__name__, constants)
    exceptions = types.ModuleType("homeassistant.exceptions")
    class ConfigEntryNotReady(Exception):
        def __init__(self, *args, **kwargs):
            super().__init__(*args)
            self.translation_key = kwargs.get("translation_key")

    exceptions.ConfigEntryNotReady = ConfigEntryNotReady
    monkeypatch.setitem(sys.modules, exceptions.__name__, exceptions)

    class Entity:
        def async_on_remove(self, callback):
            self._remove_callbacks = getattr(self, "_remove_callbacks", []) + [callback]

        def async_write_ha_state(self):
            pass

    @dataclass(frozen=True, kw_only=True)
    class Description:
        key: str
        translation_key: str = ""
        native_min_value: float = 0
        native_max_value: float = 0
        native_step: float = 0
        native_unit_of_measurement: str = ""
        mode: str = ""
        translation_placeholders: dict | None = None
        entity_category: str | None = None
        icon: str | None = None

    class Feature(IntFlag):
        VOLUME_SET = auto()
        VOLUME_STEP = auto()
        VOLUME_MUTE = auto()
        SELECT_SOURCE = auto()
        SELECT_SOUND_MODE = auto()
        TURN_ON = auto()
        TURN_OFF = auto()

    for platform, entity_name in (
        ("media_player", "MediaPlayer"), ("number", "Number"), ("switch", "Switch"),
        ("select", "Select"), ("button", "Button"),
    ):
        module = types.ModuleType(f"homeassistant.components.{platform}")
        setattr(module, f"{entity_name}Entity", Entity)
        setattr(module, f"{entity_name}EntityDescription", Description)
        module.NumberMode = types.SimpleNamespace(SLIDER="slider")
        module.MediaPlayerEntityFeature = Feature
        module.MediaPlayerDeviceClass = types.SimpleNamespace(RECEIVER="receiver")
        module.MediaPlayerState = types.SimpleNamespace(ON="on", OFF="off")
        monkeypatch.setitem(sys.modules, module.__name__, module)
    helpers = types.ModuleType("homeassistant.helpers")
    entity = types.ModuleType("homeassistant.helpers.entity")
    entity.DeviceInfo = dict
    entity_platform = types.ModuleType("homeassistant.helpers.entity_platform")
    entity_platform.AddEntitiesCallback = object
    for module in (helpers, entity, entity_platform):
        monkeypatch.setitem(sys.modules, module.__name__, module)

    # Implements the selector's documented validation/serialization boundary. HA's
    # full selector module imports the entire core; Probatio itself stays real.
    import probatio

    class SelectSelector:
        def __init__(self, config):
            self.config = config

        def __call__(self, value):
            return probatio.In(self.config["options"])(value)

        def serialize(self):
            return {"selector": {"select": self.config}}

    selector = types.ModuleType("homeassistant.helpers.selector")
    selector.SelectSelector = SelectSelector
    selector.SelectSelectorConfig = dict
    selector.SelectSelectorMode = types.SimpleNamespace(DROPDOWN="dropdown")
    monkeypatch.setitem(sys.modules, selector.__name__, selector)

    def load(name):
        fullname = f"_nubert_transport_tests.{name}"
        if name == "integration":
            spec = importlib.util.spec_from_file_location(
                fullname, Path(__file__).parents[1] / "custom_components/nubert_ble/__init__.py",
                submodule_search_locations=None,
            )
            module = importlib.util.module_from_spec(spec)
            monkeypatch.setitem(sys.modules, fullname, module)
            spec.loader.exec_module(module)
            return module
        module = importlib.import_module(fullname)
        return importlib.reload(module)

    load("model_config")

    def make_device(model="xs_7500", *, connected=True, address="test"):
        profiles = importlib.import_module("_nubert_transport_tests.models")
        device = device_module.NubertDevice(object(), address, profiles.PROFILES[model])
        if connected:
            device._client = types.SimpleNamespace(is_connected=True, write_gatt_char=AsyncMock())
        return device

    return types.SimpleNamespace(
        load=load, bluetooth=device_module.bluetooth, device_module=device_module,
        make_device=make_device,
        ConfigEntryNotReady=exceptions.ConfigEntryNotReady,
    )

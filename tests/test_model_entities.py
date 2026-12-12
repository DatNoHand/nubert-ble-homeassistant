"""Verify model profiles are used by entities and the live device, not only codecs."""
import asyncio
import importlib
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest


@pytest.mark.parametrize("model,on,off,source,source_code", [
    ("x2", "1f0101", "1f0100", "XLR", 2),
    ("xs_7500", "1f0100", "1f0101", "Port (HDMI-ARC)", 8),
])
def test_media_player_commands_and_ids(ha_runtime, model, on, off, source, source_code):
    async def run():
        profiles = importlib.import_module("_nubert_transport_tests.models")
        module = ha_runtime.load("media_player")
        address = "00:00:00:00:00:01"
        device = ha_runtime.device_module.NubertDevice(object(), address, profiles.PROFILES[model])
        device._client = SimpleNamespace(is_connected=True, write_gatt_char=AsyncMock())
        entity = module.NubertMediaPlayer(device, SimpleNamespace(data={"address": address}, title="speaker"))
        assert entity._attr_unique_id == f"{address}_media_player"
        assert entity._attr_device_info["identifiers"] == {("nubert_ble", address)}
        assert entity._attr_source_list == list(device.profile.inputs)
        await entity.async_turn_on()
        assert device._client.write_gatt_char.call_args.args[1].hex() == on
        assert entity.state == ("on" if model == "x2" else None)
        device._handle_indication(None, bytearray.fromhex("1e0100" if model == "xs_7500" else "fa0100"))
        assert entity.state == "on"
        await entity.async_turn_off()
        assert device._client.write_gatt_char.call_args.args[1].hex() == off
        assert entity.state == ("off" if model == "x2" else "on")
        if model == "xs_7500":
            device._handle_indication(None, bytearray.fromhex("1e0101"))
        assert entity.state == "off"
        for mute, command in ((True, "4b0101"), (False, "4b0100")):
            await entity.async_mute_volume(mute)
            assert device._client.write_gatt_char.call_args.args[1].hex() == command
            if model == "xs_7500":
                device._handle_indication(None, bytearray.fromhex(command.replace("4b", "4a", 1)))
            assert entity.is_volume_muted is mute
        await entity.async_select_source(source)
        assert device._client.write_gatt_char.call_args.args[1] == bytes([0x0F, 0x01, source_code])
        assert entity.source == (source if model == "x2" else None)
        device._handle_indication(None, bytearray([0x0E, 1, source_code]))
        assert entity.source == source
        count = device._client.write_gatt_char.await_count
        await entity.async_select_source("Unsupported")
        assert device._client.write_gatt_char.await_count == count
        device._apply_echo(0x010E, b"\x02")
        assert entity.source == ("XLR" if model == "x2" else "Wireless")
        device.state.input_index = 2
        assert entity.source == ("XLR" if model == "x2" else "Wireless")
        device.state.input_index = 9
        assert entity.source == ("Port" if model == "x2" else None)
        device._apply_echo(0x010E, b"\x09")
        assert entity.source == ("Port" if model == "x2" else None)
        sound_feature = module.MediaPlayerEntityFeature.SELECT_SOUND_MODE
        assert bool(entity._attr_supported_features & sound_feature)
    asyncio.run(run())


@pytest.mark.parametrize("model", ["x2", "xs_7500"])
def test_write_failure_does_not_change_optimistic_state(ha_runtime, model):
    async def run():
        profiles = importlib.import_module("_nubert_transport_tests.models")
        device = ha_runtime.device_module.NubertDevice(object(), "test", profiles.PROFILES[model])
        device.async_write = AsyncMock(side_effect=ConnectionError("offline"))
        entity = ha_runtime.load("media_player").NubertMediaPlayer(
            device, SimpleNamespace(data={"address": "test"}, title="test")
        )
        before = device.state.power_on
        with pytest.raises(ConnectionError):
            await entity.async_turn_off()
        assert device.state.power_on is before
        with pytest.raises(ConnectionError):
            await entity.async_select_source("AUX")
        assert device.state.input_index is None
        with pytest.raises(ConnectionError):
            await entity.async_mute_volume(True)
        assert device.state.muted is None
    asyncio.run(run())


@pytest.mark.parametrize("platform,count,xs_count", [("number", 10, 10), ("switch", 2, 3), ("select", 2, 6), ("button", 2, 1)])
@pytest.mark.parametrize("model", ["x2", "xs_7500"])
def test_platforms_only_create_supported_entities(ha_runtime, platform, count, xs_count, model):
    async def run():
        profiles = importlib.import_module("_nubert_transport_tests.models")
        module = ha_runtime.load(platform)
        device = ha_runtime.device_module.NubertDevice(object(), "test", profiles.PROFILES[model])
        entry = SimpleNamespace(data={"address": "test"}, entry_id="unchanged")
        hass = SimpleNamespace(data={"nubert_ble": {"unchanged": device}})
        entities = []
        await module.async_setup_entry(hass, entry, entities.extend)
        assert len(entities) == (count if model == "x2" else xs_count)
        assert all(entity._attr_unique_id.startswith("test_") for entity in entities)
        config_keys = {"channel", "display_content", "display_light", "auto_power", "refresh_status", "save_preset_select"}
        for entity in entities:
            desc = getattr(entity, "entity_description", None)
            category = getattr(entity, "_attr_entity_category", getattr(desc, "entity_category", None))
            key = entity._attr_unique_id.removeprefix("test_")
            assert category == ("config" if key in config_keys else None)
    asyncio.run(run())


@pytest.mark.parametrize("model,eq_query", [("x2", True), ("xs_7500", False)])
def test_priming_preserves_bulk_queries_but_gates_eq(ha_runtime, monkeypatch, model, eq_query):
    async def run():
        profiles = importlib.import_module("_nubert_transport_tests.models")
        device = ha_runtime.device_module.NubertDevice(object(), "test", profiles.PROFILES[model])
        device._client = SimpleNamespace(is_connected=True, write_gatt_char=AsyncMock())
        monkeypatch.setattr(ha_runtime.device_module.asyncio, "sleep", AsyncMock())
        await device._prime_status()
        packets = [call.args[1] for call in device._client.write_gatt_char.call_args_list]
        assert packets[:3] == list(profiles.const.STATUS_QUERIES)
        assert (bytes.fromhex("400110") in packets) is eq_query
        assert packets == list(device.profile.status_queries) + ([bytes.fromhex("400110")] if eq_query else [])
    asyncio.run(run())


def test_xs_uses_verified_dsp_and_power_reports(ha_runtime):
    profiles = importlib.import_module("_nubert_transport_tests.models")
    device = ha_runtime.device_module.NubertDevice(object(), "test", profiles.XS7500)
    device._handle_indication(None, bytearray.fromhex("10050406060606"))
    assert device.state.eq_bands == [4, 6, 6, 6, 6]
    device._handle_indication(None, bytearray.fromhex("0a012e"))
    assert device.state.volume_db == -54
    device._apply_echo(0x011E, b"\x00")
    assert device.state.power_on is True
    device._apply_status_blob({0x0A: b"", 0x20: b"\x1e"})
    assert device.state.bass_db == 5
    assert device.state.volume_db == -54
    with pytest.raises(ValueError, match="not supported"):
        asyncio.run(device.async_write(profiles.const.OPCODE_BT_PAIRING, b"\x01"))

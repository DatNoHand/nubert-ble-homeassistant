"""Owner-verified XS-7500 writes, finite values and destructive-command regressions."""
import asyncio
import importlib
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest


def make_device(ha_runtime, model="xs_7500"):
    models = importlib.import_module("_nubert_transport_tests.models")
    device = ha_runtime.device_module.NubertDevice(object(), "test", models.PROFILES[model])
    device._client = SimpleNamespace(is_connected=True, write_gatt_char=AsyncMock())
    return device


@pytest.mark.parametrize("key,value,hex_command", [
    ("bass", -2, "210110"), ("bass", 0, "210114"), ("bass", 2, "210118"),
    ("mid_high", -2, "230110"), ("mid_high", 0, "230114"), ("mid_high", 2, "230118"),
    ("balance", -2, "250110"), ("balance", 0, "250114"), ("balance", 2, "250118"),
    ("highpass", 40, "270128"), ("highpass", 60, "27013c"), ("highpass", 80, "270150"),
    ("sub_crossover", 60, "29013c"), ("sub_crossover", 80, "290150"), ("sub_crossover", 100, "290164"),
])
def test_number_entity_sends_verified_packets(ha_runtime, key, value, hex_command):
    async def run():
        device = make_device(ha_runtime)
        module = ha_runtime.load("number")
        description = next(d for d in module.DESCRIPTIONS if d.key == key)
        entity = module.NubertNumber(device, SimpleNamespace(data={"address": "test"}), description)
        assert entity._attr_unique_id == f"test_{key}"
        assert entity.native_value is None  # No fabricated initial DSP state.
        await entity.async_set_native_value(value)
        assert device._client.write_gatt_char.call_args.args[1].hex() == hex_command
        assert entity.native_value == value  # Write-optimistic, not readback.
        if key == "balance":
            assert entity.entity_description.translation_key == "balance_attenuation"
    asyncio.run(run())


@pytest.mark.parametrize("key,minimum,maximum,step,bad", [
    ("bass", -2, 2, 2, -1), ("mid_high", -2, 2, 2, 1),
    ("balance", -2, 2, 2, -2.01), ("highpass", 40, 80, 20, 50),
    ("sub_crossover", 60, 100, 20, 90),
])
def test_only_tested_number_values_are_offered_and_accepted(ha_runtime, key, minimum, maximum, step, bad):
    async def run():
        device = make_device(ha_runtime)
        module = ha_runtime.load("number")
        entity = module.NubertNumber(
            device, SimpleNamespace(data={"address": "test"}), next(d for d in module.DESCRIPTIONS if d.key == key)
        )
        desc = entity.entity_description
        assert (desc.native_min_value, desc.native_max_value, desc.native_step) == (minimum, maximum, step)
        for value in (bad, minimum - step, maximum + step, float("nan")):
            with pytest.raises(ValueError):
                await entity.async_set_native_value(value)
        device._client.write_gatt_char.assert_not_awaited()
        assert entity.native_value is None
    asyncio.run(run())


@pytest.mark.parametrize("key,on,hex_command", [
    ("loudness", False, "2b0200"), ("loudness", True, "2b0201"),
    ("analog_gain", False, "330100"), ("analog_gain", True, "330101"),
])
def test_switch_writes(ha_runtime, key, on, hex_command):
    async def run():
        device = make_device(ha_runtime)
        module = ha_runtime.load("switch")
        entity = module.NubertSwitch(
            device, SimpleNamespace(data={"address": "test"}), next(d for d in module.DESCRIPTIONS if d.key == key)
        )
        assert entity.is_on is None
        await (entity.async_turn_on() if on else entity.async_turn_off())
        assert device._client.write_gatt_char.call_args.args[1].hex() == hex_command
        assert entity.is_on is on
    asyncio.run(run())


@pytest.mark.parametrize("slot", [1, 2, 3])
@pytest.mark.parametrize("platform", ["select", "media_player"])
def test_recall_slots_and_invalidation(ha_runtime, slot, platform):
    async def run():
        device = make_device(ha_runtime)
        module = ha_runtime.load(platform)
        device.async_refresh_status = AsyncMock()
        device.state.bass_db, device.state.loudness = 2.0, True
        entry = SimpleNamespace(data={"address": "test"}, title="test")
        if platform == "select":
            entity = module.NubertPresetSelect(device, entry)
            assert entity._attr_options == ["1", "2", "3"]
            await entity.async_select_option(str(slot))
        else:
            entity = module.NubertMediaPlayer(device, entry)
            assert entity._attr_sound_mode_list == ["1", "2", "3"]
            await entity.async_select_sound_mode(str(slot))
        assert device._client.write_gatt_char.call_args.args[1] == bytes([0x49, 1, slot])
        assert device.state.preset == slot
        assert device.state.bass_db is None and device.state.loudness is None
        device.async_refresh_status.assert_awaited_once()
    asyncio.run(run())


@pytest.mark.parametrize("packet", ["210112", "270132", "29015a", "2b0202", "330102", "490100", "490104"])
def test_raw_untested_values_are_rejected(ha_runtime, packet):
    async def run():
        device = make_device(ha_runtime)
        data = bytes.fromhex(packet)
        with pytest.raises(ValueError):
            await device.async_write(int.from_bytes(data[:2], "little"), data[2:])
        device._client.write_gatt_char.assert_not_awaited()
    asyncio.run(run())


@pytest.mark.parametrize("profile_kind", ["xs", "unresolved", "future", "xs_with_pairing_whitelisted"])
@pytest.mark.parametrize("payload", [b"\x00", b"\x01", b"", b"\xff"])
def test_pairing_opcode_cannot_escape_model_guard(ha_runtime, profile_kind, payload):
    async def run():
        models = importlib.import_module("_nubert_transport_tests.models")
        profile = {
            "xs": models.XS7500,
            "unresolved": None,
            "future": replace(models.X2, id="future"),
            "xs_with_pairing_whitelisted": replace(models.XS7500, supported_opcodes=models.XS7500.supported_opcodes | {0x012F}),
        }[profile_kind]
        device = ha_runtime.device_module.NubertDevice(object(), "test", profile)
        device._client = SimpleNamespace(is_connected=True, write_gatt_char=AsyncMock())
        with pytest.raises(ValueError):
            await device.async_write(0x012F, payload)
        with pytest.raises(ValueError):
            await device._write_packet(b"\x2f\x01" + payload)
        device._client.write_gatt_char.assert_not_awaited()
    asyncio.run(run())


def test_unresolved_device_neither_connects_nor_primes(ha_runtime):
    async def run():
        device = ha_runtime.device_module.NubertDevice(object(), "test")
        device._client = SimpleNamespace(is_connected=True, write_gatt_char=AsyncMock())
        with pytest.raises(ValueError):
            await device.async_start()
        assert device._connection_task is None
        await device._prime_status()
        device._client.write_gatt_char.assert_not_awaited()
    asyncio.run(run())


@pytest.mark.parametrize("packet", ["11020006", "400110", "470101"])
def test_unverified_functions_remain_blocked(ha_runtime, packet):
    async def run():
        device = make_device(ha_runtime)
        data = bytes.fromhex(packet)
        with pytest.raises(ValueError):
            await device.async_write(int.from_bytes(data[:2], "little"), data[2:])
        device._client.write_gatt_char.assert_not_awaited()
    asyncio.run(run())


def test_legacy_pairing_button_keeps_its_packet(ha_runtime):
    async def run():
        device = make_device(ha_runtime, "x2")
        module = ha_runtime.load("button")
        entity = module.NubertButton(device, SimpleNamespace(data={"address": "test"}), module.DESCRIPTIONS[0])
        await entity.async_press()
        assert device._client.write_gatt_char.call_args.args[1] == bytes.fromhex("2f0100")
        xs = make_device(ha_runtime)
        entity = module.NubertButton(xs, SimpleNamespace(data={"address": "test"}), module.DESCRIPTIONS[0])
        with pytest.raises(ValueError):
            await entity.async_press()
        xs._client.write_gatt_char.assert_not_awaited()
    asyncio.run(run())


def test_dsp_writes_do_not_enable_dsp_readback(ha_runtime):
    async def run():
        device = make_device(ha_runtime)
        await device.async_write(0x0121, b"\x18")
        listener = Mock()
        device.add_listener(listener)
        device._handle_indication(None, bytearray.fromhex("200110"))
        device._handle_indication(None, bytearray.fromhex("8603200110"))
        assert device.state.bass_db == 2.0  # Last HA write, not the unverified report.
        listener.assert_not_called()
    asyncio.run(run())


def test_failed_dsp_write_keeps_previous_state(ha_runtime):
    async def run():
        device = make_device(ha_runtime)
        device.state.bass_db = -2.0
        device._client.write_gatt_char.side_effect = ConnectionError("offline")
        with pytest.raises(ConnectionError):
            await device.async_write(0x0121, b"\x18")
        assert device.state.bass_db == -2.0
    asyncio.run(run())


@pytest.mark.parametrize("key,minimum,maximum,step", [
    ("bass", -5, 5, 0.5), ("mid_high", -5, 5, 0.5), ("balance", -5, 5, 0.5),
    ("highpass", 10, 140, 1), ("sub_crossover", 20, 140, 1),
])
def test_legacy_number_ranges_and_encoders_are_preserved(ha_runtime, key, minimum, maximum, step):
    async def run():
        device = make_device(ha_runtime, "x2")
        module = ha_runtime.load("number")
        description = next(d for d in module.DESCRIPTIONS if d.key == key)
        entity = module.NubertNumber(device, SimpleNamespace(data={"address": "test"}), description)
        assert entity.entity_description is description
        assert (description.native_min_value, description.native_max_value, description.native_step) == (minimum, maximum, step)
        for value in (minimum, maximum):
            await entity.async_set_native_value(value)
            assert device._client.write_gatt_char.call_args.args[1] == description.opcode.to_bytes(2, "little") + bytes([description.to_byte(value)])
        assert entity.native_value is None  # Legacy X-2 still waits for live DSP readback.
    asyncio.run(run())


@pytest.mark.parametrize("packet", ["11020406", "400110", "470103"])
def test_legacy_eq_query_and_save_remain_available(ha_runtime, packet):
    async def run():
        device = make_device(ha_runtime, "x2")
        data = bytes.fromhex(packet)
        await device.async_write(int.from_bytes(data[:2], "little"), data[2:])
        assert device._client.write_gatt_char.call_args.args[1] == data
    asyncio.run(run())

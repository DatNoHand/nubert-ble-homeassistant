"""Owner-verified XS-7500 writes, device readback and destructive-command regressions."""
import asyncio
import importlib
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest


@pytest.mark.parametrize("key,minimum,maximum,step,bad,commands", [
    ("bass", -10, 10, 0.5, -1.1, [(-10,"210100"),(-2,"210110"),(0,"210114"),(2,"210118")]),
    ("mid_high", -10, 10, 0.5, 1.1, [(-2,"230110"),(0,"230114"),(2,"230118"),(10,"230128")]),
    ("balance", -10, 10, 0.5, -2.01, [(-2,"250110"),(0,"250114"),(2,"250118"),(-0.5,"250113")]),
    ("highpass", 10, 140, 1, 50.1, [(10,"27010a"),(40,"270128"),(60,"27013c"),(80,"270150")]),
    ("sub_crossover", 20, 140, 1, 90.1, [(20,"290114"),(60,"29013c"),(80,"290150"),(100,"290164")]),
])
def test_number_ranges_packets_and_rx(ha_runtime, key, minimum, maximum, step, bad, commands):
    async def run():
        device = ha_runtime.make_device()
        module = ha_runtime.load("number")
        entity = module.NubertNumber(device, SimpleNamespace(data={"address":"test"}),
                                    next(d for d in module.DESCRIPTIONS if d.key == key))
        desc = entity.entity_description
        assert entity._attr_unique_id == f"test_{key}" and entity.native_value is None
        assert (desc.native_min_value, desc.native_max_value, desc.native_step) == (minimum, maximum, step)
        for value in (bad, minimum-step, maximum+step, float("nan")):
            with pytest.raises(ValueError):
                await entity.async_set_native_value(value)
        device._client.write_gatt_char.assert_not_awaited()
        for value, packet in commands:
            previous = entity.native_value
            await entity.async_set_native_value(value)
            assert device._client.write_gatt_char.call_args.args[1].hex() == packet
            assert entity.native_value == previous
            device._handle_indication(None, bytearray([(desc.opcode-1) & 0xFF, 1, bytes.fromhex(packet)[-1]]))
            assert entity.native_value == value
    asyncio.run(run())


@pytest.mark.parametrize("key,tx,rx", [("loudness","2b02",0x2A),("analog_gain","3301",0x32),("auto_power","1b01",0x1A)])
def test_switch_writes(ha_runtime, key, tx, rx):
    async def run():
        device = ha_runtime.make_device()
        module = ha_runtime.load("switch")
        entity = module.NubertSwitch(device, SimpleNamespace(data={"address":"test"}),
                                    next(d for d in module.DESCRIPTIONS if d.key == key))
        assert entity.is_on is None
        for on in (False, True):
            previous = entity.is_on
            await (entity.async_turn_on() if on else entity.async_turn_off())
            assert device._client.write_gatt_char.call_args.args[1].hex() == tx + f"{int(on):02x}"
            assert entity.is_on is previous
            device._handle_indication(None, bytearray([rx, 1, int(on)]))
            assert entity.is_on is on
    asyncio.run(run())


@pytest.mark.parametrize("slot", [1, 2, 3])
@pytest.mark.parametrize("platform", ["select", "media_player", "save"])
def test_recall_slots_and_invalidation(ha_runtime, slot, platform):
    async def run():
        device = ha_runtime.make_device()
        module = ha_runtime.load("select" if platform == "save" else platform)
        device._prime_status = AsyncMock()
        device.state.bass_db, device.state.loudness = 2.0, True
        entry = SimpleNamespace(data={"address": "test"}, title="test")
        if platform == "save":
            entity = module.NubertSavePresetSelect(device, entry)
            await entity.async_select_option(str(slot))
            assert entity.current_option is None
        elif platform == "select":
            entity = module.NubertPresetSelect(device, entry)
            assert entity._attr_options == ["custom", "1", "2", "3"]
            await entity.async_select_option(str(slot))
        else:
            entity = module.NubertMediaPlayer(device, entry)
            assert entity._attr_sound_mode_list == ["custom", "1", "2", "3"]
            await entity.async_select_sound_mode(str(slot))
        assert device._client.write_gatt_char.call_args.args[1] == bytes([0x49, 1, slot])
        packets = [call.args[1] for call in device._client.write_gatt_char.call_args_list]
        assert packets == ([bytes([0x47, 1, slot])] if platform == "save" else []) + [bytes([0x49, 1, slot])]
        assert device.state.preset is None
        assert device.state.bass_db == 2.0  # No assumed recall until device confirmation.
        device._handle_indication(None, bytearray([0x48, 1, slot]))
        assert device.state.preset == slot
        assert device.state.bass_db == 2.0 and device.state.loudness is True
        assert {"bass_db", "loudness"} <= device.pending_status
        await device.async_refresh_status(delay=0)
        device._prime_status.assert_awaited_once()
    asyncio.run(run())


@pytest.mark.parametrize("packet", ["210129", "270109", "290113", "2b0202", "330102", "490100", "490104", "400110", "470100", "470104"])
def test_raw_untested_values_are_rejected(ha_runtime, packet):
    async def run():
        device = ha_runtime.make_device()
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


def test_legacy_pairing_button_keeps_its_packet(ha_runtime):
    async def run():
        device = ha_runtime.make_device("x2")
        module = ha_runtime.load("button")
        entity = module.NubertButton(device, SimpleNamespace(data={"address": "test"}), module.DESCRIPTIONS[0])
        await entity.async_press()
        assert device._client.write_gatt_char.call_args.args[1] == bytes.fromhex("2f0100")
        xs = ha_runtime.make_device()
        entity = module.NubertButton(xs, SimpleNamespace(data={"address": "test"}), module.DESCRIPTIONS[0])
        with pytest.raises(ValueError):
            await entity.async_press()
        xs._client.write_gatt_char.assert_not_awaited()
    asyncio.run(run())


def test_dsp_readback_overrides_requested_value(ha_runtime):
    async def run():
        device = ha_runtime.make_device()
        await device.async_write(0x0121, b"\x18")
        listener = Mock()
        device.add_listener(listener)
        device._handle_indication(None, bytearray.fromhex("200110"))
        device._handle_indication(None, bytearray.fromhex("8603200110"))
        assert device.state.bass_db == -2.0
        listener.assert_called_once()  # Identical bulk repeats need no second state write.
    asyncio.run(run())


@pytest.mark.parametrize("failure", ["dsp", "save", "activate"])
def test_failed_write_preserves_state_without_repeating_save(ha_runtime, failure):
    async def run():
        device = ha_runtime.make_device()
        device.state.bass_db, device.state.preset = -2.0, 2
        device._client.write_gatt_char.side_effect = (
            [None, ConnectionError("offline")] if failure == "activate" else ConnectionError("offline")
        )
        save = ha_runtime.load("select").NubertSavePresetSelect(device, SimpleNamespace(data={"address":"test"}))
        with pytest.raises(ConnectionError):
            if failure == "dsp":
                await device.async_write(0x0121, b"\x18")
            else:
                await save.async_select_option("1")
        packets = [call.args[1] for call in device._client.write_gatt_char.call_args_list]
        expected = [bytes.fromhex("210118")] if failure == "dsp" else [bytes.fromhex("470101")]
        if failure == "activate":
            expected.append(bytes.fromhex("490101"))
        assert packets == expected
        assert device.state.bass_db == -2 and device.state.preset == 2 and save.current_option is None
        assert device._refresh_task is None
    asyncio.run(run())


@pytest.mark.parametrize("key,minimum,maximum,step", [
    ("bass", -5, 5, 0.5), ("mid_high", -5, 5, 0.5), ("balance", -5, 5, 0.5),
    ("highpass", 10, 140, 1), ("sub_crossover", 20, 140, 1),
])
def test_legacy_number_ranges_and_encoders_are_preserved(ha_runtime, key, minimum, maximum, step):
    async def run():
        device = ha_runtime.make_device("x2")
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
        device = ha_runtime.make_device("x2")
        data = bytes.fromhex(packet)
        await device.async_write(int.from_bytes(data[:2], "little"), data[2:])
        assert device._client.write_gatt_char.call_args.args[1] == data
    asyncio.run(run())


def test_setting_commands_wait_for_rx(ha_runtime):
    async def run():
        device = ha_runtime.make_device()
        module = ha_runtime.load("select")
        entry = SimpleNamespace(data={"address":"test"})
        commands = {"wide_sound":"750104", "channel":"370101", "display_content":"430101", "display_light":"450102"}
        for control in device.profile.select_controls:
            entity = module.NubertSettingSelect(device, entry, control)
            assert entity.current_option is None
            assert not hasattr(entity, "_attr_entity_registry_enabled_default")
            await entity.async_select_option(control.options[-1])
            assert device._client.write_gatt_char.call_args.args[1].hex() == commands[control.attribute]
            assert entity.current_option is None
            # Device reports a different value: RX must win over the requested option.
            device._handle_indication(None, bytearray([(control.opcode - 1) & 0xFF, 1, 0]))
            assert entity.current_option == control.options[0]
            before = device._client.write_gatt_char.await_count
            with pytest.raises(ValueError):
                await entity.async_select_option("unsupported")
            assert device._client.write_gatt_char.await_count == before
        for entity, action in (
            (module.NubertPresetSelect(device, entry), "async_select_option"),
            (ha_runtime.load("media_player").NubertMediaPlayer(device, SimpleNamespace(data={"address":"test"}, title="test")), "async_select_sound_mode"),
        ):
            before = device._client.write_gatt_char.await_count
            await getattr(entity, action)("custom")
            assert device._client.write_gatt_char.await_count == before
    asyncio.run(run())


def test_indexed_eq_only_writes_the_changed_band_with_xs_encoding(ha_runtime):
    async def run():
        device = ha_runtime.make_device()
        module = ha_runtime.load("number")
        entry = SimpleNamespace(data={"address":"test"})
        entities = [module.NubertNumber(device, entry, desc) for desc in module.DESCRIPTIONS if desc.band_index is not None]
        for index, entity in enumerate(entities):
            desc = entity.entity_description
            assert (desc.native_min_value, desc.native_max_value, desc.native_step) == (-6, 6, 1)
            assert entity.native_value is None
            assert desc.translation_key == "eq_frequency"
            assert desc.translation_placeholders["index"] == str(index + 1)
            assert entity._attr_unique_id == f"test_eq_band_{index}"
            await entity.async_set_native_value(0)
            assert device._client.write_gatt_char.call_args.args[1] == bytes([0x11, 2, index, 6])
            assert device.state.eq_bands == [None] * 5  # Other bands need not be invented/read.
        device._handle_indication(None, bytearray.fromhex("1005000306090c"))
        raw = list(device.state.eq_bands)
        for index, entity in enumerate(entities):
            assert entity.native_value == raw[index] - 6
            target = 6 - index  # Index 4 -> +2 dB -> exactly 11020408.
            await entity.async_set_native_value(target)
            expected = raw.copy()
            expected[index] = target + 6
            packet = device._client.write_gatt_char.call_args.args[1]
            assert packet == bytes([0x11, 2, index, target + 6])
            assert device.state.eq_bands == raw  # No optimistic update.
            device._handle_indication(None, bytearray([0x10, 2, index, target + 6]))
            assert device.state.eq_bands == raw  # No inferred indexed XS RX decoder.
            device._handle_indication(None, bytearray([0x10, 5, *expected]))
            raw = expected
            assert entity.native_value == target
        before = device._client.write_gatt_char.await_count
        for value in (-7, 7, 0.5, float("nan")):
            with pytest.raises(ValueError):
                await entities[0].async_set_native_value(value)
        for payload in (b"\x06", b"\x00\x06\x06", b"\x05\x06", b"\x04\x0d"):
            with pytest.raises(ValueError):
                await device.async_write(0x0211, payload)
        for send in (device.async_write(0x0511, b"\x06" * 5), device._write_packet(bytes.fromhex("11050606060606"))):
            with pytest.raises(ValueError):
                await send
        assert device._client.write_gatt_char.await_count == before
    asyncio.run(run())

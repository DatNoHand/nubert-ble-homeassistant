"""Device-authoritative initialization, notification delivery and recall refreshes."""
import asyncio
from dataclasses import asdict
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest


# Owner-confirmed RX data; no generated candidate TX commands are exercised.
FIELDS = {
    0x1E: b"\x00", 0x0A: b"\x2e", 0x4A: b"\x01", 0x0E: b"\x08",
    0x20: b"\x00", 0x22: b"\x28", 0x24: b"\x13", 0x2A: b"\x01",
    0x74: b"\x04", 0x10: bytes([0, 3, 6, 9, 12]), 0x26: b"\x0a",
    0x28: b"\x14", 0x32: b"\x01", 0x36: b"\x01", 0x48: b"\x00",
    0x42: b"\x01", 0x44: b"\x02", 0x1A: b"\x01",
}
EXPECTED = {
    "power_on": True, "volume_db": -54.0, "muted": True, "input_index": 8,
    "bass_db": -10.0, "mid_high_db": 10.0, "balance_db": -0.5,
    "loudness": True, "wide_sound": 4, "eq_bands": [0, 3, 6, 9, 12],
    "highpass_hz": 10, "sub_crossover_hz": 20, "analog_gain": True,
    "channel": 1, "preset": 0, "display_content": 1, "display_light": 2, "auto_power": True,
}


def bulk(fields, padding=b""):
    body = b"".join(bytes([key, len(value)]) + value for key, value in fields.items()) + padding
    return bytes([0x86, len(body)]) + body


def test_individual_and_bulk_status_have_identical_validated_decoding(ha_runtime, caplog):
    import logging

    individual, combined = ha_runtime.make_device(connected=False), ha_runtime.make_device(connected=False)
    for subcode, value in FIELDS.items():
        individual._handle_indication(None, bytearray([subcode, len(value)]) + value)
    with caplog.at_level(logging.DEBUG, logger=ha_runtime.device_module.__name__):
        combined._handle_indication(None, bytearray(bulk(FIELDS, padding=b"\0" * 9)))
    assert asdict(individual.state) == asdict(combined.state)
    for attribute, value in EXPECTED.items():
        assert getattr(combined.state, attribute) == value
    # Actual padded owner capture, also logged in full.
    packet = "860c740100000000000000000000"
    with caplog.at_level(logging.DEBUG, logger=ha_runtime.device_module.__name__):
        combined._handle_indication(None, bytearray.fromhex(packet))
    assert combined.state.wide_sound == 0
    assert f"RX HEX {packet}" in caplog.text
    assert "subcode=0x74 value=00" in caplog.text
    invalid = {0x1E: b"\x02", 0x0A: b"\xff", 0x0E: b"\x09", 0x20: b"\x29",
               0x26: b"\x09", 0x28: b"\x13", 0x74: b"\x05", 0x36: b"\x02",
               0x42: b"\x02", 0x44: b"\x03", 0x48: b"\x04", 0x1A: b"\x02",
               0x10: bytes([13, 6, 6, 6, 6]), 0xFA: b"\x01", 0xE4: b"\x00"}
    before = asdict(combined.state)
    listener = Mock()
    combined.add_listener(listener)
    combined._handle_indication(None, bytearray(bulk(invalid)))
    for subcode, value in invalid.items():
        combined._handle_indication(None, bytearray([subcode, len(value)]) + value)
    assert asdict(combined.state) == before
    listener.assert_not_called()


@pytest.mark.parametrize("model", ["x2", "xs_7500"])
def test_no_assumed_initial_state_or_flat_eq(ha_runtime, model):
    speaker = ha_runtime.make_device(model, connected=False)
    for key, value in asdict(speaker.state).items():
        assert value == ([None] * 5 if key == "eq_bands" else False if key == "available" else None)
    speaker._handle_indication(None, bytearray.fromhex("10020006"))
    assert "eq_bands" in speaker.pending_status  # One legacy band cannot confirm all five.
    assert speaker.state.eq_bands == ([6, None, None, None, None] if model == "x2" else [None] * 5)
    speaker._handle_indication(None, bytearray.fromhex("10050606060606"))
    assert speaker.state.eq_bands == [6] * 5 and "eq_bands" not in speaker.pending_status


async def add_entities(ha_runtime, speaker):
    entry = SimpleNamespace(data={"address": "test"}, entry_id="same-entry", title="speaker")
    hass = SimpleNamespace(data={"nubert_ble": {entry.entry_id: speaker}})
    entities = []
    for platform in ("media_player", "number", "switch", "select"):
        await ha_runtime.load(platform).async_setup_entry(hass, entry, entities.extend)
    for entity in entities:
        entity.async_write_ha_state = Mock()
        await entity.async_added_to_hass()
        entity.async_write_ha_state.assert_called_once()  # Snapshot replay on registration.
    return entities


def test_early_and_later_packets_update_every_entity_and_remove_listeners(ha_runtime):
    async def run():
        speaker = ha_runtime.make_device(connected=False)
        speaker._handle_indication(None, bytearray(bulk(FIELDS)))
        speaker.state.available = True
        entities = await add_entities(ha_runtime, speaker)
        by_id = {entity._attr_unique_id: entity for entity in entities}
        assert by_id["test_media_player"].source == "Port (HDMI-ARC)"
        assert by_id["test_media_player"].state == "on"
        assert by_id["test_media_player"].sound_mode == "custom"
        assert by_id["test_preset"].current_option == "custom"
        assert by_id["test_bass"].native_value == -10
        assert by_id["test_loudness"].is_on is True
        assert by_id["test_channel"].current_option == "mono"
        assert by_id["test_display_content"].current_option == "logo"
        assert by_id["test_display_light"].current_option == "auto_off"
        assert by_id["test_auto_power"].is_on is True
        assert [by_id[f"test_eq_band_{i}"].native_value for i in range(5)] == [-6, -3, 0, 3, 6]
        speaker._handle_indication(None, bytearray(bulk({0x20:b"\x15", 0x2A:b"\x00", 0x74:b"\x02"})))
        assert by_id["test_bass"].native_value == 0.5
        assert by_id["test_loudness"].is_on is False
        assert by_id["test_wide_sound"].current_option == "2"  # Independent of loudness.
        for entity in entities:
            assert entity.async_write_ha_state.call_count == 2
            for remove in entity._remove_callbacks:
                remove()
        speaker._handle_indication(None, bytearray.fromhex("200114"))
        assert not speaker._listeners
        assert all(entity.async_write_ha_state.call_count == 2 for entity in entities)
    asyncio.run(run())


@pytest.mark.parametrize("action", ["reconnect", "reload"])
def test_start_reload_and_reconnect_read_fresh_state_without_restoring_ha_values(
    ha_runtime, proxy_client, monkeypatch, action
):
    async def run():
        module = ha_runtime.device_module
        integration = ha_runtime.load("integration")
        first, second = proxy_client(handle=12), proxy_client(handle=44)
        sessions = iter((first, second))
        primed = asyncio.Event()
        original_sleep = asyncio.sleep
        session_number = 0
        writes = []
        speakers = []

        async def fast_query_sleep(seconds):
            await original_sleep(0 if seconds == 0.3 else 0.001 if seconds == 5 else seconds)

        async def establish(*args):
            nonlocal session_number
            session_number += 1
            proxy = next(sessions)

            async def write(uuid, packet, **kwargs):
                writes.append(packet)
                # Only the existing automatic read queries may be sent.
                queries = module.PROFILES["xs_7500"].status_queries
                assert packet in queries
                fields = FIELDS if session_number == 1 else {0x1E:b"\x01", 0x20:b"\x18", 0x0A:b"\x32"}
                proxy.registrations[-1][1](proxy.char.handle, bytearray(bulk(fields)))
                if packet == queries[-1]:
                    primed.set()

            proxy.client.write_gatt_char = AsyncMock(side_effect=write)
            proxy.client.disconnect = AsyncMock(side_effect=proxy.backend._async_ble_device_disconnected)
            return proxy.client

        monkeypatch.setattr(module, "establish_connection", establish)
        monkeypatch.setattr(module.asyncio, "sleep", fast_query_sleep)
        monkeypatch.setattr(module.const, "RECONNECT_BACKOFF_SECONDS", (0,))
        ha_runtime.bluetooth.async_ble_device_from_address.return_value = SimpleNamespace(name="nubert X-BASE")

        async def forward(entry, platforms):
            speaker = hass.data["nubert_ble"][entry.entry_id]
            speakers.append(speaker)
            await asyncio.wait_for(primed.wait(), 1)
            await speaker._refresh_task

        hass = SimpleNamespace(data={}, config_entries=SimpleNamespace(
            async_forward_entry_setups=AsyncMock(side_effect=forward), async_unload_platforms=AsyncMock(return_value=True)))
        entry = SimpleNamespace(data={"address":"test", "model":"xs_7500"}, options={}, entry_id="same-entry", title="speaker")
        assert await integration.async_setup_entry(hass, entry)
        speaker = speakers[-1]
        entities = await add_entities(ha_runtime, speaker)
        assert speaker.state.bass_db == -10 and speaker.state.wide_sound == 4
        primed.clear()
        if action == "reload":
            assert await integration.async_unload_entry(hass, entry)
            assert speaker._refresh_task is None and not speaker.state.available
            assert await integration.async_setup_entry(hass, entry)
            speaker = speakers[-1]
            assert speaker is not speakers[0]
        else:
            first.backend._async_ble_device_disconnected()
            speaker._disconnected_callback(first.client)
            assert not speaker.state.available
            await asyncio.wait_for(primed.wait(), 1)
            await speaker._refresh_task
        assert speaker.state.available and speaker.state.power_on is False
        assert speaker.state.bass_db == 2 and speaker.state.volume_db == -50
        assert speaker.state.wide_sound is None and speaker.state.eq_bands == [None] * 5
        assert {"wide_sound", "eq_bands"} <= speaker.pending_status
        assert "volume_db" not in speaker.pending_status
        assert writes == list(speaker.profile.status_queries) * 2
        if action == "reconnect":
            assert all(entity.async_write_ha_state.call_count > 1 for entity in entities)
        assert await integration.async_unload_entry(hass, entry)
        assert speaker._refresh_task is None and speaker._client is None
    asyncio.run(run())


def test_confirmed_preset_refresh_coalesces_without_feedback_and_cleans_up(ha_runtime, monkeypatch):
    async def run():
        speaker = ha_runtime.make_device()
        entered, finish = asyncio.Event(), asyncio.Event()
        passes = []

        async def prime():
            passes.append(True)
            entered.set()
            await finish.wait()
            # A status response containing the active preset must not cause another pass.
            speaker._handle_indication(None, bytearray(bulk({0x48:b"\x02", 0x20:b"\x16"})))

        monkeypatch.setattr(speaker, "_prime_status", prime)
        speaker._handle_indication(None, bytearray(bulk(FIELDS)))
        speaker._handle_indication(None, bytearray.fromhex("200110"))
        snapshot = asdict(speaker.state)
        await speaker.async_write(0x0149, b"\x02")
        assert speaker._refresh_task is None  # Wait for the device's confirmation.
        speaker._handle_indication(None, bytearray.fromhex("480102"))
        first_task = speaker._refresh_task
        speaker._handle_indication(None, bytearray.fromhex("480102"))
        assert speaker._refresh_task is first_task and speaker.state.bass_db == -2
        assert asdict(speaker.state) == {**snapshot, "preset": 2}
        assert "bass_db" in speaker.pending_status
        speaker._handle_indication(None, bytearray.fromhex("200129"))
        assert "bass_db" in speaker.pending_status and speaker.state.bass_db == -2
        await entered.wait()
        manual = asyncio.create_task(speaker.async_refresh_status())
        finish.set()
        await manual
        assert len(passes) == 1 and speaker.state.bass_db == 1
        assert "bass_db" not in speaker.pending_status
        assert "mid_high_db" in speaker.pending_status and speaker.state.mid_high_db == 10
        # A later recall of the same slot from the remote is still an event.
        speaker._handle_indication(None, bytearray.fromhex("480102"))
        await speaker._refresh_task
        assert len(passes) == 2
        speaker._handle_indication(None, bytearray.fromhex("480100"))
        speaker._handle_indication(None, bytearray.fromhex("e40100"))
        assert speaker.state.preset == 0 and len(passes) == 2
        finish.clear()
        entered.clear()
        speaker._handle_indication(None, bytearray.fromhex("480101"))
        await entered.wait()
        pending = speaker._refresh_task
        speaker._client.disconnect = AsyncMock()
        await speaker._cleanup_connection()
        assert pending.cancelled() and speaker._refresh_task is None
    asyncio.run(run())


def test_recall_during_initial_queries_gets_one_trailing_pass(ha_runtime, monkeypatch):
    async def run():
        speaker = ha_runtime.make_device()
        passes = 0

        async def prime():
            nonlocal passes
            passes += 1
            if passes == 1:
                speaker._handle_indication(None, bytearray.fromhex("200114"))
                speaker._handle_indication(None, bytearray.fromhex("480101"))
                speaker._handle_indication(None, bytearray.fromhex("480101"))
            # Normal bulk replies with the current preset must not sustain a loop.
            speaker._handle_indication(None, bytearray(bulk({0x48:b"\x01"})))
            if passes == 2:
                speaker._handle_indication(None, bytearray.fromhex("200118"))

        monkeypatch.setattr(speaker, "_prime_status", prime)
        await speaker.async_refresh_status(delay=0)
        assert passes == 2 and speaker.state.bass_db == 2.0
    asyncio.run(run())


def test_refresh_button_coalesces_and_retains_confirmed_state(ha_runtime):
    async def run():
        speaker = ha_runtime.make_device()
        speaker._handle_indication(None, bytearray(bulk(FIELDS)))
        speaker.state.preset = 2
        speaker.state.available = True
        before = asdict(speaker.state)
        module = ha_runtime.load("button")
        button = module.NubertButton(speaker, SimpleNamespace(data={"address":"test"}),
                                    next(desc for desc in module.DESCRIPTIONS if desc.key == "refresh_status"))
        entered, finish = asyncio.Event(), asyncio.Event()
        reads = []

        async def prime():
            reads.append(True)
            entered.set()
            await finish.wait()
            speaker._handle_indication(None, bytearray(bulk({0x48:b"\x02", 0x20:b"\x16"})))

        speaker._prime_status = prime
        first = asyncio.create_task(button.async_press())
        await entered.wait()
        second = asyncio.create_task(button.async_press())
        await asyncio.sleep(0)
        assert asdict(speaker.state) == before
        assert {"bass_db", "eq_bands"} <= speaker.pending_status
        finish.set()
        await asyncio.gather(first, second)
        assert reads == [True] and speaker.state.bass_db == 1
        assert speaker.state.eq_bands == before["eq_bands"]
        assert "eq_bands" in speaker.pending_status and "bass_db" not in speaker.pending_status
        # A late reply after completion with the same active preset is no new recall.
        speaker._handle_indication(None, bytearray(bulk({0x48:b"\x02"})))
        assert speaker.state.bass_db == 1 and len(reads) == 1
        assert speaker.state.available and speaker.state.display_light == 2
        speaker._client.write_gatt_char.assert_not_awaited()
        confirmed = asdict(speaker.state)
        speaker._prime_status = AsyncMock(side_effect=ConnectionError("offline"))
        with pytest.raises(ConnectionError):
            await button.async_press()
        assert asdict(speaker.state) == confirmed
        assert speaker.pending_status == set(speaker.profile.status_attributes)
        speaker._disconnected_callback(speaker._client)
        assert not speaker.state.available and speaker.state.bass_db == 1
    asyncio.run(run())

"""Setup, unloading, and what happens when the UPS or a reading goes missing."""

import asyncio
import logging

import pytest
from homeassistant.config_entries import ConfigEntryState

from custom_components.panamax_mb1500 import client as client_module

from .common import add_entry, setup

P = "panamax_mb1500"


def states(hass):
    return {
        s.entity_id: s.state
        for s in hass.states.async_all()
        if s.entity_id.partition(".")[2].startswith(P)
    }


async def refresh(hass, entry):
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()


async def test_unload_and_reload(hass, ups):
    entry = await setup(hass, ups)
    await ups.wait_for_connections(1)

    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    await ups.wait_for_connections(1)
    assert states(hass)[f"sensor.{P}_power"] == "72"

    assert await hass.config_entries.async_unload(entry.entry_id)
    assert entry.state is ConfigEntryState.NOT_LOADED
    await ups.wait_for_connections(0)


async def test_unload_during_update(hass, ups):
    """An update that is still running must not connect again."""
    entry = await setup(hass, ups)
    client = entry.runtime_data.client
    ups.answers = False
    asked = len(ups.received)
    update = hass.async_create_task(entry.runtime_data.async_refresh())
    while len(ups.received) == asked:
        await asyncio.sleep(0.01)

    assert await hass.config_entries.async_unload(entry.entry_id)
    await update
    await ups.wait_for_connections(0)
    assert not client.connected


async def test_setup_retries(hass, ups):
    """A UPS that is silent at startup is tried again, without a leftover connection."""
    ups.answers = False
    entry = add_entry(hass, ups)
    assert not await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_RETRY
    await ups.wait_for_connections(0)

    ups.answers = True
    assert await hass.config_entries.async_reload(entry.entry_id)
    assert entry.state is ConfigEntryState.LOADED


async def test_outage_is_logged_once(hass, ups, caplog):
    entry = await setup(hass, ups)
    caplog.set_level(logging.INFO)
    caplog.clear()

    ups.answers = False
    for _ in range(3):
        await refresh(hass, entry)
    assert set(states(hass).values()) == {"unavailable"}

    ups.answers = True
    for _ in range(3):
        await refresh(hass, entry)
    assert "unavailable" not in states(hass).values()
    assert states(hass)[f"sensor.{P}_power"] == "72"

    ours = [r for r in caplog.records if P in r.name]
    assert [(r.levelno, r.getMessage()) for r in ours] == [
        (
            logging.INFO,
            "Panamax MB1500 is unavailable: connected, but the UPS did not answer",
        ),
        (logging.INFO, "Fetching Panamax MB1500 data recovered"),
    ]


async def test_connection_lost_and_back(hass, ups):
    """A dropped connection is repaired without the entities noticing."""
    entry = await setup(hass, ups)
    ups.hang_up()
    await refresh(hass, entry)
    assert "unavailable" not in states(hass).values()
    await ups.wait_for_connections(1)


async def test_one_reading_missing_from_the_start(hass, ups):
    """Only that entity is affected, and it is unknown rather than unavailable."""
    ups.special = {"?BATTERYSTAT": [], "?LIST_CONFIG": []}
    entry = await setup(hass, ups)
    got = states(hass)
    assert got.pop(f"sensor.{P}_battery") == "unknown"
    settings = [e for e in got if e.startswith(("number.", "select.", "switch."))]
    assert len(settings) == 7
    assert {got.pop(e) for e in settings} == {"unknown"}
    assert not {"unknown", "unavailable"} & set(got.values())

    # The next update asks again, also for the settings.
    ups.special = {}
    await refresh(hass, entry)
    assert states(hass)[f"sensor.{P}_battery"] == "100"
    assert states(hass)[f"switch.{P}_buzzer"] == "on"


async def test_reading_goes_stale(hass, ups):
    """One lost reply keeps the last value, but an old value is not kept forever."""
    entry = await setup(hass, ups)
    ups.special = {"?POWERSTAT": []}
    await refresh(hass, entry)
    assert states(hass)[f"sensor.{P}_power_status"] == "normal"

    entry.runtime_data.client.updated["PWR"] -= 1000
    await refresh(hass, entry)
    got = states(hass)
    assert got[f"sensor.{P}_power_status"] == "unknown"
    assert got[f"binary_sensor.{P}_on_battery"] == "unknown"
    assert got[f"sensor.{P}_power"] == "72"


@pytest.mark.parametrize(
    ("query", "lines", "entity"),
    [
        ("?LOADSTAT", ["LOAD=---"], "load"),
        ("?POWERSTAT", ["PWR=SOMETHING NEW"], "power_status"),
    ],
)
async def test_unexpected_value_is_unknown(hass, ups, query, lines, entity):
    ups.special = {query: lines}
    await setup(hass, ups)
    assert states(hass)[f"sensor.{P}_{entity}"] == "unknown"


async def test_unreachable_is_reported_quickly(hass, ups, monkeypatch):
    """A connection attempt that hangs is given up."""

    async def hang(*args):
        await asyncio.sleep(60)

    monkeypatch.setattr(client_module, "CONNECT_TIMEOUT", 0.05)
    monkeypatch.setattr(client_module.asyncio, "open_connection", hang)
    entry = add_entry(hass, ups)
    async with asyncio.timeout(3):
        assert not await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.SETUP_RETRY

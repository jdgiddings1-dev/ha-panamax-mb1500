"""Settings: battery cutoffs, voltage regulation, the display, and power cycle time."""

import pytest
from homeassistant.core import State
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant.common import mock_restore_cache_with_extra_data

from .common import setup

P = "panamax_mb1500"
CUTOFF_3 = f"number.{P}_bank_3_battery_cutoff"
CUTOFF_4 = f"number.{P}_bank_4_battery_cutoff"
BRIGHTNESS = f"number.{P}_display_brightness"
CYCLE = [("number", "cycle_time", "time"), ("button", "cycle_bank_4", "cycle_4")]


def state(hass, entity):
    return hass.states.get(entity).state


async def set_number(hass, entity, value):
    await hass.services.async_call(
        "number", "set_value", {"entity_id": entity, "value": value}, blocking=True
    )


async def choose(hass, entity, option):
    await hass.services.async_call(
        "select",
        "select_option",
        {"entity_id": entity, "option": option},
        blocking=True,
    )


def commands(ups):
    return [m for m in ups.received if not m.startswith("?")]


async def test_settings_are_read(hass, ups):
    await setup(hass, ups)
    assert state(hass, CUTOFF_3) == "100"
    assert state(hass, CUTOFF_4) == "40"
    assert state(hass, BRIGHTNESS) == "100"
    assert state(hass, f"select.{P}_voltage_regulation") == "standard"
    assert state(hass, f"select.{P}_display_scrolling") == "off"
    assert state(hass, f"select.{P}_display_sleep") == "off"
    assert commands(ups) == []


async def test_settings_do_not_go_stale(hass, ups):
    """They are not read on every update, so their age says nothing."""
    entry = await setup(hass, ups)
    for key in ups.config:
        entry.runtime_data.client.updated[key] -= 1000
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert state(hass, CUTOFF_4) == "40"
    assert state(hass, f"select.{P}_voltage_regulation") == "standard"


@pytest.mark.parametrize(
    ("entity", "value", "sent", "shown"),
    [
        (CUTOFF_3, 50, "!SET_BATTHRESH 3 50", "50"),
        (CUTOFF_4, 100, "!SET_BATTHRESH 4 100", "100"),
        (CUTOFF_4, 45, "!SET_BATTHRESH 4 50", "50"),
        (BRIGHTNESS, 25, "!SET_BRIGHT 025", "25"),
        (BRIGHTNESS, 60, "!SET_BRIGHT 075", "75"),
    ],
)
async def test_numbers(hass, ups, entity, value, sent, shown):
    await setup(hass, ups)
    await set_number(hass, entity, value)
    assert commands(ups) == [sent]
    assert state(hass, entity) == shown


@pytest.mark.parametrize(
    ("name", "option", "sent"),
    [
        ("voltage_regulation", "off", "!SET_AVR OFF"),
        ("voltage_regulation", "sensitive", "!SET_AVR SENSITIVE"),
        ("display_scrolling", "5_seconds", "!SET_SCROLLMODE 5SEC"),
        ("display_scrolling", "10_seconds", "!SET_SCROLLMODE 10SEC"),
        ("display_sleep", "30_seconds", "!SET_SLEEPMODE 30SEC"),
        ("display_sleep", "60_seconds", "!SET_SLEEPMODE 60SEC"),
    ],
)
async def test_selects(hass, ups, name, option, sent):
    await setup(hass, ups)
    await choose(hass, f"select.{P}_{name}", option)
    assert commands(ups) == [sent]
    assert state(hass, f"select.{P}_{name}") == option


async def test_unknown_option_is_unknown(hass, ups):
    ups.config["AVR"] = "SOMETHING NEW"
    await setup(hass, ups)
    assert state(hass, f"select.{P}_voltage_regulation") == "unknown"


async def test_ignored_setting_raises(hass, ups):
    await setup(hass, ups)
    ups.obey = False
    with pytest.raises(HomeAssistantError, match="BRIGHTNESS is '100'"):
        await set_number(hass, BRIGHTNESS, 50)
    with pytest.raises(HomeAssistantError, match="AVR is 'STANDARD'"):
        await choose(hass, f"select.{P}_voltage_regulation", "off")
    assert state(hass, BRIGHTNESS) == "100"


async def test_cutoff_never_raised_above_battery(hass, ups):
    """That could turn the bank off at once."""
    ups.battery = 60
    await setup(hass, ups)
    with pytest.raises(ServiceValidationError, match="70% could turn bank 4 off"):
        await set_number(hass, CUTOFF_4, 70)
    # 61 is rounded up to 70 by the UPS, so it is just as unsafe.
    with pytest.raises(ServiceValidationError, match="battery level is 60%"):
        await set_number(hass, CUTOFF_4, 61)
    assert commands(ups) == []

    await set_number(hass, CUTOFF_4, 60)
    # Lowering is always safe, also while still above the battery level.
    await set_number(hass, CUTOFF_3, 80)
    assert commands(ups) == ["!SET_BATTHRESH 4 60", "!SET_BATTHRESH 3 80"]


@pytest.mark.parametrize("missing", ["?BATTERYSTAT", "?LIST_CONFIG"])
async def test_cutoff_needs_to_know_the_situation(hass, ups, missing):
    """Without the battery level or the present cutoff, nothing risky is sent."""
    ups.battery = 60
    ups.special = {missing: []}
    await setup(hass, ups)
    with pytest.raises(ServiceValidationError):
        await set_number(hass, CUTOFF_4, 100)
    assert commands(ups) == []


async def test_changing_every_setting_leaves_the_outlets_alone(hass, ups):
    await setup(hass, ups, CYCLE)
    for entity in (CUTOFF_3, CUTOFF_4):
        for value in (20, 100):
            await set_number(hass, entity, value)
    await set_number(hass, BRIGHTNESS, 25)
    await set_number(hass, "number.time", 30)
    for name in ("voltage_regulation", "display_scrolling", "display_sleep"):
        entity = f"select.{P}_{name}"
        for option in hass.states.get(entity).attributes["options"]:
            await choose(hass, entity, option)

    assert len(commands(ups)) == 14
    assert all(m.startswith("!SET_") for m in commands(ups))
    assert set(ups.banks.values()) == {"ON"}


async def test_power_cycle_time(hass, ups):
    await setup(hass, ups, CYCLE)
    assert state(hass, "number.time") == "10"
    await set_number(hass, "number.time", 45)
    assert state(hass, "number.time") == "45"
    assert commands(ups) == []
    await hass.services.async_call(
        "button", "press", {"entity_id": "button.cycle_4"}, blocking=True
    )
    assert commands(ups) == ["#CYCLE 4:45"]


@pytest.mark.parametrize("value", [4, 3601])
async def test_power_cycle_time_limits(hass, ups, value):
    await setup(hass, ups, CYCLE)
    with pytest.raises(ServiceValidationError):
        await set_number(hass, "number.time", value)
    assert state(hass, "number.time") == "10"


async def test_power_cycle_time_survives_a_restart(hass, ups):
    mock_restore_cache_with_extra_data(
        hass,
        [
            (
                State("number.time", "90"),
                {
                    "native_max_value": 3600,
                    "native_min_value": 5,
                    "native_step": 1,
                    "native_unit_of_measurement": "s",
                    "native_value": 90,
                },
            )
        ],
    )
    entry = await setup(hass, ups, CYCLE)
    assert state(hass, "number.time") == "90"
    assert entry.runtime_data.cycle_delay == 90


async def test_risky_entities_are_disabled_by_default(hass, ups):
    entry = await setup(hass, ups)
    off = {
        e.unique_id.partition("_")[2]
        for e in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
        if e.disabled_by
    }
    assert off == {
        "cycle_time",
        *(f"BANK{n}" for n in range(1, 5)),
        *(f"cycle_bank_{n}" for n in range(1, 5)),
    }


async def test_change_made_on_the_ups_is_picked_up(hass, ups):
    """Settings are read again on every second update, 30 seconds apart."""
    entry = await setup(hass, ups)
    coordinator = entry.runtime_data
    ups.config |= {"BRIGHTNESS": "050", "BTHRESH3": "060", "SLEEP_MODE": "30SEC"}
    ups.received.clear()

    async def update_30_seconds_later():
        coordinator._config_read -= 30
        await coordinator.async_refresh()
        await hass.async_block_till_done()

    await update_30_seconds_later()
    assert "?LIST_CONFIG" not in ups.received
    assert state(hass, BRIGHTNESS) == "100"

    await update_30_seconds_later()
    assert ups.received.count("?LIST_CONFIG") == 1
    assert state(hass, BRIGHTNESS) == "50"
    assert state(hass, CUTOFF_3) == "60"
    assert state(hass, f"select.{P}_display_sleep") == "30_seconds"
    assert commands(ups) == []

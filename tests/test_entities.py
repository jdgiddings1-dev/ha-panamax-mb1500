"""Entities and controls."""

import pytest
from homeassistant.exceptions import HomeAssistantError

from .common import setup


async def test_entities(hass, ups):
    entry = await setup(hass, ups)
    got = {s.entity_id: s.state for s in hass.states.async_all()}
    p = "panamax_mb1500"
    assert got[f"sensor.{p}_power"] == "72"
    assert got[f"sensor.{p}_battery"] == "100"
    assert got[f"sensor.{p}_load"] == "7"
    assert got[f"sensor.{p}_output_current"] == "0.6"
    assert got[f"sensor.{p}_power_status"] == "normal"
    assert got[f"binary_sensor.{p}_on_battery"] == "off"
    assert got[f"binary_sensor.{p}_low_battery"] == "off"
    assert got[f"binary_sensor.{p}_bank_3"] == "on"
    assert got[f"switch.{p}_buzzer"] == "on"
    assert not [
        e for e in got if "switch" in e and "bank" in e or e.startswith("button")
    ]
    assert "unknown" not in got.values() and "unavailable" not in got.values()
    assert not [m for m in ups.received if not m.startswith("?")]
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_outage(hass, ups):
    entry = await setup(hass, ups)
    client = entry.runtime_data.client
    ups.pwr = "LOST POWER"
    ups.push("PWR = LOST POWER", "LOWBAT")
    while "LOWBAT" not in client.values:
        client._news.clear()
        await client._news.wait()
    await hass.async_block_till_done()
    assert hass.states.get("binary_sensor.panamax_mb1500_on_battery").state == "on"
    assert hass.states.get("binary_sensor.panamax_mb1500_low_battery").state == "on"
    assert hass.states.get("sensor.panamax_mb1500_power_status").state == "lost_power"
    ups.pwr = "NORMAL"
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get("binary_sensor.panamax_mb1500_low_battery").state == "off"
    await hass.config_entries.async_unload(entry.entry_id)


async def test_controls(hass, ups):
    entry = await setup(
        hass, ups, [("switch", "BANK4", "b4"), ("button", "cycle_bank_4", "c4")]
    )

    async def call(domain, service, entity):
        await hass.services.async_call(
            domain, service, {"entity_id": entity}, blocking=True
        )

    await call("switch", "turn_off", "switch.b4")
    assert ups.banks[4] == "OFF" and hass.states.get("switch.b4").state == "off"
    await call("switch", "turn_on", "switch.b4")
    assert ups.banks[4] == "ON" and hass.states.get("switch.b4").state == "on"
    await call("switch", "turn_off", "switch.panamax_mb1500_buzzer")
    assert hass.states.get("switch.panamax_mb1500_buzzer").state == "off"
    await call("button", "press", "button.c4")
    assert "#CYCLE 4:10" in ups.received
    assert hass.states.get("switch.b4").state == "off"
    ups.obey = False
    with pytest.raises(HomeAssistantError, match="BANK4 is 'OFF'"):
        await call("switch", "turn_on", "switch.b4")
    assert hass.states.get("switch.b4").state == "off"
    await hass.config_entries.async_unload(entry.entry_id)


async def test_buzzer_on(hass, ups):
    ups.config["BUZZER"] = "OFF"
    await setup(hass, ups)
    assert hass.states.get("switch.panamax_mb1500_buzzer").state == "off"
    await hass.services.async_call(
        "switch",
        "turn_on",
        {"entity_id": "switch.panamax_mb1500_buzzer"},
        blocking=True,
    )
    assert ups.config["BUZZER"] == "ON"
    assert hass.states.get("switch.panamax_mb1500_buzzer").state == "on"


@pytest.mark.parametrize(
    ("platform", "key", "service"),
    [("switch", "BANK1", "turn_on"), ("button", "cycle_bank_1", "press")],
)
async def test_control_fails_when_ups_is_gone(hass, ups, platform, key, service):
    """The user sees an error, and nothing is sent later."""
    await setup(hass, ups, [(platform, key, "it")])
    await ups.stop()
    with pytest.raises(HomeAssistantError, match="Panamax MB1500: "):
        await hass.services.async_call(
            platform, service, {"entity_id": f"{platform}.it"}, blocking=True
        )

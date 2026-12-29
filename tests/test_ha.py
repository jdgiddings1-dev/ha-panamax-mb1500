from unittest.mock import patch

import pytest
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

DOMAIN = "panamax_mb1500"
INFO = {"serial": "123-4", "card_version": "V1", "ups_version": "AO13A5"}
CARD = f"custom_components.{DOMAIN}.config_flow.async_read_card_info"


def add_entry(hass, ups, **kw):
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Panamax MB1500",
        unique_id="123-4",
        data={"host": "127.0.0.1", "port": ups.port, "ups_version": "AO13A5"},
        **kw,
    )
    entry.add_to_hass(hass)
    return entry


async def setup(hass, ups, enable=()):
    entry = add_entry(hass, ups)
    reg = er.async_get(hass)
    for platform, key, oid in enable:
        reg.async_get_or_create(
            platform,
            DOMAIN,
            f"123-4_{key}",
            suggested_object_id=oid,
            config_entry=entry,
        )
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def test_flow(hass, ups):
    with patch(CARD, side_effect=lambda *a: dict(INFO)):
        flow = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": "user"}
        )
        assert flow["type"] == "form"
        data = {"host": "127.0.0.1", "port": ups.port}
        done = await hass.config_entries.flow.async_configure(flow["flow_id"], data)
        assert done["type"] == "create_entry" and done["result"].unique_id == "123-4"
        await hass.async_block_till_done()
        again = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": "user"}, data=data
        )
        assert again["reason"] == "already_configured"
        entry = done["result"]
        rec = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": "reconfigure", "entry_id": entry.entry_id}
        )
        rec = await hass.config_entries.flow.async_configure(rec["flow_id"], data)
        assert rec["reason"] == "reconfigure_successful"
        await hass.async_block_till_done()
        assert await hass.config_entries.async_unload(entry.entry_id)


async def test_flow_errors(hass, ups):
    flow = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}, data={"host": "127.0.0.1", "port": 1}
    )
    assert flow["errors"] == {"base": "cannot_connect"}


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
    ups.obey = False
    with pytest.raises(HomeAssistantError):
        await call("switch", "turn_off", "switch.b4")
    assert "#CYCLE 4:10" in ups.received
    await hass.config_entries.async_unload(entry.entry_id)


async def test_ups_gone_and_back(hass, ups):
    entry = await setup(hass, ups)
    real, ups.reply = ups.reply, lambda m: None
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get("sensor.panamax_mb1500_power").state == "unavailable"
    ups.reply = real
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get("sensor.panamax_mb1500_power").state == "72"
    await hass.config_entries.async_unload(entry.entry_id)

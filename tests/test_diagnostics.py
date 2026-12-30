"""Diagnostics show how the UPS answers, and nothing private."""

import json

from homeassistant.helpers import device_registry as dr

from custom_components.panamax_mb1500.diagnostics import (
    async_get_config_entry_diagnostics,
)

from .common import setup


async def test_diagnostics(hass, ups):
    entry = await setup(hass, ups)
    result = await async_get_config_entry_diagnostics(hass, entry)

    assert result["entry"] == {
        "host": "**REDACTED**",
        "port": ups.port,
        "ups_version": "AO13A5",
        "mac": "**REDACTED**",
    }
    assert result["last_update_success"] is True
    assert result["last_error"] is None
    assert result["connected"] is True
    assert result["power_cycle_time"] == 10
    assert result["values"]["WATTS"] == {"value": "0072", "seconds_old": 0}
    messages = [line.partition(" ")[2] for line in result["traffic"]]
    assert messages[:2] == ["> ?POWERSTAT", "< $PWR=NORMAL"]
    assert "> ?LIST_CONFIG" in messages


async def test_nothing_private(hass, ups):
    """Also not in the error text after the connection was lost."""
    entry = await setup(hass, ups)
    await ups.stop()
    await entry.runtime_data.async_refresh()

    result = await async_get_config_entry_diagnostics(hass, entry)
    assert result["last_update_success"] is False
    assert result["last_error"].startswith("cannot connect to **REDACTED**")
    text = json.dumps(result)
    for private in ("127.0.0.1", "00:00:5e:00:53:01", entry.unique_id):
        assert private not in text


async def test_traffic_is_limited(hass, ups):
    entry = await setup(hass, ups)
    for _ in range(20):
        await entry.runtime_data.async_refresh()
    result = await async_get_config_entry_diagnostics(hass, entry)
    assert len(result["traffic"]) == 200


async def test_device(hass, ups):
    entry = await setup(hass, ups)
    (device,) = dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
    assert device.connections == {(dr.CONNECTION_NETWORK_MAC, "00:00:5e:00:53:01")}
    assert device.serial_number == "123-4"
    assert (device.manufacturer, device.model) == ("Panamax", "MB1500")

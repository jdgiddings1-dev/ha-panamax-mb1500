"""Helpers shared by the tests."""

from homeassistant.helpers import entity_registry as er
from pytest_homeassistant.common import MockConfigEntry

DOMAIN = "panamax_mb1500"


def add_entry(hass, ups, **kw):
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Panamax MB1500",
        unique_id="123-4",
        data={
            "host": "127.0.0.1",
            "port": ups.port,
            "ups_version": "AO13A5",
            "mac": "00:00:5e:00:53:01",
        },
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

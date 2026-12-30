"""Panamax MB1500 UPS over its BlueBOLT-CV1 network card."""

from __future__ import annotations

from homeassistant.const import CONF_MAC, Platform
from homeassistant.core import HomeAssistant

from .coordinator import PanamaxConfigEntry, PanamaxCoordinator

PLATFORMS = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.NUMBER,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.SWITCH,
]


async def async_setup_entry(hass: HomeAssistant, entry: PanamaxConfigEntry) -> bool:
    coordinator = PanamaxCoordinator(hass, entry)
    # Also runs when the setup below fails.
    entry.async_on_unload(coordinator.client.close)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    if CONF_MAC not in entry.data:
        entry.async_create_background_task(
            hass, coordinator.async_complete_entry(), "panamax_mb1500 MAC address"
        )
    return True


async def async_unload_entry(hass: HomeAssistant, entry: PanamaxConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)

"""Diagnostics to attach to a bug report, without anything private."""

from __future__ import annotations

import time
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_HOST, CONF_MAC
from homeassistant.core import HomeAssistant

from .coordinator import PanamaxConfigEntry

TO_REDACT = {CONF_HOST, CONF_MAC}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: PanamaxConfigEntry
) -> dict[str, Any]:
    """Return what is needed to see how the UPS answers."""
    coordinator = entry.runtime_data
    client = coordinator.client
    now = time.monotonic()
    error = coordinator.last_exception
    return {
        "entry": async_redact_data(entry.data, TO_REDACT),
        "last_update_success": coordinator.last_update_success,
        # An error text can contain the address.
        "last_error": str(error).replace(client.host, "**REDACTED**")
        if error
        else None,
        "connected": client.connected,
        "power_cycle_time": coordinator.cycle_delay,
        "values": {
            key: {"value": value, "seconds_old": round(now - client.updated[key])}
            for key, value in sorted(client.values.items())
        },
        "traffic": [f"{sent_at - now:.2f}s {line}" for sent_at, line in client.traffic],
    }

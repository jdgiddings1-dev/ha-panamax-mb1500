"""Polls the UPS and passes on anything it reports by itself."""

from __future__ import annotations

import logging
import re
import time
from datetime import timedelta

import aiohttp
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import (
    DataUpdateCoordinator,
    UpdateFailedUnreachable,
)

from .client import SETTINGS, PanamaxClient, PanamaxError
from .const import CUTOFF_BANKS, CYCLE_DELAY, SCAN_INTERVAL, STALE_AFTER

_LOGGER = logging.getLogger(__name__)
# Settings rarely change, so every second update is enough: about once a minute.
CONFIG_EVERY = timedelta(seconds=50).total_seconds()
# Reported only when they change, or not on every update, so never "stale".
UNPOLLED = {
    *SETTINGS,
    *(f"BTHRESH{bank}" for bank in CUTOFF_BANKS),
    "LOWBAT",
    "TIME",
    "BATTSTATE",
    "AVRSTATE",
}

type PanamaxConfigEntry = ConfigEntry[PanamaxCoordinator]


async def async_read_card_info(hass: HomeAssistant, host: str) -> dict[str, str]:
    """Read the serial number and versions from the card's home page."""
    session = async_get_clientsession(hass)
    async with session.get(
        f"http://{host}/", timeout=aiohttp.ClientTimeout(total=10)
    ) as response:
        page = await response.text(errors="replace")
    found = dict(
        re.findall(
            r"<th[^>]*>([^<:]+):</th>\s*<th[^>]*><input[^>]*value=\"([^\"]*)\"", page
        )
    )
    return {
        "serial": found.get("Serial number", ""),
        "card_version": found.get("IP Card Software Version", ""),
        "ups_version": found.get("MB1500 Software Version", ""),
    }


class PanamaxCoordinator(DataUpdateCoordinator[dict[str, str]]):
    """Holds the current values, without the ones that went stale."""

    config_entry: PanamaxConfigEntry

    def __init__(self, hass: HomeAssistant, entry: PanamaxConfigEntry) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=entry.title,
            update_interval=SCAN_INTERVAL,
        )
        self.client = PanamaxClient(
            entry.data[CONF_HOST], entry.data[CONF_PORT], self._on_push
        )
        self.cycle_delay = CYCLE_DELAY
        self._config_read = float("-inf")

    def current(self) -> dict[str, str]:
        now = time.monotonic()
        return {
            key: value
            for key, value in self.client.values.items()
            if key in UNPOLLED or now - self.client.updated[key] < STALE_AFTER
        }

    @callback
    def _on_push(self, key: str, value: str) -> None:
        # Power and outlet changes show at once instead of after the whole poll.
        if self.data is not None and (
            key.startswith("BANK") or key in {"PWR", "LOWBAT"}
        ):
            self.data = self.current()
            self.async_update_listeners()

    async def _async_update_data(self) -> dict[str, str]:
        try:
            await self.client.update()
            if (
                time.monotonic() - self._config_read > CONFIG_EVERY
                and await self.client.update_config()
            ):
                self._config_read = time.monotonic()
        except PanamaxError as err:
            raise UpdateFailedUnreachable(str(err)) from err
        return self.current()

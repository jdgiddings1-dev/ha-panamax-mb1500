"""Polls the UPS and passes on anything it reports by itself."""

from __future__ import annotations

import logging
import re
import time
from datetime import timedelta

import aiohttp
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_MAC, CONF_PORT
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.device_registry import (
    CONNECTION_NETWORK_MAC,
    DeviceInfo,
    format_mac,
)
from homeassistant.helpers.update_coordinator import (
    DataUpdateCoordinator,
    UpdateFailedUnreachable,
)

from .client import SETTINGS, PanamaxClient, PanamaxError
from .const import CUTOFF_BANKS, CYCLE_DELAY, DOMAIN, SCAN_INTERVAL, STALE_AFTER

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
    """Read the serial number, versions and MAC address from the card's web pages."""
    page = await _async_read_page(hass, host, "")
    found = dict(
        re.findall(
            r"<th[^>]*>([^<:]+):</th>\s*<th[^>]*><input[^>]*value=\"([^\"]*)\"", page
        )
    )
    info = {
        "serial": found.get("Serial number", ""),
        "card_version": found.get("IP Card Software Version", ""),
        "ups_version": found.get("MB1500 Software Version", ""),
    }
    if info["serial"]:
        try:
            page = await _async_read_page(hass, host, "1Lan.htm")
        except (aiohttp.ClientError, TimeoutError) as err:
            _LOGGER.debug("No MAC address: %r", err)
        else:
            if mac := re.search(
                r'value="((?:[0-9a-f]{2}-){5}[0-9a-f]{2})"', page, re.IGNORECASE
            ):
                info[CONF_MAC] = format_mac(mac[1])
    return info


async def _async_read_page(hass: HomeAssistant, host: str, page: str) -> str:
    session = async_get_clientsession(hass)
    async with session.get(
        f"http://{host}/{page}", timeout=aiohttp.ClientTimeout(total=10)
    ) as response:
        return await response.text(errors="replace")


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

    @property
    def device_info(self) -> DeviceInfo:
        entry = self.config_entry
        serial = entry.unique_id or entry.entry_id
        info = DeviceInfo(
            identifiers={(DOMAIN, serial)},
            manufacturer="Panamax",
            model="MB1500",
            name=entry.title,
            serial_number=entry.unique_id,
            sw_version=entry.data.get("ups_version") or None,
            hw_version=entry.data.get("card_version") or None,
            configuration_url=f"http://{self.client.host}/",
        )
        if mac := entry.data.get(CONF_MAC):
            info.connections = {(CONNECTION_NETWORK_MAC, mac)}
        return info

    async def async_complete_entry(self) -> None:
        """Look up the MAC address for an entry made before it was saved."""
        try:
            info = await async_read_card_info(self.hass, self.client.host)
        except (aiohttp.ClientError, TimeoutError) as err:
            _LOGGER.debug("Card page failed: %r", err)
            return
        # Another UPS may answer at this address by now.
        if CONF_MAC not in info or info.pop("serial") != self.config_entry.unique_id:
            return
        self.hass.config_entries.async_update_entry(
            self.config_entry, data={**self.config_entry.data, **info}
        )
        dr.async_get(self.hass).async_get_or_create(
            config_entry_id=self.config_entry.entry_id, **self.device_info.as_dict()
        )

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

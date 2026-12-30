"""Config flow: finds the UPS or asks for its address, and checks that it answers."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

import aiohttp
import voluptuous as vol
from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_HOST, CONF_MAC, CONF_PORT
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.device_registry import format_mac
from homeassistant.helpers.service_info.dhcp import DhcpServiceInfo
from homeassistant.util.network import is_ip_address

from .client import DEFAULT_PORT, STATUS_QUERIES, PanamaxClient, PanamaxError
from .const import DOMAIN
from .coordinator import async_read_card_info

_LOGGER = logging.getLogger(__name__)
# A card that starts up asks for an address before its web page works, and Home
# Assistant reports an address only once. So try for a minute, with these pauses.
DISCOVERY_PAUSES = (0, 5, 10, 20, 25)


class PanamaxConfigFlow(ConfigFlow, domain=DOMAIN):
    """Add the UPS, or change its address."""

    _host: str

    async def _async_check(
        self, user_input: dict[str, Any]
    ) -> tuple[dict[str, str], dict[str, str]]:
        """Return the card's details and any form errors."""
        client = PanamaxClient(user_input[CONF_HOST], user_input[CONF_PORT])
        try:
            if not await client.query("?POWERSTAT", STATUS_QUERIES["?POWERSTAT"]):
                return {}, {"base": "no_answer"}
        except PanamaxError as err:
            _LOGGER.debug("Check failed: %s", err)
            return {}, {"base": "cannot_connect"}
        finally:
            await client.close()
        try:
            info = await async_read_card_info(self.hass, user_input[CONF_HOST])
        except (aiohttp.ClientError, TimeoutError) as err:
            _LOGGER.debug("Card page failed: %r", err)
            return {}, {"base": "cannot_connect"}
        return (info, {}) if info["serial"] else ({}, {"base": "no_serial"})

    async def _async_form(
        self, step_id: str, user_input: dict[str, Any] | None, defaults: dict[str, Any]
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            info, errors = await self._async_check(user_input)
            if not errors:
                # Adding it by hand also works while it is shown as discovered.
                await self.async_set_unique_id(
                    info.pop("serial"), raise_on_progress=False
                )
                if step_id == "reconfigure":
                    self._abort_if_unique_id_mismatch(reason="wrong_device")
                    return self.async_update_reload_and_abort(
                        self._get_reconfigure_entry(),
                        data_updates={**user_input, **info},
                    )
                self._abort_if_unique_id_configured(updates=user_input)
                return self.async_create_entry(
                    title="Panamax MB1500", data={**user_input, **info}
                )
        if step_id == "discovery_confirm":
            self._set_confirm_only()
            return self.async_show_form(
                step_id=step_id,
                description_placeholders={"host": self._host},
                errors=errors,
            )
        shown = user_input or defaults
        return self.async_show_form(
            step_id=step_id,
            data_schema=vol.Schema(
                {
                    vol.Required(
                        CONF_HOST, default=shown.get(CONF_HOST, vol.UNDEFINED)
                    ): str,
                    vol.Required(
                        CONF_PORT, default=shown.get(CONF_PORT, DEFAULT_PORT)
                    ): cv.port,
                }
            ),
            errors=errors,
        )

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        return await self._async_form("user", user_input, {})

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        return await self._async_form(
            "reconfigure", user_input, dict(self._get_reconfigure_entry().data)
        )

    async def async_step_dhcp(
        self, discovery_info: DhcpServiceInfo
    ) -> ConfigFlowResult:
        """Offer a new UPS, or follow a known one to its new address."""
        self._host = discovery_info.ip
        mac = format_mac(discovery_info.macaddress)
        for entry in self._async_current_entries(include_ignore=False):
            if (entry.data.get(CONF_MAC), entry.data[CONF_HOST]) == (mac, self._host):
                await self.async_set_unique_id(entry.unique_id)
                self._abort_if_unique_id_configured()

        for pause in DISCOVERY_PAUSES:
            await asyncio.sleep(pause)
            try:
                info = await async_read_card_info(self.hass, self._host)
                break
            except (aiohttp.ClientError, TimeoutError) as err:
                _LOGGER.debug("Card page failed: %r", err)
        else:
            return self.async_abort(reason="cannot_connect")
        # Other Panamax products have the same kind of MAC address.
        if not info["serial"] or not info["ups_version"]:
            return self.async_abort(reason="not_supported")

        known = await self.async_set_unique_id(info["serial"])
        # A host name keeps pointing to the UPS by itself.
        follow = known and is_ip_address(known.data.get(CONF_HOST, ""))
        self._abort_if_unique_id_configured(
            updates={CONF_HOST: self._host} if follow else None
        )
        self.context["title_placeholders"] = {"host": self._host}
        return await self.async_step_discovery_confirm()

    async def async_step_discovery_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            user_input = {CONF_HOST: self._host, CONF_PORT: DEFAULT_PORT}
        return await self._async_form("discovery_confirm", user_input, {})

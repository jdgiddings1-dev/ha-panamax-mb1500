"""Config flow: asks for the address and checks that an MB1500 answers there."""

from __future__ import annotations

import logging
from typing import Any

import aiohttp
import voluptuous as vol
from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.helpers import config_validation as cv

from .client import DEFAULT_PORT, STATUS_QUERIES, PanamaxClient, PanamaxError
from .const import DOMAIN
from .coordinator import async_read_card_info

_LOGGER = logging.getLogger(__name__)


class PanamaxConfigFlow(ConfigFlow, domain=DOMAIN):
    """Add the UPS, or change its address."""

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
                await self.async_set_unique_id(info.pop("serial"))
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

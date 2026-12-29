"""Base entity."""

from __future__ import annotations

from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import EntityDescription
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .client import PanamaxError
from .const import DOMAIN
from .coordinator import PanamaxCoordinator


class PanamaxEntity(CoordinatorEntity[PanamaxCoordinator]):
    """An entity of the UPS."""

    _attr_has_entity_name = True

    def __init__(
        self, coordinator: PanamaxCoordinator, description: EntityDescription
    ) -> None:
        super().__init__(coordinator)
        self.entity_description = description
        entry = coordinator.config_entry
        serial = entry.unique_id or entry.entry_id
        self._attr_unique_id = f"{serial}_{description.key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, serial)},
            manufacturer="Panamax",
            model="MB1500",
            name=entry.title,
            serial_number=entry.unique_id,
            sw_version=entry.data.get("ups_version") or None,
            hw_version=entry.data.get("card_version") or None,
            configuration_url=f"http://{coordinator.client.host}/",
        )

    async def _run(self, action) -> None:
        """Await a client command, showing its failure in the UI."""
        try:
            await action
        except PanamaxError as err:
            raise HomeAssistantError(f"Panamax MB1500: {err}") from err
        finally:
            self.coordinator.data = self.coordinator.current()
            self.coordinator.async_update_listeners()

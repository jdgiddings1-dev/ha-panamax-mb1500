"""Power cycle buttons (disabled until the user enables them)."""

from __future__ import annotations

from homeassistant.components.button import (
    ButtonDeviceClass,
    ButtonEntity,
    ButtonEntityDescription,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import BANKS
from .coordinator import PanamaxConfigEntry
from .entity import PanamaxEntity

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant,
    entry: PanamaxConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities(CycleButton(entry.runtime_data, bank) for bank in BANKS)


class CycleButton(PanamaxEntity, ButtonEntity):
    """Turns a bank off and, after the power cycle time, on again."""

    def __init__(self, coordinator, bank: int) -> None:
        super().__init__(
            coordinator,
            ButtonEntityDescription(
                key=f"cycle_bank_{bank}",
                name=f"Power cycle bank {bank}",
                device_class=ButtonDeviceClass.RESTART,
                entity_registry_enabled_default=False,
            ),
        )
        self._bank = bank

    async def async_press(self) -> None:
        await self._run(
            self.coordinator.client.cycle_bank(self._bank, self.coordinator.cycle_delay)
        )

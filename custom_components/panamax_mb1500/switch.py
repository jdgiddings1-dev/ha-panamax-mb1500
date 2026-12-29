"""Switches: the buzzer, and the outlet banks (disabled until the user enables them)."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import (
    SwitchDeviceClass,
    SwitchEntity,
    SwitchEntityDescription,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import BANKS
from .coordinator import PanamaxConfigEntry
from .entity import PanamaxEntity

PARALLEL_UPDATES = 1

BUZZER = SwitchEntityDescription(
    key="BUZZER",
    name="Buzzer",
    icon="mdi:volume-high",
    entity_category=EntityCategory.CONFIG,
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: PanamaxConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(
        [
            BuzzerSwitch(coordinator, BUZZER),
            *(BankSwitch(coordinator, b) for b in BANKS),
        ]
    )


class PanamaxSwitch(PanamaxEntity, SwitchEntity):
    """A switch whose key is also the name of the reported value."""

    @property
    def available(self) -> bool:
        return (
            super().available and self.entity_description.key in self.coordinator.data
        )

    @property
    def is_on(self) -> bool | None:
        value = self.coordinator.data.get(self.entity_description.key)
        return None if value is None else value == "ON"


class BuzzerSwitch(PanamaxSwitch):
    """The alarm that sounds while running on battery."""

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._run(self.coordinator.client.set_buzzer(True))

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._run(self.coordinator.client.set_buzzer(False))


class BankSwitch(PanamaxSwitch):
    """Cuts or restores power to one outlet bank."""

    def __init__(self, coordinator, bank: int) -> None:
        super().__init__(
            coordinator,
            SwitchEntityDescription(
                key=f"BANK{bank}",
                name=f"Bank {bank}",
                device_class=SwitchDeviceClass.OUTLET,
                entity_registry_enabled_default=False,
            ),
        )
        self._bank = bank

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._run(self.coordinator.client.set_bank(self._bank, True))

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._run(self.coordinator.client.set_bank(self._bank, False))

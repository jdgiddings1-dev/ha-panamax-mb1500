"""Binary sensors."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import BANKS
from .coordinator import PanamaxConfigEntry
from .entity import PanamaxEntity

PARALLEL_UPDATES = 0
# The manual: the UPS runs from its battery in all of these.
ON_BATTERY = {"LOST POWER", "UNDERVOLTAGE", "OVERVOLTAGE", "TEST"}


@dataclass(frozen=True, kw_only=True)
class PanamaxBinaryDescription(BinarySensorEntityDescription):
    """Says which value decides the state."""

    source: str
    is_on: Callable[[dict[str, str]], bool]


BINARY_SENSORS = (
    PanamaxBinaryDescription(
        key="on_battery",
        name="On battery",
        icon="mdi:power-plug-battery",
        source="PWR",
        is_on=lambda data: data["PWR"] in ON_BATTERY,
    ),
    PanamaxBinaryDescription(
        key="low_battery",
        name="Low battery",
        device_class=BinarySensorDeviceClass.BATTERY,
        source="PWR",
        is_on=lambda data: "LOWBAT" in data,
    ),
    *(
        PanamaxBinaryDescription(
            key=f"bank_{bank}_status",
            name=f"Bank {bank}",
            device_class=BinarySensorDeviceClass.POWER,
            source=f"BANK{bank}",
            is_on=lambda data, key=f"BANK{bank}": data[key] == "ON",
        )
        for bank in BANKS
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: PanamaxConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities(
        PanamaxBinarySensor(entry.runtime_data, d) for d in BINARY_SENSORS
    )


class PanamaxBinarySensor(PanamaxEntity, BinarySensorEntity):
    """One yes/no state."""

    entity_description: PanamaxBinaryDescription

    @property
    def available(self) -> bool:
        return (
            super().available
            and self.entity_description.source in self.coordinator.data
        )

    @property
    def is_on(self) -> bool | None:
        if self.entity_description.source not in self.coordinator.data:
            return None
        return self.entity_description.is_on(self.coordinator.data)

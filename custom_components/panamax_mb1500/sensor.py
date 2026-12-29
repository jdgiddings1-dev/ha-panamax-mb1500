"""Sensors."""

from __future__ import annotations

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    PERCENTAGE,
    EntityCategory,
    UnitOfElectricCurrent,
    UnitOfElectricPotential,
    UnitOfPower,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import PanamaxConfigEntry
from .entity import PanamaxEntity

PARALLEL_UPDATES = 0
STATUSES = ["normal", "lost_power", "undervoltage", "overvoltage", "recovery", "test"]


def _number(
    key: str, name: str, device_class, unit, **kwargs
) -> SensorEntityDescription:
    return SensorEntityDescription(
        key=key,
        name=name,
        device_class=device_class,
        native_unit_of_measurement=unit,
        state_class=SensorStateClass.MEASUREMENT,
        **kwargs,
    )


SENSORS = (
    SensorEntityDescription(
        key="PWR",
        name="Power status",
        translation_key="power_status",
        device_class=SensorDeviceClass.ENUM,
        options=STATUSES,
    ),
    _number("WATTS", "Power", SensorDeviceClass.POWER, UnitOfPower.WATT),
    _number("BATTERY", "Battery", SensorDeviceClass.BATTERY, PERCENTAGE),
    _number("LOAD", "Load", None, PERCENTAGE, icon="mdi:gauge"),
    _number(
        "VOLTS_IN",
        "Input voltage",
        SensorDeviceClass.VOLTAGE,
        UnitOfElectricPotential.VOLT,
    ),
    _number(
        "VOLTS_OUT",
        "Output voltage",
        SensorDeviceClass.VOLTAGE,
        UnitOfElectricPotential.VOLT,
    ),
    _number(
        "CURRENT",
        "Output current",
        SensorDeviceClass.CURRENT,
        UnitOfElectricCurrent.AMPERE,
        entity_category=EntityCategory.DIAGNOSTIC,
        suggested_display_precision=1,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: PanamaxConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities(PanamaxSensor(entry.runtime_data, d) for d in SENSORS)


class PanamaxSensor(PanamaxEntity, SensorEntity):
    """One reported value."""

    @property
    def available(self) -> bool:
        return (
            super().available and self.entity_description.key in self.coordinator.data
        )

    @property
    def native_value(self) -> float | str | None:
        value = self.coordinator.data.get(self.entity_description.key)
        if value is None:
            return None
        if self.entity_description.key == "PWR":
            status = value.lower().replace(" ", "_")
            return status if status in STATUSES else None
        try:
            number = float(value.rstrip("%"))
        except ValueError:
            return None
        return int(number) if number.is_integer() else number

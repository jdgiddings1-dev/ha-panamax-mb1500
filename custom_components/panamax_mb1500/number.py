"""Numbers: battery cutoffs, display brightness, and the length of a power cycle."""

from __future__ import annotations

import math

from homeassistant.components.number import (
    NumberDeviceClass,
    NumberEntity,
    NumberEntityDescription,
    NumberMode,
    RestoreNumber,
)
from homeassistant.const import PERCENTAGE, EntityCategory, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .client import to_number
from .const import CUTOFF_BANKS, MAX_CYCLE_DELAY, MIN_CYCLE_DELAY
from .coordinator import PanamaxConfigEntry, PanamaxCoordinator
from .entity import PanamaxEntity

PARALLEL_UPDATES = 1

BRIGHTNESS = NumberEntityDescription(
    key="BRIGHTNESS",
    name="Display brightness",
    icon="mdi:brightness-6",
    entity_category=EntityCategory.CONFIG,
    native_min_value=25,
    native_max_value=100,
    native_step=25,
    native_unit_of_measurement=PERCENTAGE,
)
CYCLE_TIME = NumberEntityDescription(
    key="cycle_time",
    name="Power cycle time",
    icon="mdi:timer-outline",
    device_class=NumberDeviceClass.DURATION,
    entity_category=EntityCategory.CONFIG,
    entity_registry_enabled_default=False,
    native_min_value=MIN_CYCLE_DELAY,
    native_max_value=MAX_CYCLE_DELAY,
    native_step=1,
    native_unit_of_measurement=UnitOfTime.SECONDS,
    mode=NumberMode.BOX,
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: PanamaxConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(
        [
            *(CutoffNumber(coordinator, bank) for bank in CUTOFF_BANKS),
            BrightnessNumber(coordinator, BRIGHTNESS),
            CycleTimeNumber(coordinator, CYCLE_TIME),
        ]
    )


class SettingNumber(PanamaxEntity, NumberEntity):
    """A setting stored in the UPS. Its key is the name of the reported value."""

    @property
    def native_value(self) -> float | None:
        return to_number(self.coordinator.data.get(self.entity_description.key))

    def _round_up(self, value: float) -> int:
        """Home Assistant doesn't enforce the step, and the UPS only takes these."""
        step = self.entity_description.native_step or 1
        return int(math.ceil(value / step) * step)


class CutoffNumber(SettingNumber):
    """The battery level at which a bank turns off during an outage."""

    def __init__(self, coordinator: PanamaxCoordinator, bank: int) -> None:
        super().__init__(
            coordinator,
            NumberEntityDescription(
                key=f"BTHRESH{bank}",
                name=f"Bank {bank} battery cutoff",
                icon="mdi:battery-arrow-down",
                entity_category=EntityCategory.CONFIG,
                native_min_value=20,
                native_max_value=100,
                native_step=10,
                native_unit_of_measurement=PERCENTAGE,
                mode=NumberMode.BOX,
            ),
        )
        self._bank = bank

    async def async_set_native_value(self, value: float) -> None:
        level = self._round_up(value)
        battery = to_number(self.coordinator.data.get("BATTERY"))
        current = self.native_value
        # The UPS turns the bank off once the battery is below the cutoff, so a
        # cutoff above the present level could cut its power right now.
        if (current is None or level > current) and (
            battery is None or level > battery
        ):
            charge = "unknown" if battery is None else f"{battery:g}%"
            raise ServiceValidationError(
                f"Panamax MB1500: a cutoff of {level}% could turn bank {self._bank} "
                f"off right away, because the battery level is {charge}"
            )
        await self._run(self.coordinator.client.set_cutoff(self._bank, level))


class BrightnessNumber(SettingNumber):
    """The brightness of the display and the outlet indicators."""

    async def async_set_native_value(self, value: float) -> None:
        await self._run(
            self.coordinator.client.set_setting(
                "BRIGHTNESS", f"{self._round_up(value):03d}"
            )
        )


class CycleTimeNumber(PanamaxEntity, RestoreNumber):
    """How long the power cycle buttons keep a bank off. Kept in Home Assistant."""

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if (last := await self.async_get_last_number_data()) and last.native_value:
            self.coordinator.cycle_delay = int(last.native_value)

    @property
    def native_value(self) -> float:
        return self.coordinator.cycle_delay

    async def async_set_native_value(self, value: float) -> None:
        self.coordinator.cycle_delay = math.ceil(value)
        self.async_write_ha_state()

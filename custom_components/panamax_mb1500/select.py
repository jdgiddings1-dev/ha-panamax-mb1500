"""Selects: voltage regulation, and how the display scrolls and sleeps."""

from __future__ import annotations

from dataclasses import dataclass

from homeassistant.components.select import SelectEntity, SelectEntityDescription
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import PanamaxConfigEntry
from .entity import PanamaxEntity

PARALLEL_UPDATES = 1


@dataclass(frozen=True, kw_only=True)
class PanamaxSelectDescription(SelectEntityDescription):
    """Maps each option to the word the UPS uses for it."""

    words: dict[str, str]


SELECTS = (
    PanamaxSelectDescription(
        key="AVR",
        name="Voltage regulation",
        translation_key="voltage_regulation",
        icon="mdi:sine-wave",
        entity_category=EntityCategory.CONFIG,
        words={"off": "OFF", "standard": "STANDARD", "sensitive": "SENSITIVE"},
    ),
    PanamaxSelectDescription(
        key="SCROLL_MODE",
        name="Display scrolling",
        translation_key="display_scrolling",
        icon="mdi:page-next-outline",
        entity_category=EntityCategory.CONFIG,
        words={"off": "OFF", "5_seconds": "5SEC", "10_seconds": "10SEC"},
    ),
    PanamaxSelectDescription(
        key="SLEEP_MODE",
        name="Display sleep",
        translation_key="display_sleep",
        icon="mdi:sleep",
        entity_category=EntityCategory.CONFIG,
        words={"off": "OFF", "30_seconds": "30SEC", "60_seconds": "60SEC"},
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: PanamaxConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities(PanamaxSelect(entry.runtime_data, d) for d in SELECTS)


class PanamaxSelect(PanamaxEntity, SelectEntity):
    """A setting with a fixed set of choices."""

    entity_description: PanamaxSelectDescription

    @property
    def options(self) -> list[str]:
        return list(self.entity_description.words)

    @property
    def current_option(self) -> str | None:
        reported = self.coordinator.data.get(self.entity_description.key)
        for option, word in self.entity_description.words.items():
            if word == reported:
                return option
        return None

    async def async_select_option(self, option: str) -> None:
        await self._run(
            self.coordinator.client.set_setting(
                self.entity_description.key, self.entity_description.words[option]
            )
        )

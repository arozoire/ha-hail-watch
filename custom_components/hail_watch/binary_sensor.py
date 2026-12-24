"""Hail on the house right now, according to the radar."""

from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import HailWatchConfigEntry
from .entity import HailWatchEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: HailWatchConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    async_add_entities([HailNow(entry.runtime_data, "hail")])


class HailNow(HailWatchEntity, BinarySensorEntity):
    @property
    def available(self) -> bool:
        return super().available and self.coordinator.data.frame is not None

    @property
    def is_on(self) -> bool:
        return self.coordinator.data.hail_now

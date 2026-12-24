"""The alert status, and the last time hail hit the house."""

from __future__ import annotations

import math
from datetime import datetime
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .coordinator import HailWatchConfigEntry
from .engine import PHASES, direction
from .entity import HailWatchEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: HailWatchConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    async_add_entities([Status(entry.runtime_data, "status"), LastHail(entry.runtime_data, "last_hail")])


class Status(HailWatchEntity, SensorEntity):
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = list(PHASES)

    @property
    def native_value(self) -> str:
        return self.coordinator.data.phase

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        data = self.coordinator.data
        out: dict[str, Any] = {
            "eta_minutes": data.threat.eta,
            "sources": data.threat.sources,
            "forecast_storm": data.forecast_storm,
            "forecast_hail": data.forecast_hail,
            "radar_ok": data.radar_ok,
        }
        if data.threat.place:
            out["distance_km"] = round(math.hypot(*data.threat.place))
            out["direction"] = direction(data.threat.place)
        if frame := data.frame:
            out["radar_time"] = dt_util.utc_from_timestamp(frame.minute * 60).isoformat()
            out["max_dbz"] = round(frame.max_dbz)
            out["home_dbz"] = round(frame.home_dbz)
            out["hail_probability"] = round(frame.max_hail * 100)
            out["home_hail_probability"] = round(frame.home_hail * 100)
            if frame.velocity:
                out["speed_kmh"] = round(math.hypot(*frame.velocity))
                out["moving_to"] = direction(frame.velocity)
        return out


class LastHail(HailWatchEntity, SensorEntity):
    _attr_device_class = SensorDeviceClass.TIMESTAMP

    @property
    def native_value(self) -> datetime | None:
        last = self.coordinator.data.last_hail
        return last.start if last else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        last = self.coordinator.data.last_hail
        return {"end": last.end.isoformat(), "probability": last.probability} if last else {}

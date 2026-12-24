"""Every five minutes: read the sources, judge the threat, tell the phones."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_LATITUDE, CONF_LOCATION, CONF_LONGITUDE
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.storage import Store
from homeassistant.helpers.translation import async_get_translations
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util
from homeassistant.util.unit_conversion import DistanceConverter, SpeedConverter

from .const import (
    CONF_HAIL_PROBABILITY,
    CONF_LOUD_HAIL,
    CONF_NIGHT_END,
    CONF_NIGHT_START,
    CONF_NOTIFY,
    CONF_OPEN_PATH,
    CONF_RAIN,
    CONF_STORM_DBZ,
    CONF_WARNING,
    DEFAULT_HAIL_PROBABILITY,
    DEFAULT_NIGHT_END,
    DEFAULT_NIGHT_START,
    DEFAULT_STORM_DBZ,
    DOMAIN,
    RADAR_DOWN_AFTER,
    UPDATE_INTERVAL,
)
from .engine import (
    HAIL_DBZ,
    RADAR_STALE_MIN,
    Alert,
    Frame,
    Inputs,
    Threat,
    Tracker,
    as_dict,
    assess,
    direction,
    needs_hail,
    to_masks,
    track,
    worth_telling,
)
from .geotiff import Grid, read_window
from .sources import SourceError, download, latest, storm_codes

_LOGGER = logging.getLogger(__name__)

FORECAST_EVERY_MIN = 30
FORECAST_KEEP_MIN = 360
WARNING_LEVELS = ("on", "yellow", "orange", "red")

type HailWatchConfigEntry = ConfigEntry[HailWatchCoordinator]


def stored(hass: HomeAssistant) -> Store[dict[str, Any]]:
    return Store(hass, 1, DOMAIN)


@dataclass
class LastHail:
    """The last time the radar saw hail on the house."""

    start: datetime
    end: datetime
    probability: int  # the highest, in %

    def as_dict(self) -> dict[str, Any]:
        return {
            "start": self.start.isoformat(),
            "end": self.end.isoformat(),
            "probability": self.probability,
        }


@dataclass
class WatchData:
    phase: str
    threat: Threat
    frame: Frame | None
    radar_ok: bool
    hail_now: bool
    last_hail: LastHail | None


class HailWatchCoordinator(DataUpdateCoordinator[WatchData]):
    config_entry: HailWatchConfigEntry

    def __init__(self, hass: HomeAssistant, entry: HailWatchConfigEntry) -> None:
        super().__init__(hass, _LOGGER, config_entry=entry, name=DOMAIN, update_interval=UPDATE_INTERVAL)
        location = entry.data[CONF_LOCATION]
        self.lat, self.lon = location[CONF_LATITUDE], location[CONF_LONGITUDE]
        self.options = entry.options
        self.storm_dbz = float(entry.options.get(CONF_STORM_DBZ, DEFAULT_STORM_DBZ))
        self.hail_probability = entry.options.get(CONF_HAIL_PROBABILITY, DEFAULT_HAIL_PROBABILITY) / 100
        self.tracker = Tracker()
        self.alert = Alert()
        self.last_hail: LastHail | None = None
        self._store = stored(hass)
        self._codes: list[tuple[float, int]] = []
        self._codes_at = 0.0
        self._codes_tried = 0.0
        self._radar_seen = dt_util.utcnow()

    async def async_load(self) -> None:
        """An alert in progress survives a restart."""
        saved = await self._store.async_load() or {}
        if saved.get("alert"):
            self.alert = Alert(**saved["alert"])
        if hail := saved.get("last_hail"):
            self.last_hail = LastHail(
                datetime.fromisoformat(hail["start"]),
                datetime.fromisoformat(hail["end"]),
                hail["probability"],
            )

    async def _save(self) -> None:
        await self._store.async_save(
            {
                "alert": as_dict(self.alert),
                "last_hail": self.last_hail.as_dict() if self.last_hail else None,
            }
        )

    async def _async_update_data(self) -> WatchData:
        now = dt_util.utcnow().timestamp() / 60
        radar_ok = True
        try:
            await self._update_radar(now)
            self._radar_seen = dt_util.utcnow()
        except (SourceError, ValueError, KeyError, IndexError) as err:
            _LOGGER.debug("Radar not available: %s", err)
            radar_ok = False
        self._report_radar()
        frame = self.tracker.frame
        if frame and now - frame.minute > RADAR_STALE_MIN:
            frame = None
        threat = assess(frame, await self._inputs(now), self.storm_dbz, now)
        before = self.alert.phase
        changed = self.alert.advance(threat, now)
        hail_now = bool(frame) and (
            frame.home_hail >= self.hail_probability
            or (frame.home_dbz >= HAIL_DBZ and not frame.hail_product)
        )
        if hail_now:
            self._record_hail(frame)
        if changed or hail_now:
            await self._save()
        data = WatchData(self.alert.phase, threat, frame, radar_ok, hail_now, self.last_hail)
        if changed and worth_telling(before, self.alert.phase):
            await self._notify(data)
        return data

    def _record_hail(self, frame: Frame) -> None:
        at = dt_util.utc_from_timestamp(frame.minute * 60)
        probability = round(frame.home_hail * 100)
        last = self.last_hail
        if last and at - last.end <= timedelta(minutes=30):
            last.end = max(last.end, at)
            last.probability = max(last.probability, probability)
        else:
            self.last_hail = LastHail(at, at, probability)

    async def _grid(self, product: str, minute: int, raw: bytes | None = None) -> Grid:
        if raw is None:
            raw = await download(async_get_clientsession(self.hass), product, minute)
        return await self.hass.async_add_executor_job(read_window, raw, self.lat, self.lon)

    async def _update_radar(self, now: float) -> None:
        known = int(self.tracker.frame.minute) if self.tracker.frame else None
        minute, raw = await latest(async_get_clientsession(self.hass), now, known)
        if now - minute > RADAR_STALE_MIN:
            raise SourceError("the last radar image is old")
        if raw is None:
            return
        vmi = await self._grid("VMI", minute, raw)
        poh = None
        wanted = needs_hail(vmi)
        if wanted:
            await self._fill_history(minute)
            poh = await self._hail_grid(minute)
        frame = await self.hass.async_add_executor_job(
            track, self.tracker, minute, vmi, poh, self.storm_dbz, self.hail_probability
        )
        frame.hail_product = poh is not None if wanted else None

    async def _fill_history(self, minute: int) -> None:
        """After a start or a gap: two older images, to know at once where the storms go."""
        if any(9 <= minute - t <= 21 for t, _ in self.tracker.history):
            return
        for back in (20, 10):
            try:
                old = await self._grid("VMI", minute - back)
            except (SourceError, ValueError):
                continue
            masks = await self.hass.async_add_executor_job(to_masks, old)
            self.tracker.history.append((minute - back, masks))
        self.tracker.history.sort(key=lambda h: h[0])

    async def _hail_grid(self, minute: int) -> Grid | None:
        for at in (minute, minute - 5):
            try:
                return await self._grid("POH", at)
            except (SourceError, ValueError) as err:
                _LOGGER.debug("Hail product: %s", err)
        return None

    async def _inputs(self, now: float) -> Inputs:
        out = Inputs(forecast_code=await self._forecast_code(now))
        if state := self._state(self.options.get(CONF_WARNING)):
            out.warning = state.state.lower() in WARNING_LEVELS
        if state := self._state(self.options.get(CONF_RAIN)):
            out.rain_mm_h = self._converted(state, SpeedConverter, "mm/h") or 0
        distance, counter = self._lightning()
        if distance and (km := self._converted(distance, DistanceConverter, "km")) is not None:
            out.lightning_km = km
            out.lightning_age = (dt_util.utcnow() - distance.last_updated).total_seconds() / 60
            out.lightning_count = _number(counter.state) if counter else None
        return out

    def _state(self, entity_id: str | None):
        state = self.hass.states.get(entity_id) if entity_id else None
        return state if state and state.state not in ("unknown", "unavailable") else None

    @staticmethod
    def _converted(state: Any, converter: Any, unit: str) -> float | None:
        value = _number(state.state)
        own = state.attributes.get("unit_of_measurement")
        if value is None or own is None or own not in converter.VALID_UNITS:
            return value
        return converter.convert(value, own, unit)

    def _lightning(self):
        """The distance and counter sensors of the Blitzortung integration, when it is installed."""
        found = {}
        for entry in er.async_get(self.hass).entities.values():
            if entry.platform == "blitzortung" and entry.domain == "sensor" and not entry.disabled_by:
                for kind in ("distance", "counter"):
                    if entry.unique_id.endswith(kind) or entry.entity_id.endswith(kind):
                        found.setdefault(kind, self._state(entry.entity_id))
        return found.get("distance"), found.get("counter")

    async def _forecast_code(self, now: float) -> int | None:
        if now - self._codes_at >= FORECAST_EVERY_MIN and now - self._codes_tried >= 10:
            self._codes_tried = now
            try:
                self._codes = await storm_codes(async_get_clientsession(self.hass), self.lat, self.lon)
                self._codes_at = now
            except SourceError as err:
                _LOGGER.debug("Forecast not available: %s", err)
        if now - self._codes_at > FORECAST_KEEP_MIN:
            return None
        return max((code for t, code in self._codes if now - 60 <= t <= now + 90), default=0)

    def _report_radar(self) -> None:
        if dt_util.utcnow() - self._radar_seen >= RADAR_DOWN_AFTER:
            ir.async_create_issue(
                self.hass,
                DOMAIN,
                "radar_down",
                is_fixable=False,
                severity=ir.IssueSeverity.WARNING,
                translation_key="radar_down",
            )
        else:
            ir.async_delete_issue(self.hass, DOMAIN, "radar_down")

    def _quiet(self, phase: str) -> bool:
        """Silent for good news, and at night unless hail may wake the house."""
        if phase == "cancelled":
            return True
        start = time.fromisoformat(self.options.get(CONF_NIGHT_START, DEFAULT_NIGHT_START))
        end = time.fromisoformat(self.options.get(CONF_NIGHT_END, DEFAULT_NIGHT_END))
        at = dt_util.now().time()
        night = start <= at < end if start <= end else at >= start or at < end
        loud = self.options.get(CONF_LOUD_HAIL, False) and phase in ("hail_30", "hail_now")
        return night and not loud

    async def _notify(self, data: WatchData) -> None:
        services = self.options.get(CONF_NOTIFY) or []
        if not services:
            return
        strings = await async_get_translations(self.hass, self.hass.config.language, "common", [DOMAIN])
        prefix = f"component.{DOMAIN}.common."
        texts = {k.removeprefix(prefix): v for k, v in strings.items() if k.startswith(prefix)}
        quiet = self._quiet(data.phase)
        entity_id = er.async_get(self.hass).async_get_entity_id(
            "sensor", DOMAIN, f"{self.config_entry.entry_id}_status"
        )
        path = self.options.get(CONF_OPEN_PATH)
        message = {
            "title": texts.get(f"title_{data.phase}", data.phase),
            "message": build_message(data, texts),
            "data": {
                "tag": DOMAIN,
                "channel": texts.get("channel_quiet" if quiet else "channel_alert", "Hail Watch"),
                "importance": "low" if quiet else "high",
                "ttl": 0,
                "priority": "high",
                "clickAction": path or f"entityId:{entity_id}",
                "url": path or "/",
                "push": {"interruption-level": "passive" if quiet else "time-sensitive"},
            },
        }
        for service in services:
            try:
                await self.hass.services.async_call(
                    "notify", service.removeprefix("notify."), message, blocking=True
                )
            except Exception:  # noqa: BLE001 - one phone that fails must not stop the others
                _LOGGER.warning("Notification through %s failed", service, exc_info=True)


def _number(text: str) -> float | None:
    try:
        return float(text)
    except ValueError:
        return None


def build_message(data: WatchData, texts: dict[str, str]) -> str:
    """The text under the title: when, where, how sure, from which sources."""
    if data.phase == "cancelled":
        return texts.get("cancelled", "")
    parts = []
    now_on = data.phase.endswith("_now")
    if data.threat.eta and not now_on:
        at = dt_util.now() + timedelta(minutes=data.threat.eta)
        parts.append(
            texts.get("arrival", "{time} ({minutes} min).")
            .replace("{time}", at.strftime("%H:%M"))
            .replace("{minutes}", str(data.threat.eta))
        )
    if data.threat.place and not now_on:
        km = round((data.threat.place[0] ** 2 + data.threat.place[1] ** 2) ** 0.5)
        parts.append(
            texts.get("place", "{km} km {direction}.")
            .replace("{km}", str(km))
            .replace("{direction}", texts.get(f"dir_{direction(data.threat.place)}", ""))
        )
    if data.phase.startswith("hail"):
        if data.frame and data.frame.max_hail:
            parts.append(
                texts.get("probability", "{percent}%").replace(
                    "{percent}", str(round(data.frame.max_hail * 100))
                )
            )
        if not now_on:
            parts.append(texts.get("shelter", ""))
    if data.threat.sources:
        names = ", ".join(texts.get(f"source_{s}", s) for s in data.threat.sources)
        parts.append(texts.get("sources", "{sources}.").replace("{sources}", names))
    return " ".join(p for p in parts if p)

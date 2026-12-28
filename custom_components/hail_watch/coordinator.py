"""Every five minutes: read the sources, judge the threat, tell the phones."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_LATITUDE, CONF_LOCATION, CONF_LONGITUDE
from homeassistant.core import Event, EventStateChangedData, HomeAssistant, State, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.helpers.storage import Store
from homeassistant.helpers.translation import async_get_translations
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util
from homeassistant.util.unit_conversion import (
    DistanceConverter,
    PressureConverter,
    SpeedConverter,
    TemperatureConverter,
)

from .const import (
    CONF_FORECAST_HAIL,
    CONF_FORECAST_STORM,
    CONF_HAIL_PROBABILITY,
    CONF_LOUD_HAIL,
    CONF_NIGHT_END,
    CONF_NIGHT_START,
    CONF_NOTIFY,
    CONF_OPEN_PATH,
    CONF_STATION,
    CONF_STORM_DBZ,
    CONF_WARNING,
    DEFAULT_FORECAST_HAIL,
    DEFAULT_FORECAST_STORM,
    DEFAULT_HAIL_PROBABILITY,
    DEFAULT_NIGHT_END,
    DEFAULT_NIGHT_START,
    DEFAULT_STORM_DBZ,
    DOMAIN,
    NIGHT_HAIL_PROBABILITY,
    RADAR_DOWN_AFTER,
    RADAR_MAP,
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
from .replay import Replay, picture
from .sources import NO_IMAGES, UNEXPECTED, Hour, SourceError, download, forecast, latest
from .station import Station

_LOGGER = logging.getLogger(__name__)

FORECAST_EVERY_MIN = 60
FORECAST_KEEP_MIN = 360
SOON_MIN = 90
LATER_MIN = 180
# Device class -> what the station module calls it, and the unit it wants.
STATION_KINDS: dict[str, tuple[str, Any, str | None]] = {
    "wind_speed": ("wind", SpeedConverter, "km/h"),
    "illuminance": ("illuminance", None, None),
    "irradiance": ("irradiance", None, None),
    "temperature": ("temperature", TemperatureConverter, "°C"),
    "pressure": ("pressure", PressureConverter, "hPa"),
    "atmospheric_pressure": ("pressure", PressureConverter, "hPa"),
    "precipitation_intensity": ("rain", SpeedConverter, "mm/h"),
}
WARNING_LEVELS = ("on", "yellow", "orange", "red")

type HailWatchConfigEntry = ConfigEntry[HailWatchCoordinator]


def stored(hass: HomeAssistant) -> Store[dict[str, Any]]:
    return Store(hass, 1, DOMAIN)


def stored_storm(hass: HomeAssistant) -> Store[dict[str, Any]]:
    """The images of the last storm, to look at it again later."""
    return Store(hass, 1, f"{DOMAIN}.last_storm")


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
    forecast_storm: int | None = None  # in %, the next 3 hours
    forecast_hail: int | None = None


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
        self.replay = Replay()
        self._store = stored(hass)
        self._storm_store = stored_storm(hass)
        self.watch = (
            entry.options.get(CONF_FORECAST_STORM, DEFAULT_FORECAST_STORM) / 100,
            entry.options.get(CONF_FORECAST_HAIL, DEFAULT_FORECAST_HAIL) / 100,
        )
        self.station = Station()
        self._hours: list[Hour] = []
        self._hours_at = 0.0
        self._hours_tried = 0.0
        self._radar_seen = dt_util.utcnow()
        self._radar_last: int | None = None  # minute of the last image, ours or the one in the radar index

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
        self.replay.last = await self._storm_store.async_load()

    @callback
    def async_follow_station(self) -> None:
        """Listen to the home weather station: a storm front lasts minutes, less than an update."""
        sensors = self.options.get(CONF_STATION) or []
        for entity_id in sensors:
            if state := self._state(entity_id):
                self._feel(state)
        if sensors:
            self.config_entry.async_on_unload(
                async_track_state_change_event(self.hass, sensors, self._station_changed)
            )

    @callback
    def _station_changed(self, event: Event[EventStateChangedData]) -> None:
        state = event.data["new_state"]
        if state is None or state.state in ("unknown", "unavailable"):
            return
        now = dt_util.utcnow().timestamp() / 60
        before = self.station.signs(now)
        self._feel(state)
        signs = self.station.signs(now)
        if len(signs) >= 2 and signs != before:
            self.config_entry.async_create_task(self.hass, self.async_request_refresh())

    @callback
    def _feel(self, state: State) -> None:
        kind = STATION_KINDS.get(state.attributes.get("device_class", ""))
        if kind is None:
            return
        name, converter, unit = kind
        value = self._converted(state, converter, unit) if converter else _number(state.state)
        if value is not None:
            self.station.add(state.entity_id, name, dt_util.utcnow().timestamp() / 60, value)

    async def _save(self) -> None:
        await self._store.async_save(
            {
                "alert": as_dict(self.alert),
                "last_hail": self.last_hail.as_dict() if self.last_hail else None,
            }
        )

    async def _async_update_data(self) -> WatchData:
        now = dt_util.utcnow().timestamp() / 60
        failure: Exception | None = None
        try:
            await self._update_radar(now)
            self._radar_seen = dt_util.utcnow()
        except (SourceError, ValueError, KeyError, IndexError) as err:
            _LOGGER.debug("Radar not available: %s", err)
            failure = err
        await self._report_radar(failure)
        frame = self.tracker.frame
        if frame and now - frame.minute > RADAR_STALE_MIN:
            frame = None
        inputs = await self._inputs(now)
        threat = assess(frame, inputs, self.storm_dbz, now, self.watch)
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
        told = changed and worth_telling(before, self.alert.phase, threat.felt)
        if self.replay.judge(self.alert, before, threat, now, told):
            await self._storm_store.async_save(self.replay.last)
        data = WatchData(self.alert.phase, threat, frame, failure is None, hail_now, self.last_hail)
        if inputs.storm_soon is not None:
            data.forecast_storm = round(100 * inputs.storm_later)
            data.forecast_hail = round(100 * inputs.hail_later)
        if told:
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
            raise SourceError("the last radar image is old", NO_IMAGES)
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
        self.replay.add(frame, await self.hass.async_add_executor_job(picture, vmi))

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
        out = Inputs(signs=self.station.signs(now))
        await self._read_forecast(now, out)
        if state := self._state(self.options.get(CONF_WARNING)):
            out.warning = state.state.lower() in WARNING_LEVELS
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

    async def _read_forecast(self, now: float, out: Inputs) -> None:
        if now - self._hours_at >= FORECAST_EVERY_MIN and now - self._hours_tried >= 10:
            self._hours_tried = now
            try:
                self._hours = await forecast(async_get_clientsession(self.hass), self.lat, self.lon)
                self._hours_at = now
            except SourceError as err:
                _LOGGER.debug("Forecast not available: %s", err)
        if not self._hours or now - self._hours_at > FORECAST_KEEP_MIN:
            return
        ahead = [h for h in self._hours if now < h.minute <= now + LATER_MIN + 30]
        soon = [h for h in ahead if h.minute <= now + SOON_MIN + 30]
        out.storm_soon = max((h.storm for h in soon), default=0)
        out.hail_soon = max((h.hail for h in soon), default=0)
        out.storm_later = max((h.storm for h in ahead), default=0)
        out.hail_later = max((h.hail for h in ahead), default=0)
        if ahead:
            peak = max(ahead, key=lambda h: (h.hail, h.storm) if out.hail_later >= self.watch[1] else h.storm)
            # Each hour covers the 60 minutes before its time: its middle is the best guess.
            out.peak = max(0, round(peak.minute - 30 - now))

    async def _report_radar(self, failure: Exception | None) -> None:
        """A repair notice that says why there are no images, kept up to date and removed when they return."""
        if self.tracker.frame:
            self._radar_last = max(self._radar_last or 0, int(self.tracker.frame.minute))
        if isinstance(failure, SourceError) and failure.last:
            self._radar_last = max(self._radar_last or 0, failure.last)
        if failure is None or dt_util.utcnow() - self._radar_seen < RADAR_DOWN_AFTER:
            ir.async_delete_issue(self.hass, DOMAIN, "radar_down")
            return
        cause = failure.cause if isinstance(failure, SourceError) else UNEXPECTED
        ir.async_create_issue(
            self.hass,
            DOMAIN,
            "radar_down",
            is_fixable=False,
            learn_more_url=RADAR_MAP,
            severity=ir.IssueSeverity.WARNING,
            translation_key=f"radar_{cause}",
            translation_placeholders={"last": await self._last_image(), "error": str(failure)},
        )

    async def _last_image(self) -> str:
        """When the last radar image was taken, in local time."""
        if self._radar_last is None:
            key = f"component.{DOMAIN}.common.radar_never"
            texts = await async_get_translations(self.hass, self.hass.config.language, "common", [DOMAIN])
            return texts.get(key, "?")
        at = dt_util.as_local(dt_util.utc_from_timestamp(self._radar_last * 60))
        return at.strftime(
            "%Y-%m-%d %H:%M" if self.hass.config.language.startswith("en") else "%d/%m/%Y %H:%M"
        )

    def _quiet(self, data: WatchData) -> bool:
        """Silent for good news, and at night, unless likely hail may wake the house."""
        if data.phase == "cancelled":
            return True
        start = time.fromisoformat(self.options.get(CONF_NIGHT_START, DEFAULT_NIGHT_START))
        end = time.fromisoformat(self.options.get(CONF_NIGHT_END, DEFAULT_NIGHT_END))
        at = dt_util.now().time()
        night = start <= at < end if start <= end else at >= start or at < end
        likely = (
            "hail_radar" in data.threat.sources or (data.threat.probability or 0) >= NIGHT_HAIL_PROBABILITY
        )
        loud = self.options.get(CONF_LOUD_HAIL, True) and data.phase.startswith("hail") and likely
        return night and not loud

    async def _notify(self, data: WatchData) -> None:
        services = self.options.get(CONF_NOTIFY) or []
        if not services:
            return
        strings = await async_get_translations(self.hass, self.hass.config.language, "common", [DOMAIN])
        prefix = f"component.{DOMAIN}.common."
        texts = {k.removeprefix(prefix): v for k, v in strings.items() if k.startswith(prefix)}
        quiet = self._quiet(data)
        entity_id = er.async_get(self.hass).async_get_entity_id(
            "sensor", DOMAIN, f"{self.config_entry.entry_id}_status"
        )
        path = self.options.get(CONF_OPEN_PATH)
        title = f"title_{data.phase}"
        if data.threat.felt and data.phase.endswith("_now"):
            title = title.replace("_now", "_felt")
        message = {
            "title": texts.get(title, data.phase),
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
    if data.threat.probability:
        parts.append(texts.get("forecast", "{percent}%").replace("{percent}", str(data.threat.probability)))
        if data.phase.startswith("hail"):
            parts.append(texts.get("shelter", ""))
    elif data.phase.startswith("hail"):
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

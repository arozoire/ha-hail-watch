"""Radar-DPC and Open-Meteo clients."""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

import aiohttp

RADAR_API = "https://radar-api.protezionecivile.it"
FORECAST_API = "https://api.open-meteo.com/v1/forecast"
RADAR_HEADERS = {
    "Origin": "https://radar.protezionecivile.it",
    "Referer": "https://radar.protezionecivile.it/",
}
MODELS = "best_match,italia_meteo_arpae_icon_2i"
TIMEOUT = aiohttp.ClientTimeout(total=25)

_LOGGER = logging.getLogger(__name__)


class SourceError(Exception):
    """A source did not answer (missing = the server has no such file)."""

    def __init__(self, message: str, missing: bool = False) -> None:
        super().__init__(message)
        self.missing = missing


async def _request(session: aiohttp.ClientSession, method: str, url: str, **kwargs: Any) -> bytes:
    """The body of the answer; the radar server often answers 500/503 once and works right after."""
    for attempt in range(3):
        try:
            async with session.request(method, url, timeout=TIMEOUT, **kwargs) as response:
                if response.status < 400:
                    return await response.read()
                if response.status < 500 or attempt == 2:
                    raise SourceError(f"HTTP {response.status}", missing=response.status in (403, 404))
        except (aiohttp.ClientError, TimeoutError) as err:
            if attempt == 2:
                raise SourceError(type(err).__name__) from err
        await asyncio.sleep(1.5 * (attempt + 1))
    raise SourceError("no answer")


async def _last_time(session: aiohttp.ClientSession, product: str) -> int:
    body = await _request(
        session, "GET", f"{RADAR_API}/findLastProductByType", params={"type": product}, headers=RADAR_HEADERS
    )
    try:
        return int(json.loads(body)["lastProducts"][0]["time"]) // 60000
    except (ValueError, KeyError, IndexError, TypeError) as err:
        raise SourceError("unexpected radar index") from err


async def download(session: aiohttp.ClientSession, product: str, minute: int) -> bytes:
    """The GeoTIFF of a product at that minute (UTC, since the epoch)."""
    body = await _request(
        session,
        "POST",
        f"{RADAR_API}/downloadProduct",
        json={"productType": product, "productDate": minute * 60000},
        headers=RADAR_HEADERS,
    )
    try:
        url = json.loads(body)["url"]
    except (ValueError, KeyError, TypeError) as err:
        raise SourceError("unexpected radar answer") from err
    return await _request(session, "GET", url)


async def latest(session: aiohttp.ClientSession, now: float, known: int | None) -> tuple[int, bytes | None]:
    """(minute, file) of the last reflectivity image; no file when it is the one already known.

    The index of the server is sometimes days behind while the images are there: then the recent times
    are tried one by one.
    """
    try:
        minute = await _last_time(session, "VMI")
        if now - minute <= 20:
            return minute, None if minute == known else await download(session, "VMI", minute)
    except SourceError as err:
        _LOGGER.debug("Radar index: %s", err)
    newest = int((now - 5) // 5 * 5)
    error = SourceError("no recent radar image")
    for minute in range(newest, newest - 25, -5):
        if known and minute <= known:
            return known, None
        try:
            return minute, await download(session, "VMI", minute)
        except SourceError as err:
            error = err
    raise error


async def storm_codes(session: aiohttp.ClientSession, lat: float, lon: float) -> list[tuple[float, int]]:
    """(minute, worst WMO code among the models) for each hour of today and tomorrow."""
    params = {
        "latitude": f"{lat:.2f}",
        "longitude": f"{lon:.2f}",
        "hourly": "weather_code",
        "forecast_days": "2",
        "timeformat": "unixtime",
        "timezone": "UTC",
        "models": MODELS,
    }
    try:
        hourly = json.loads(await _request(session, "GET", FORECAST_API, params=params))["hourly"]
        series = [values for key, values in hourly.items() if key.startswith("weather_code")]
        return [(t / 60, max((s[i] or 0) for s in series)) for i, t in enumerate(hourly["time"])]
    except (ValueError, KeyError, IndexError, TypeError) as err:
        raise SourceError("unexpected forecast") from err

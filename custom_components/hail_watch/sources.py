"""Radar-DPC and Open-Meteo clients."""

from __future__ import annotations

import asyncio
import json
import logging
import math
from dataclasses import dataclass
from typing import Any

import aiohttp

RADAR_API = "https://radar-api.protezionecivile.it"
FORECAST_API = "https://api.open-meteo.com/v1/forecast"
ENSEMBLE_API = "https://ensemble-api.open-meteo.com/v1/ensemble"
RADAR_HEADERS = {
    "Origin": "https://radar.protezionecivile.it",
    "Referer": "https://radar.protezionecivile.it/",
}
# The only model over the Alps with an explicit hail forecast (WMO codes 96 and 99), and its 20 variants.
MODEL = "icon_d2"
STORM_CODES = (95, 96, 97, 99)
HAIL_CODES = (96, 99)
TIMEOUT = aiohttp.ClientTimeout(total=25)

_LOGGER = logging.getLogger(__name__)


# Why a source failed, the most telling first: with several failures in a row, the first one found here
# is the one to report.
SERVER = "server"  # it answers with an error, or with links already expired
UNEXPECTED = "unexpected"  # an answer this code does not understand: the service may have changed
NETWORK = "network"  # no answer at all
NO_IMAGES = "no_images"  # it answers well, but has nothing recent
CAUSES = (SERVER, UNEXPECTED, NETWORK, NO_IMAGES)


class SourceError(Exception):
    """A source did not give what was asked."""

    def __init__(self, message: str, cause: str = UNEXPECTED, last: int | None = None) -> None:
        super().__init__(message)
        self.cause = cause
        self.last = last  # minute of the last image the radar index knows


async def _request(session: aiohttp.ClientSession, method: str, url: str, **kwargs: Any) -> bytes:
    """The body of the answer; the radar server often answers 500/503 once and works right after."""
    for attempt in range(3):
        try:
            async with session.request(method, url, timeout=TIMEOUT, **kwargs) as response:
                if response.status < 400:
                    return await response.read()
                if response.status < 500:
                    raise _refused(response.status, await response.read())
                if attempt == 2:
                    raise SourceError(f"HTTP {response.status}", SERVER)
        except (aiohttp.ClientError, TimeoutError) as err:
            if attempt == 2:
                raise SourceError(type(err).__name__, NETWORK) from err
        await asyncio.sleep(1.5 * (attempt + 1))
    raise SourceError("no answer", NETWORK)


def _refused(status: int, body: bytes) -> SourceError:
    """The radar files are on S3: 403 is an expired link or, like 404, a file that is not there."""
    if status == 403 and b"expired" in body:
        return SourceError(f"HTTP {status}, link expired", SERVER)
    return SourceError(f"HTTP {status}", NO_IMAGES if status in (403, 404) else UNEXPECTED)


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
    are tried one by one. The error raised carries the most telling cause of all the attempts.
    """
    failures: list[SourceError] = []
    last = None
    try:
        last = minute = await _last_time(session, "VMI")
        if now - minute <= 20:
            return minute, None if minute == known else await download(session, "VMI", minute)
    except SourceError as err:
        _LOGGER.debug("Radar index: %s", err)
        failures.append(err)
    newest = int((now - 5) // 5 * 5)
    for minute in range(newest, newest - 25, -5):
        if known and minute <= known:
            return known, None
        try:
            return minute, await download(session, "VMI", minute)
        except SourceError as err:
            failures.append(err)
    worst = min(failures, key=lambda e: CAUSES.index(e.cause))
    raise SourceError(str(worst), worst.cause, last)


@dataclass
class Hour:
    """The storm forecast for the hour that ends at `minute`, as shares 0-1."""

    minute: float
    storm: float
    hail: float


def _around(lat: float, lon: float, step_km: float, reach: int) -> list[tuple[float, float]]:
    """A square of points around home, home included."""
    side = range(-reach, reach + 1)
    per_lon = 111.3 * math.cos(math.radians(lat))
    return [(lat + a * step_km / 111.3, lon + b * step_km / per_lon) for a in side for b in side]


async def _codes(
    session: aiohttp.ClientSession, url: str, points: list[tuple[float, float]]
) -> tuple[list[float], list[list[list[int | None]]]]:
    """(minutes, WMO codes per point, per run, per hour)."""
    params = {
        "latitude": ",".join(f"{p[0]:.2f}" for p in points),
        "longitude": ",".join(f"{p[1]:.2f}" for p in points),
        "hourly": "weather_code",
        "forecast_days": "2",
        "timeformat": "unixtime",
        "timezone": "UTC",
        "models": MODEL,
    }
    try:
        hourly = [place["hourly"] for place in json.loads(await _request(session, "GET", url, params=params))]
        runs = [[v for k, v in sorted(h.items()) if k.startswith("weather_code")] for h in hourly]
        return [t / 60 for t in hourly[0]["time"]], runs
    except (ValueError, KeyError, IndexError, TypeError) as err:
        raise SourceError("unexpected forecast") from err


def shares(minutes: list[float], votes: list[list[list[int | None]]]) -> list[Hour]:
    """The share of the voters that see a storm, or hail, in each hour.

    Each voter is a list of runs: it says yes when any of them does.
    """
    hours = []
    for i, minute in enumerate(minutes):
        seen = [{run[i] for run in voter} for voter in votes]
        known = [codes for codes in seen if codes != {None}]
        if known:
            hours.append(
                Hour(
                    minute,
                    sum(1 for codes in known if codes.intersection(STORM_CODES)) / len(known),
                    sum(1 for codes in known if codes.intersection(HAIL_CODES)) / len(known),
                )
            )
    return hours


async def forecast(session: aiohttp.ClientSession, lat: float, lon: float) -> list[Hour]:
    """Hour by hour, how likely a storm or hail is near home; empty outside the area of the model.

    Two readings, and the higher one counts: how many of the 20 variants have it within about 8 km, and
    over how much of the 30 km around home the main run has it. A small error on the place of a storm
    must not hide it.
    """
    results = await asyncio.gather(
        _codes(session, ENSEMBLE_API, _around(lat, lon, 8, 1)),
        _codes(session, FORECAST_API, _around(lat, lon, 7.5, 2)),
        return_exceptions=True,
    )
    hours: dict[float, Hour] = {}
    failed = None
    for index, result in enumerate(results):
        if isinstance(result, SourceError):
            failed = result
            continue
        if isinstance(result, BaseException):
            raise result
        minutes, runs = result
        # Voters: the variants, each over all the points; or the points, with their only run.
        votes = [list(voter) for voter in zip(*runs, strict=True)] if index == 0 else runs
        for hour in shares(minutes, votes):
            other = hours.get(hour.minute, hour)
            hours[hour.minute] = Hour(hour.minute, max(hour.storm, other.storm), max(hour.hail, other.hail))
    if failed and not hours:
        raise failed
    return [hours[minute] for minute in sorted(hours)]

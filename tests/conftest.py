from datetime import timedelta
from unittest.mock import patch

import pytest
from homeassistant.util import dt as dt_util
from pytest_homeassistant.common import MockConfigEntry, async_fire_time_changed

from custom_components.hail_watch.const import DOMAIN
from custom_components.hail_watch.sources import Hour, SourceError

from .radar import LAT, LON, geotiff

HOME = {"latitude": LAT, "longitude": LON}


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    yield


class Sky:
    """A fake radar: cells as a function of the minutes since the start."""

    def __init__(self, start, path):
        self.start, self.path, self.down = start, path, False

    async def latest(self, session, now, known):
        if self.down:
            raise SourceError("HTTP 503")
        minute = int((now - 7) // 5 * 5)
        return minute, None if minute == known else await self.download(session, "VMI", minute)

    async def download(self, session, product, minute):
        if self.down:
            raise SourceError("HTTP 503")
        return geotiff(self.path(minute - self.start), hail=product == "POH")


@pytest.fixture
def run(hass, freezer, hass_storage):
    async def start(path, at="2026-07-01 15:00:00+02:00", options=None, hours=None):
        await hass.config.async_set_time_zone("Europe/Rome")
        hass.config.language = "it"
        freezer.move_to(at)
        sky = Sky(dt_util.utcnow().timestamp() / 60, path)
        base = "custom_components.hail_watch.coordinator."
        for name, fake in (("latest", sky.latest), ("download", sky.download)):
            patcher = patch(base + name, fake)
            patcher.start()
            patchers.append(patcher)

        async def forecast(*_):
            return [Hour(sky.start + m, *share) for m, share in (hours or {}).items()]

        patcher = patch(base + "forecast", forecast)
        patcher.start()
        patchers.append(patcher)
        entry = MockConfigEntry(
            domain=DOMAIN,
            data={"location": HOME},
            options={"notify_services": ["notify.phone"], **(options or {})},
        )
        entry.add_to_hass(hass)
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        return sky, entry

    patchers = []
    yield start
    for patcher in patchers:
        patcher.stop()


async def forward(hass, freezer, minutes):
    for _ in range(minutes // 5):
        freezer.tick(timedelta(minutes=5, seconds=1))
        async_fire_time_changed(hass)
        await hass.async_block_till_done(wait_background_tasks=True)

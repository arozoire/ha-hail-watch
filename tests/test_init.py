import json
from datetime import timedelta
from unittest.mock import patch

import pytest
from homeassistant.config_entries import SOURCE_USER
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import issue_registry as ir
from homeassistant.util import dt as dt_util
from pytest_homeassistant.common import MockConfigEntry, async_fire_time_changed, async_mock_service

from custom_components.hail_watch.const import DOMAIN
from custom_components.hail_watch.sources import SourceError

from .radar import LAT, LON, geotiff

HOME = {"latitude": LAT, "longitude": LON}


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
    async def start(path, at="2026-07-01 15:00:00+02:00", options=None):
        await hass.config.async_set_time_zone("Europe/Rome")
        hass.config.language = "it"
        freezer.move_to(at)
        sky = Sky(dt_util.utcnow().timestamp() / 60, path)
        base = "custom_components.hail_watch.coordinator."
        for name, fake in (("latest", sky.latest), ("download", sky.download)):
            patcher = patch(base + name, fake)
            patcher.start()
            patchers.append(patcher)

        async def codes(*_):
            return []

        patcher = patch(base + "storm_codes", codes)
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


async def test_hail_day(hass, freezer, run):
    calls = async_mock_service(hass, "notify", "phone")
    await run(lambda t: [(-75 + 50 * t / 60, 0, 60, 5)])
    assert hass.states.get("binary_sensor.hail_watch_grandine").state == "off"
    await forward(hass, freezer, 110)
    assert hass.states.get("sensor.hail_watch_stato").state == "hail_now"
    titles = [c.data["title"] for c in calls]
    assert titles == ["🧊 Rischio grandine tra circa 1 ora", "🧊 Grandine possibile entro mezz'ora"]
    data = calls[1].data
    assert "ovest" in data["message"]
    assert "80%" in data["message"]
    assert data["data"]["importance"] == "high"
    assert data["data"]["clickAction"] == "entityId:sensor.hail_watch_stato"
    last = hass.states.get("sensor.hail_watch_ultima_grandine")
    assert last.attributes["probability"] == 80
    await forward(hass, freezer, 60)
    assert hass.states.get("binary_sensor.hail_watch_grandine").state == "off"
    assert hass.states.get("sensor.hail_watch_stato").state in ("passed", "clear")
    assert hass.states.get("sensor.hail_watch_ultima_grandine").state == last.state


@pytest.mark.parametrize(("loud", "importance"), [(False, "low"), (True, "high")])
async def test_night(hass, freezer, run, loud, importance):
    calls = async_mock_service(hass, "notify", "phone")
    await run(
        lambda t: [(-35 + 50 * t / 60, 0, 60, 5)],
        at="2026-07-01 04:00:00+02:00",
        options={"hail_wakes_at_night": loud},
    )
    await forward(hass, freezer, 10)
    assert calls[-1].data["title"].startswith("🧊 Grandine possibile entro")
    assert calls[-1].data["data"]["importance"] == importance


async def test_restart_does_not_repeat_the_alert(hass, freezer, run):
    calls = async_mock_service(hass, "notify", "phone")
    _, entry = await run(lambda t: [(-35 + 50 * t / 60, 0, 60, 5)])
    assert len(calls) == 1
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert len(calls) == 1
    assert hass.states.get("sensor.hail_watch_stato").state == "hail_30"


async def test_radar_down_is_reported_and_cleared(hass, freezer, run):
    sky, _ = await run(lambda t: [])
    sky.down = True
    await forward(hass, freezer, 60)
    assert hass.states.get("binary_sensor.hail_watch_grandine").state == "unavailable"
    issues = ir.async_get(hass)
    assert not issues.async_get_issue(DOMAIN, "radar_down")
    await forward(hass, freezer, 130)
    assert issues.async_get_issue(DOMAIN, "radar_down")
    assert hass.states.get("sensor.hail_watch_stato").attributes["radar_ok"] is False
    sky.down = False
    await forward(hass, freezer, 5)
    assert not issues.async_get_issue(DOMAIN, "radar_down")


async def test_setup_from_the_ui(hass):
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["type"] is FlowResultType.FORM
    form = {"night_start": "22:30:00", "night_end": "07:00:00", "hail_wakes_at_night": False}
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"location": {"latitude": 51.5, "longitude": 0}, **form}
    )
    assert result["errors"] == {"location": "outside_radar"}
    with patch("custom_components.hail_watch.async_setup_entry", return_value=True):
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {"location": HOME, **form})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    options = await hass.config_entries.options.async_init(result["result"].entry_id)
    assert options["type"] is FlowResultType.FORM


async def test_stale_index_falls_back_to_recent_times(hass, aioclient_mock):
    from homeassistant.helpers.aiohttp_client import async_get_clientsession

    from custom_components.hail_watch import sources

    now = 29_970_000.0
    aioclient_mock.get(
        f"{sources.RADAR_API}/findLastProductByType",
        text=json.dumps({"lastProducts": [{"time": (int(now) - 3000) * 60000}]}),
    )
    aioclient_mock.post(f"{sources.RADAR_API}/downloadProduct", text=json.dumps({"url": "https://s3/x.tif"}))
    aioclient_mock.get("https://s3/x.tif", content=b"tif")
    assert await sources.latest(async_get_clientsession(hass), now, None) == (int(now) - 5, b"tif")

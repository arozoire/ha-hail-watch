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
from custom_components.hail_watch.sources import Hour, SourceError

from .radar import LAT, LON, geotiff

WIND = {"device_class": "wind_speed", "unit_of_measurement": "mph"}
LIGHT = {"device_class": "illuminance", "unit_of_measurement": "lx"}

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


async def test_forecast_three_hours_ahead(hass, freezer, run):
    calls = async_mock_service(hass, "notify", "phone")
    await run(lambda t: [], hours={180: (0.7, 0.45), 240: (0.2, 0)})
    assert hass.states.get("sensor.hail_watch_stato").state == "hail_180"
    assert calls[0].data["title"] == "🧊 Rischio grandine entro 3 ore"
    assert "Verso le 17:30" in calls[0].data["message"]
    assert "45%" in calls[0].data["message"]
    await forward(hass, freezer, 60)
    assert len(calls) == 1


async def test_forecast_under_the_threshold_is_silent(hass, run):
    calls = async_mock_service(hass, "notify", "phone")
    await run(lambda t: [], hours={180: (0.55, 0.35)})
    assert not calls
    assert hass.states.get("sensor.hail_watch_stato").state == "clear"


@pytest.mark.parametrize(("hail", "importance"), [(0.45, "low"), (0.55, "high")])
async def test_only_likely_hail_rings_at_night(hass, run, hail, importance):
    calls = async_mock_service(hass, "notify", "phone")
    await run(lambda t: [], at="2026-07-01 02:00:00+02:00", hours={180: (0.9, hail)})
    assert calls[0].data["data"]["importance"] == importance


async def test_station_feels_the_front(hass, freezer, run):
    calls = async_mock_service(hass, "notify", "phone")
    hass.states.async_set("sensor.gust", "5", WIND)
    hass.states.async_set("sensor.lux", "60000", LIGHT)
    await run(
        lambda t: [(-30 + 50 * t / 60, 0, 60, 5)],
        options={"station_sensors": ["sensor.gust", "sensor.lux"]},
    )
    assert [c.data["title"] for c in calls] == ["🧊 Grandine possibile entro mezz'ora"]
    await forward(hass, freezer, 10)
    hass.states.async_set("sensor.lux", "8000", LIGHT)
    await forward(hass, freezer, 5)
    assert len(calls) == 1
    hass.states.async_set("sensor.gust", "40", WIND)
    await forward(hass, freezer, 5)
    assert calls[-1].data["title"] == "🧊 Sta arrivando, grandine possibile"
    assert "stazione di casa" in calls[-1].data["message"]


async def test_forecast_counts_variants_and_area(hass, aioclient_mock):
    from homeassistant.helpers.aiohttp_client import async_get_clientsession

    from custom_components.hail_watch import sources

    def place(codes):
        return {"hourly": {"time": [3600], **{f"weather_code_{i}": [c] for i, c in enumerate(codes)}}}

    # 4 variants over 9 points: hail in the first at one point only, storm in the second.
    ensemble = [place([96, 3, 3, 3]), place([3, 95, 3, 3])] + [place([3, 3, 3, 3])] * 7
    area = [place([99])] * 10 + [place([80])] * 15
    aioclient_mock.get(sources.ENSEMBLE_API, text=json.dumps(ensemble))
    aioclient_mock.get(sources.FORECAST_API, text=json.dumps(area))
    hours = await sources.forecast(async_get_clientsession(hass), LAT, LON)
    assert hours == [Hour(60, 0.5, 0.4)]
    aioclient_mock.clear_requests()
    aioclient_mock.get(sources.ENSEMBLE_API, text=json.dumps(ensemble))
    aioclient_mock.get(sources.FORECAST_API, status=404)
    assert await sources.forecast(async_get_clientsession(hass), LAT, LON) == [Hour(60, 0.5, 0.25)]

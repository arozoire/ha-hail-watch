import json
from pathlib import Path
from unittest.mock import patch

import aiohttp
import pytest
from homeassistant.config_entries import SOURCE_USER
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.util import dt as dt_util
from pytest_homeassistant.common import async_mock_service

from custom_components.hail_watch import sources
from custom_components.hail_watch.const import DOMAIN
from custom_components.hail_watch.sources import Hour, SourceError

from .conftest import HOME, forward
from .radar import LAT, LON

WIND = {"device_class": "wind_speed", "unit_of_measurement": "mph"}
LIGHT = {"device_class": "illuminance", "unit_of_measurement": "lx"}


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
    sky.down = SourceError("HTTP 503", "server")
    await forward(hass, freezer, 60)
    assert hass.states.get("binary_sensor.hail_watch_grandine").state == "unavailable"
    issues = ir.async_get(hass)
    assert not issues.async_get_issue(DOMAIN, "radar_down")
    await forward(hass, freezer, 130)
    issue = issues.async_get_issue(DOMAIN, "radar_down")
    assert issue.translation_key == "radar_server"
    assert issue.translation_placeholders == {"last": "01/07/2026 14:50", "error": "HTTP 503"}
    assert issue.learn_more_url == "https://radar.protezionecivile.it"
    assert hass.states.get("sensor.hail_watch_stato").attributes["radar_ok"] is False
    # Another cause: the same notice changes. The index of the radar knows a later image than ours.
    later = int(dt_util.parse_datetime("2026-07-01T15:20:00+02:00").timestamp() // 60)
    sky.down = SourceError("ClientConnectorError", "network", later)
    await forward(hass, freezer, 5)
    issue = issues.async_get_issue(DOMAIN, "radar_down")
    assert issue.translation_key == "radar_network"
    assert issue.translation_placeholders == {"last": "01/07/2026 15:20", "error": "ClientConnectorError"}
    sky.down = None
    await forward(hass, freezer, 5)
    assert not issues.async_get_issue(DOMAIN, "radar_down")


async def test_radar_never_seen(hass, freezer, run):
    sky, entry = await run(lambda t: [])
    sky.down = ValueError("not a TIFF")
    await hass.config_entries.async_reload(entry.entry_id)
    await forward(hass, freezer, 185)
    issue = ir.async_get(hass).async_get_issue(DOMAIN, "radar_down")
    assert issue.translation_key == "radar_unexpected"
    assert issue.translation_placeholders["last"] == "sconosciuta"


NOW = 29_970_000.0
EXPIRED = "<Error><Code>AccessDenied</Code><Message>Request has expired</Message></Error>"
LINK = {"text": json.dumps({"url": "https://s3/x.tif"})}


@pytest.mark.parametrize(
    ("index", "link", "file", "cause"),
    [
        ({}, {"status": 503}, {}, "server"),
        ({}, LINK, {"status": 403, "text": EXPIRED}, "server"),
        ({}, LINK, {"status": 403, "text": "<Error><Code>AccessDenied</Code></Error>"}, "no_images"),
        ({}, {"status": 404}, {}, "no_images"),
        ({"exc": aiohttp.ClientConnectionError()}, {"exc": TimeoutError()}, {}, "network"),
        ({}, {"text": "<html>"}, {}, "unexpected"),
        ({"text": "{}"}, {"status": 404}, {}, "unexpected"),
        ({}, {"status": 400}, {}, "unexpected"),
        ({"text": "{}"}, {"status": 503}, {}, "server"),
    ],
)
async def test_why_there_are_no_images(hass, aioclient_mock, index, link, file, cause):
    old = int(NOW) - 3000
    index = index or {"text": json.dumps({"lastProducts": [{"time": old * 60000}]})}
    aioclient_mock.get(f"{sources.RADAR_API}/findLastProductByType", **index)
    aioclient_mock.post(f"{sources.RADAR_API}/downloadProduct", **link)
    aioclient_mock.get("https://s3/x.tif", **file)
    with patch.object(sources.asyncio, "sleep"), pytest.raises(SourceError) as error:
        await sources.latest(async_get_clientsession(hass), NOW, None)
    assert error.value.cause == cause
    assert error.value.last == (old if "lastProducts" in index.get("text", "") else None)


@pytest.mark.parametrize("language", ["en", "it", "fr"])
def test_every_cause_has_its_text(language):
    folder = Path(sources.__file__).parent
    texts = json.loads((folder / "translations" / f"{language}.json").read_text())
    assert set(texts["issues"]) == {f"radar_{cause}" for cause in sources.CAUSES}
    for text in texts["issues"].values():
        assert "{last}" in text["description"]
        assert "{error}" in text["description"]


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

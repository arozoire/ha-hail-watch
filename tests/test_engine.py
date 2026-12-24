import json
from pathlib import Path

import pytest

from custom_components.hail_watch.engine import Alert, Inputs, Threat, Tracker, assess, track, worth_telling
from custom_components.hail_watch.geotiff import on_grid, read_window
from custom_components.hail_watch.station import Station

from .radar import LAT, LON, geotiff

STRINGS = Path(__file__).parents[1] / "custom_components/hail_watch"


def replay(path, minutes, inputs=None):
    """Phase changes [(minute, phase)] of a storm whose cells at minute t are path(t)."""
    tracker, alert, out = Tracker(), Alert(), []
    for t in range(0, minutes + 1, 5):
        now = 1000.0 + t
        cells = path(t - 7)
        vmi = read_window(geotiff(cells), LAT, LON)
        poh = read_window(geotiff(cells, hail=True), LAT, LON)
        frame = track(tracker, now - 7, vmi, poh, 45, 0.4)
        if alert.advance(assess(frame, inputs or Inputs(), 45, now), now):
            out.append((t, alert.phase))
    return out


def test_grid_values_and_position():
    grid = read_window(geotiff([(-30, 12, 60, 5)]), LAT, LON)
    assert max(grid, key=grid.get) == (-30, 12)
    assert grid[-30, 12] == 60


def test_place_on_radar():
    assert on_grid(LAT, LON)
    assert on_grid(37.5, 15.1)  # Catania
    assert not on_grid(51.5, 0)


def test_hail_from_the_west_warns_twice():
    changes = replay(lambda t: [(-90 + 50 * t / 60, 0, 60, 5)], 150)
    phases = [p for _, p in changes]
    assert phases == ["hail_60", "hail_30", "hail_now", "passed"]
    at = {p: t for t, p in changes}
    assert at["hail_now"] - at["hail_60"] >= 60
    assert at["hail_now"] - at["hail_30"] >= 30


def test_storm_passing_by_is_silent():
    assert replay(lambda t: [(-90 + 50 * t / 60, 45, 60, 5)], 150) == []


def test_ordinary_rain_is_silent():
    assert replay(lambda t: [(-60 + 50 * t / 60, 0, 40, 8)], 100) == []


def test_storm_turning_away_is_cancelled():
    def path(t):
        return [(-80 + 50 * min(t, 40) / 60, 60 * max(0, t - 40) / 60, 60, 5)]

    assert [p for _, p in replay(path, 100)] == ["hail_60", "hail_30", "cancelled", "clear"]


@pytest.mark.parametrize(
    ("inputs", "phase"),
    [
        (Inputs(storm_soon=0.6, hail_soon=0.4), "hail_60"),
        (Inputs(storm_soon=0.1), "clear"),
        (Inputs(lightning_km=10, lightning_age=2, lightning_count=5), "storm_30"),
        (Inputs(lightning_km=10, lightning_age=40, lightning_count=5), "clear"),
    ],
)
def test_without_radar(inputs, phase):
    assert assess(None, inputs, 45, 1000).phase == phase


def test_near_forecast_needs_the_radar_to_agree():
    frame = track(Tracker(), 995, {}, None, 45, 0.4)
    soon = Inputs(storm_soon=0.5, hail_soon=0.35, storm_later=0.5, hail_later=0.35)
    assert assess(frame, soon, 45, 1000).phase == "clear"
    soon.hail_later = 0.45
    assert assess(frame, soon, 45, 1000).phase == "hail_180"


def test_forecast_does_not_start_again_after_the_storm():
    alert = Alert("storm_now", 0, 100)
    assert alert.advance(Threat(), 115)
    alert.advance(Threat("hail_180"), 130)
    assert alert.phase == "clear"
    alert.advance(Threat("hail_180"), 200)
    assert alert.phase == "clear"
    alert.advance(Threat("hail_30", sources=["radar"]), 205)
    assert alert.phase == "hail_30"


def test_forecast_does_not_keep_a_gone_storm_on():
    alert = Alert("hail_now", 0, 100)
    assert alert.advance(Threat("hail_60", sources=["forecast"]), 115)
    assert alert.phase == "passed"


def test_station_signs_need_company():
    station = Station()
    for minute in range(0, 30, 5):
        station.add("gust", "wind", minute, 8)
        station.add("lux", "illuminance", minute, 70000)
        station.add("t", "temperature", minute, 30)
        station.add("p", "pressure", minute, 1008)
    assert station.signs(30) == []
    station.add("lux", "illuminance", 30, 9000)
    assert station.signs(30) == ["dark"]
    station.add("gust", "wind", 33, 48)
    station.add("t", "temperature", 36, 26)
    station.add("p", "pressure", 36, 1009.2)
    assert station.signs(36) == ["cooling", "dark", "pressure", "wind"]
    assert station.signs(60) == []


def test_station_signs_without_any_storm_around_are_ignored():
    frame = track(Tracker(), 995, {}, None, 45, 0.4)
    assert assess(frame, Inputs(signs=["dark", "wind"]), 45, 1000).phase == "clear"
    assert assess(None, Inputs(signs=["dark", "wind"]), 45, 1000).phase == "clear"
    assert assess(None, Inputs(signs=["dark", "wind"], storm_soon=0.4), 45, 1000).phase == "storm_now"


def test_no_cancel_before_time_without_any_source():
    alert = Alert()
    alert.advance(Threat("hail_30"), 100)
    assert not alert.advance(Threat(blind=True), 120)
    assert alert.advance(Threat(blind=True), 145)
    assert alert.phase == "cancelled"


def test_what_is_worth_telling():
    assert worth_telling("clear", "storm_now")
    assert not worth_telling("hail_30", "hail_now")
    assert worth_telling("storm_30", "hail_now")
    assert not worth_telling("hail_now", "passed")
    assert worth_telling("hail_30", "hail_now", felt=True)


def test_translations_have_the_same_keys():
    def keys(node, path=""):
        if isinstance(node, dict):
            return {k for key, value in node.items() for k in keys(value, f"{path}/{key}")}
        return {path}

    english = json.loads((STRINGS / "strings.json").read_text())
    for file in (STRINGS / "translations").glob("*.json"):
        assert keys(json.loads(file.read_text())) == keys(english), file.name

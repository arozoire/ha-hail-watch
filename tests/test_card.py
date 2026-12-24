import base64
import json
import struct
import zlib
from pathlib import Path
from unittest.mock import Mock

from homeassistant.components.lovelace.const import LOVELACE_DATA
from homeassistant.setup import async_setup_component
from pytest_homeassistant.common import async_mock_service

from custom_components.hail_watch import websocket
from custom_components.hail_watch.basemap import REACH_KM, around
from custom_components.hail_watch.card import CARD_URL
from custom_components.hail_watch.replay import REACH_KM as PICTURE_KM
from custom_components.hail_watch.replay import picture

from .conftest import forward
from .radar import LAT, LON

DATA = Path(__file__).parents[1] / "custom_components/hail_watch"


async def ask(client, kind, **more):
    await client.send_json_auto_id({"type": f"hail_watch/{kind}", **more})
    return await client.receive_json()


async def answer(hass, kind, **more):
    connection = Mock()
    getattr(websocket, f"ws_{kind}")(hass, connection, {"id": 1, **more})
    await hass.async_block_till_done(wait_background_tasks=True)
    return json.loads(json.dumps(connection.send_result.call_args[0][1]))


def test_picture_is_a_png_with_home_in_the_middle():
    raw = base64.b64decode(picture({(0, 0): 50.2, (-10, 20): 33, (140, 0): 60}))
    side = 2 * PICTURE_KM + 1
    assert raw.startswith(b"\x89PNG") and struct.unpack(">2I", raw[16:24]) == (side, side)
    start = raw.index(b"IDAT") + 4
    size = struct.unpack(">I", raw[start - 8 : start - 4])[0]
    pixels = zlib.decompress(raw[start : start + size])
    assert pixels[PICTURE_KM * (side + 1) + PICTURE_KM + 1] == 151
    assert pixels[(PICTURE_KM - 20) * (side + 1) + PICTURE_KM - 10 + 1] == 99
    assert sum(1 for p in pixels if p) == 2


def test_map_around_home():
    ground = around(LAT, LON)
    towns = {name: (east, north) for name, east, north in ground["towns"]}
    assert abs(towns["Brescia"][0]) < 2 and abs(towns["Brescia"][1]) < 2
    assert -85 < towns["Milano"][0] < -75
    for name in ("land", "provinces", "lakes"):
        assert ground[name]
        assert all(abs(v) <= REACH_KM + 0.1 for shape in ground[name] for v in shape)


async def test_card_data_during_and_after_a_storm(hass, freezer, run):
    async_mock_service(hass, "notify", "phone")
    _, entry = await run(lambda t: [(-75 + 50 * t / 60, 0, 60, 5)])
    # The clock is frozen, so a real websocket would refuse the token: the commands are called directly.
    await forward(hass, freezer, 60)
    now = await answer(hass, "radar", show="now")
    assert [s["phase"] for s in now["steps"]] == ["hail_60", "hail_30"]
    assert len(now["shots"]) == 13 and now["last"] is False
    shot = now["shots"][-1]
    assert shot["cell"][0] < 0 and 40 < shot["velocity"][0] < 60 and shot["at"] > shot["minute"]
    await forward(hass, freezer, 120)
    last = await answer(hass, "radar", show="last")
    assert last["steps"][-1]["phase"] == "passed"
    assert max(s["home_hail"] for s in last["shots"]) == 80
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert await answer(hass, "radar", show="last") == last
    assert (await answer(hass, "basemap", demo=False))["towns"]


async def test_example_storm_without_any_setup(hass, hass_ws_client):
    assert await async_setup_component(hass, "hail_watch", {})
    client = await hass_ws_client(hass)
    demo = (await ask(client, "radar", show="demo"))["result"]
    assert demo["shots"] and demo["steps"][0]["phase"] == "hail_60"
    assert (await ask(client, "basemap", demo=True))["result"]["land"]
    assert not (await ask(client, "radar"))["success"]


def test_card_texts_have_the_same_keys():
    source = (DATA / "frontend/hail-watch-card.js").read_text()
    block = source[source.index("const TEXTS") : source.index("// [from dBZ")]
    keys = [
        {line.split(":")[0].strip() for line in part.splitlines() if line.startswith("    ")}
        for part in block.split("\n  },")[:3]
    ]
    assert len(keys[0]) > 20 and keys[0] == keys[1] == keys[2]


def test_example_is_not_a_private_place():
    assert json.loads((DATA / "data/demo.json").read_text())["place"] == [LAT, LON]


async def test_card_is_a_dashboard_resource(hass, run):
    async_mock_service(hass, "notify", "phone")
    assert await async_setup_component(hass, "lovelace", {})
    resources = hass.data[LOVELACE_DATA].resources
    other = await resources.async_create_item({"res_type": "module", "url": "/local/other.js"})
    old = await resources.async_create_item({"res_type": "module", "url": f"{CARD_URL}?v=0.0.1"})
    _, entry = await run(lambda t: [])
    version = json.loads((DATA / "manifest.json").read_text())["version"]
    ours = {"id": old["id"], "type": "module", "url": f"{CARD_URL}?v={version}"}
    assert resources.async_items() == [other, ours]
    await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert resources.async_items() == [other]

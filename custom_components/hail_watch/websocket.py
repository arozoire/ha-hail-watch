"""What the card asks for: the map around home, and the radar images."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import voluptuous as vol
from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback

from . import basemap
from .const import DOMAIN

DEMO = Path(__file__).parent / "data" / "demo.json"


@callback
def async_register(hass: HomeAssistant) -> None:
    websocket_api.async_register_command(hass, ws_basemap)
    websocket_api.async_register_command(hass, ws_radar)


def _demo() -> dict[str, Any]:
    return json.loads(DEMO.read_text(encoding="utf-8"))


def _coordinator(hass: HomeAssistant):
    entries = hass.config_entries.async_loaded_entries(DOMAIN)
    return entries[0].runtime_data if entries else None


@websocket_api.websocket_command(
    {vol.Required("type"): "hail_watch/basemap", vol.Optional("demo", default=False): bool}
)
@websocket_api.async_response
async def ws_basemap(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    if msg["demo"]:
        lat, lon = (await hass.async_add_executor_job(_demo))["place"]
    elif coordinator := _coordinator(hass):
        lat, lon = coordinator.lat, coordinator.lon
    else:
        connection.send_error(msg["id"], websocket_api.ERR_NOT_FOUND, "Hail Watch is not set up")
        return
    connection.send_result(msg["id"], await hass.async_add_executor_job(basemap.around, lat, lon))


@websocket_api.websocket_command(
    {
        vol.Required("type"): "hail_watch/radar",
        vol.Optional("show", default="now"): vol.In(["now", "last", "demo"]),
    }
)
@websocket_api.async_response
async def ws_radar(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    if msg["show"] == "demo":
        demo = await hass.async_add_executor_job(_demo)
        connection.send_result(msg["id"], {"shots": demo["shots"], "steps": demo["steps"], "last": False})
        return
    coordinator = _coordinator(hass)
    if coordinator is None:
        connection.send_error(msg["id"], websocket_api.ERR_NOT_FOUND, "Hail Watch is not set up")
        return
    replay = coordinator.replay
    # An image not judged yet (the update is still running) waits for the next request.
    shown = {"shots": [s for s in replay.shots if "phase" in s], "steps": replay.steps}
    if msg["show"] == "last":
        shown = replay.last or {"shots": [], "steps": []}
    connection.send_result(msg["id"], {**shown, "last": replay.last is not None})

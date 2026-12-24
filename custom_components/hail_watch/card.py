"""Serves the dashboard card and adds it to the dashboard resources: nothing to do by hand."""

from __future__ import annotations

from pathlib import Path

from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.components.lovelace.const import LOVELACE_DATA
from homeassistant.components.lovelace.resources import ResourceStorageCollection
from homeassistant.core import HomeAssistant
from homeassistant.loader import async_get_integration

from .const import DOMAIN

STATIC_URL = f"/{DOMAIN}_static"
CARD_URL = f"{STATIC_URL}/hail-watch-card.js"


async def async_serve_card(hass: HomeAssistant) -> None:
    folder = Path(__file__).parent / "frontend"
    await hass.http.async_register_static_paths([StaticPathConfig(STATIC_URL, str(folder), True)])


async def async_add_card(hass: HomeAssistant) -> None:
    """The dashboard asks for its resources every time. The start page, which carries the extra
    scripts, can be an old copy kept by the phone: Home Assistant uses it when the network takes
    more than 3 seconds, and the card would be missing."""
    url = f"{CARD_URL}?v={(await async_get_integration(hass, DOMAIN)).version}"
    if (resources := _resources(hass)) is None:
        if "frontend" in hass.config.components:
            add_extra_js_url(hass, url)
        return
    await resources.async_get_info()  # reads them from disk if nobody has yet
    ours = _ours(resources)
    if not ours:
        await resources.async_create_item({"res_type": "module", "url": url})
    elif ours[0]["url"] != url:
        await resources.async_update_item(ours[0]["id"], {"url": url})


async def async_remove_card(hass: HomeAssistant) -> None:
    if (resources := _resources(hass)) is not None:
        await resources.async_get_info()
        for item in _ours(resources):
            await resources.async_delete_item(item["id"])


def _resources(hass: HomeAssistant) -> ResourceStorageCollection | None:
    """None when the resources are written in YAML: that file is not ours to change."""
    resources = getattr(hass.data.get(LOVELACE_DATA), "resources", None)
    return resources if isinstance(resources, ResourceStorageCollection) else None


def _ours(resources: ResourceStorageCollection) -> list[dict]:
    return [item for item in resources.async_items() if item["url"].split("?")[0] == CARD_URL]

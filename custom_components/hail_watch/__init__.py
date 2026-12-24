"""Hail Watch: hail and thunderstorm alerts from the Italian weather radar."""

from __future__ import annotations

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.typing import ConfigType

from . import websocket
from .card import async_add_card, async_remove_card, async_serve_card
from .const import DOMAIN
from .coordinator import HailWatchConfigEntry, HailWatchCoordinator, stored, stored_storm

PLATFORMS = [Platform.BINARY_SENSOR, Platform.SENSOR]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    websocket.async_register(hass)
    await async_serve_card(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: HailWatchConfigEntry) -> bool:
    await async_add_card(hass)
    coordinator = HailWatchCoordinator(hass, entry)
    await coordinator.async_load()
    await coordinator.async_config_entry_first_refresh()
    coordinator.async_follow_station()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_reload))
    return True


async def _async_reload(hass: HomeAssistant, entry: HailWatchConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: HailWatchConfigEntry) -> bool:
    ir.async_delete_issue(hass, DOMAIN, "radar_down")
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: HailWatchConfigEntry) -> None:
    await stored(hass).async_remove()
    await stored_storm(hass).async_remove()
    await async_remove_card(hass)

"""Set up from the UI: where, which phones, when to stay silent."""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.const import CONF_LATITUDE, CONF_LOCATION, CONF_LONGITUDE
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.selector import (
    BooleanSelector,
    EntitySelector,
    EntitySelectorConfig,
    LocationSelector,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TimeSelector,
)

from .const import (
    CONF_FORECAST_HAIL,
    CONF_FORECAST_STORM,
    CONF_HAIL_PROBABILITY,
    CONF_LOUD_HAIL,
    CONF_NIGHT_END,
    CONF_NIGHT_START,
    CONF_NOTIFY,
    CONF_OPEN_PATH,
    CONF_STATION,
    CONF_STORM_DBZ,
    CONF_WARNING,
    DEFAULT_FORECAST_HAIL,
    DEFAULT_FORECAST_STORM,
    DEFAULT_HAIL_PROBABILITY,
    DEFAULT_NIGHT_END,
    DEFAULT_NIGHT_START,
    DEFAULT_STORM_DBZ,
    DOMAIN,
)
from .coordinator import STATION_KINDS
from .geotiff import on_grid


def _notify_field(hass: HomeAssistant) -> SelectSelector:
    """Phones first, then groups and the other notify services."""
    names = [n for n in hass.services.async_services_for_domain("notify") if n != "send_message"]
    options = sorted(
        (f"notify.{n}" for n in names), key=lambda n: (not n.startswith("notify.mobile_app_"), n)
    )
    return SelectSelector(
        SelectSelectorConfig(
            options=options, multiple=True, custom_value=True, mode=SelectSelectorMode.DROPDOWN
        )
    )


def _alert_fields(hass: HomeAssistant) -> dict[vol.Marker, Any]:
    return {
        vol.Optional(CONF_NOTIFY): _notify_field(hass),
        vol.Required(CONF_NIGHT_START, default=DEFAULT_NIGHT_START): TimeSelector(),
        vol.Required(CONF_NIGHT_END, default=DEFAULT_NIGHT_END): TimeSelector(),
        vol.Required(CONF_LOUD_HAIL, default=True): BooleanSelector(),
    }


def _number(low: int, high: int, step: int, unit: str) -> NumberSelector:
    return NumberSelector(
        NumberSelectorConfig(
            min=low, max=high, step=step, unit_of_measurement=unit, mode=NumberSelectorMode.SLIDER
        )
    )


class HailWatchConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors = {}
        if user_input is not None:
            options = dict(user_input)
            location = options.pop(CONF_LOCATION)
            if on_grid(location[CONF_LATITUDE], location[CONF_LONGITUDE]):
                return self.async_create_entry(
                    title="Hail Watch", data={CONF_LOCATION: location}, options=options
                )
            errors[CONF_LOCATION] = "outside_radar"
        home = {CONF_LATITUDE: self.hass.config.latitude, CONF_LONGITUDE: self.hass.config.longitude}
        schema = vol.Schema(
            {vol.Required(CONF_LOCATION, default=home): LocationSelector(), **_alert_fields(self.hass)}
        )
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(schema, user_input),
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return HailWatchOptionsFlow()


class HailWatchOptionsFlow(OptionsFlow):
    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        schema = vol.Schema(
            {
                **_alert_fields(self.hass),
                vol.Optional(CONF_OPEN_PATH): TextSelector(),
                vol.Optional(CONF_WARNING): EntitySelector(
                    EntitySelectorConfig(domain=["binary_sensor", "sensor"])
                ),
                vol.Optional(CONF_STATION): EntitySelector(
                    EntitySelectorConfig(domain="sensor", device_class=list(STATION_KINDS), multiple=True)
                ),
                vol.Required(CONF_FORECAST_HAIL, default=DEFAULT_FORECAST_HAIL): _number(20, 90, 5, "%"),
                vol.Required(CONF_FORECAST_STORM, default=DEFAULT_FORECAST_STORM): _number(20, 90, 5, "%"),
                vol.Required(CONF_STORM_DBZ, default=DEFAULT_STORM_DBZ): _number(35, 55, 1, "dBZ"),
                vol.Required(CONF_HAIL_PROBABILITY, default=DEFAULT_HAIL_PROBABILITY): _number(
                    30, 90, 5, "%"
                ),
            }
        )
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(schema, self.config_entry.options),
        )

"""Constants for Hail Watch."""

from datetime import timedelta

DOMAIN = "hail_watch"
UPDATE_INTERVAL = timedelta(minutes=5)

CONF_NOTIFY = "notify_services"
CONF_NIGHT_START = "night_start"
CONF_NIGHT_END = "night_end"
CONF_LOUD_HAIL = "hail_wakes_at_night"
CONF_OPEN_PATH = "open_path"
CONF_STATION = "station_sensors"
CONF_WARNING = "warning_entity"
CONF_STORM_DBZ = "storm_dbz"
CONF_HAIL_PROBABILITY = "hail_probability"
CONF_FORECAST_HAIL = "forecast_hail"
CONF_FORECAST_STORM = "forecast_storm"

DEFAULT_NIGHT_START = "22:30:00"
DEFAULT_NIGHT_END = "07:00:00"
DEFAULT_STORM_DBZ = 45
DEFAULT_HAIL_PROBABILITY = 40
DEFAULT_FORECAST_HAIL = 40
DEFAULT_FORECAST_STORM = 60
NIGHT_HAIL_PROBABILITY = 50

RADAR_DOWN_AFTER = timedelta(hours=3)
RADAR_MAP = "https://radar.protezionecivile.it"
ATTRIBUTION = "Radar-DPC, Dipartimento della Protezione Civile (CC BY-SA 4.0); Open-Meteo (CC BY 4.0)"

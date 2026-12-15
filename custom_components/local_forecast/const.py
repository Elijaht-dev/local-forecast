"""Integration constants."""

DOMAIN = "local_forecast"
PANEL = "forecast-lab"
VERSION = "0.2.0-beta.1"
BASELINES = ("persistence", "previous-day", "previous-week")
MODELS = (
    "auto",
    "ridge",
    "seasonal",
    *BASELINES,
    "timestral-5m",
    "timestral-28m",
    "timestral-123m",
    "timestral-209m",
    "chronos-2",
)
WEATHER_FIELDS = (
    "temperature",
    "cloud_coverage",
    "humidity",
    "precipitation",
    "precipitation_probability",
    "wind_speed",
    "pressure",
    "uv_index",
)
DEFAULT_PROJECT = {
    "name": "",
    "target": "",
    "model": "auto",
    "strict": False,
    "expert": False,
    "weights": {"curve": 1},
    "tolerances": {},
    "window": "horizon",
    "threshold": None,
    "direction": "above",
    "minutes": 60,
    "step_minutes": 60,
    "horizon_hours": 48,
    "history_days": 28,
    "refresh_minutes": 60,
    "mode": "auto",
    "solar": False,
    "enabled": False,
    "inputs": [],
}

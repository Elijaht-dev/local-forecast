"""Project settings and stable references to HA entities."""

from copy import deepcopy
from math import isfinite

import probatio as vol
from homeassistant.core import HomeAssistant, valid_entity_id
from homeassistant.helpers import entity_registry as er
from homeassistant.util.unit_conversion import EnergyConverter, PowerConverter, TemperatureConverter

from .const import DEFAULT_PROJECT, DOMAIN, MODELS, WEATHER_FIELDS
from .objectives import OBJECTIVES, RATES


def entity_ref(hass: HomeAssistant, value: str, *, required: bool = True) -> str:
    if not value and not required:
        return ""
    registry_entry = er.async_get(hass).async_get(value)
    if registry_entry:
        if registry_entry.platform == DOMAIN:
            raise ValueError("Select a measured entity instead of a Local Forecast output")
        return registry_entry.id
    if not valid_entity_id(value) or hass.states.get(value) is None:
        raise ValueError(f"Entity {value!r} was not found")
    return value


def resolve(hass: HomeAssistant, ref: str) -> str:
    if not ref:
        return ""
    item = er.async_get(hass).async_get(ref)
    return item.entity_id if item else ref


INPUT = vol.Schema(
    {
        vol.Required("kind"): vol.In(("history", "weather", "solar", "attribute")),
        vol.Optional("entity", default=""): str,
        vol.Optional("entry_id", default=""): str,
        vol.Optional("attribute", default=""): str,
        vol.Optional("field", default="temperature"): str,
        vol.Optional("history_entity", default=""): str,
        vol.Optional("timestamp_key", default="datetime"): str,
        vol.Optional("value_key", default="value"): str,
    }
)
PROJECT = vol.Schema(
    {
        vol.Required("strict"): bool,
        vol.Required("expert"): bool,
        vol.Required("weights"): {vol.In(OBJECTIVES): vol.Coerce(float)},
        vol.Required("tolerances"): {vol.In(OBJECTIVES): vol.Coerce(float)},
        vol.Required("direction"): vol.In(("above", "below")),
        vol.Required("threshold"): vol.Any(None, vol.Coerce(float)),
        vol.Required("minutes"): vol.All(int, vol.Range(min=15, max=10080)),
        vol.Required("window"): vol.In(("horizon", "tomorrow")),
        vol.Required("name"): vol.All(str, vol.Length(min=1, max=80)),
        vol.Required("target"): str,
        vol.Required("model"): vol.In(MODELS),
        vol.Required("step_minutes"): vol.In((15, 60)),
        vol.Required("horizon_hours"): vol.All(int, vol.Range(min=1, max=168)),
        vol.Required("history_days"): vol.All(int, vol.Range(min=1, max=90)),
        vol.Required("refresh_minutes"): vol.All(int, vol.Range(min=15, max=1440)),
        vol.Required("mode"): vol.In(("auto", "measurement", "counter", "interval")),
        vol.Required("solar"): bool,
        vol.Required("enabled"): bool,
        vol.Required("inputs"): vol.All([INPUT], vol.Length(max=8)),
    }
)


def validate_project(hass: HomeAssistant, raw: dict) -> dict:
    data = PROJECT({**deepcopy(DEFAULT_PROJECT), **raw})
    data["name"] = data["name"].strip()
    if not data["name"]:
        raise ValueError("Enter a project name")
    data["target"] = entity_ref(hass, data["target"])
    target = hass.states.get(resolve(hass, data["target"]))
    if target is None or target.domain == "binary_sensor":
        raise ValueError("Select a numeric target entity")
    if target.state not in {"unknown", "unavailable"}:
        try:
            float(target.state)
        except ValueError as error:
            raise ValueError("Select a numeric target entity") from error
    weights = data["weights"]
    if not weights or not all(
        isfinite(x) and x > 0 for x in (*weights.values(), *data["tolerances"].values())
    ):
        raise ValueError("Choose positive weights and tolerances")
    if len(weights) > 1 and (not data["expert"] or not weights.keys() <= data["tolerances"].keys()):
        raise ValueError("Multiple objectives require expert mode and one tolerance per objective")
    if data["threshold"] is None and {"crossing", "duration"} & weights.keys():
        raise ValueError("Enter the threshold in the forecast unit")
    if data["threshold"] is not None and (
        not isfinite(data["threshold"])
        or data["minutes"] % data["step_minutes"]
        or data["minutes"] > data["horizon_hours"] * 60
    ):
        raise ValueError("Use a duration aligned to the interval and within the horizon")
    if (
        "total" in weights
        and target.attributes.get("unit_of_measurement") not in RATES
        and not data["solar"]
        and not (
            data["mode"] in ("counter", "interval")
            or (
                data["mode"] == "auto"
                and target.attributes.get("state_class") in ("total", "total_increasing")
            )
        )
    ):
        raise ValueError("A total requires a counter or a supported rate")
    if data["mode"] == "interval" and target.attributes.get("unit_of_measurement") not in {
        *EnergyConverter.VALID_UNITS,
        "L",
        "m³",
        "mL",
        "gal",
    }:
        raise ValueError("Interval amounts require energy or volume readings")
    if data["solar"]:
        unit = target.attributes.get("unit_of_measurement")
        if unit not in EnergyConverter.VALID_UNITS and unit not in PowerConverter.VALID_UNITS:
            raise ValueError("Solar targets need a supported power or energy unit")
    for item in data["inputs"]:
        kind = item["kind"]
        if kind != "solar":
            item["entity"] = entity_ref(hass, item["entity"])
        if item["history_entity"]:
            item["history_entity"] = entity_ref(hass, item["history_entity"])
        if kind == "weather" and (
            not resolve(hass, item["entity"]).startswith("weather.")
            or item["field"] not in WEATHER_FIELDS
        ):
            raise ValueError("Select a weather entity and a supported hourly field")
        if kind == "solar":
            entry = hass.config_entries.async_get_entry(item["entry_id"])
            if not entry or entry.domain != "forecast_solar":
                raise ValueError("Select an existing Forecast.Solar entry")
        if kind == "attribute" and not all(
            item[key] for key in ("attribute", "timestamp_key", "value_key")
        ):
            raise ValueError("Provide the array attribute and the timestamp/value keys")
    if len({tuple(item.items()) for item in data["inputs"]}) != len(data["inputs"]):
        raise ValueError("Remove the duplicate inputs")
    return data


def display_project(hass: HomeAssistant, data: dict) -> dict:
    result = deepcopy(data)
    result["target"] = resolve(hass, data["target"])
    for item in result["inputs"]:
        item["entity"] = resolve(hass, item["entity"])
        item["history_entity"] = resolve(hass, item["history_entity"])
    return result


def convert(value: float, source: str | None, target: str | None) -> float | None:
    if source == target:
        return value
    for factors in (
        {"L": 1, "m³": 1000, "mL": 0.001},
        {"L/h": 1, "m³/h": 1000, "L/min": 60, "L/s": 3600},
    ):
        if source in factors and target in factors:
            return value * factors[source] / factors[target]
    for converter in (PowerConverter, EnergyConverter, TemperatureConverter):
        if source in converter.VALID_UNITS and target in converter.VALID_UNITS:
            return converter.convert(value, source, target)
    return None

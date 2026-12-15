"""Scalar forecast entities."""

from time import time

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory, UnitOfEnergy, UnitOfPower
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import DOMAIN
from .history import utc
from .runtime import Project


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    project = hass.data[DOMAIN].projects[entry.entry_id]
    entities = [
        ForecastSensor(project, "next", "Next interval"),
        ForecastSensor(project, "status", "Status"),
    ]
    if project.settings["solar"]:
        entities.extend(
            (
                ForecastSensor(
                    project,
                    "today_remaining",
                    "Remaining solar production today",
                    UnitOfEnergy.WATT_HOUR,
                    SensorDeviceClass.ENERGY,
                ),
                ForecastSensor(
                    project,
                    "tomorrow",
                    "Solar production tomorrow",
                    UnitOfEnergy.WATT_HOUR,
                    SensorDeviceClass.ENERGY,
                ),
                ForecastSensor(
                    project,
                    "peak",
                    "Forecast peak power",
                    UnitOfPower.WATT,
                    SensorDeviceClass.POWER,
                ),
                ForecastSensor(
                    project, "peak_time", "Forecast peak time", None, SensorDeviceClass.TIMESTAMP
                ),
            )
        )
    settings = project.settings
    weights = settings.get("weights", {"curve": 1})
    events = settings.get("threshold") is not None
    for key, label in (
        ("minimum", "Forecast minimum"),
        ("maximum", "Forecast maximum"),
        ("total", "Forecast total"),
        ("peak_at", "Window peak time"),
        ("duration", "Time in condition"),
        ("longest", "Longest continuous window"),
        ("crossing", "First crossing"),
        ("next_start", "Next compatible start"),
        ("event", "Threshold status"),
        ("model", "Effective model"),
        ("runtime", "Calculation time"),
        ("mae", "Mean absolute error"),
    ):
        if key in ("duration", "longest", "crossing", "next_start", "event") and not events:
            continue
        if key == "total" and "total" not in weights and not settings["solar"]:
            from .dataset import source_for
            from .objectives import RATES

            try:
                source = source_for(hass, project.target, settings["mode"])
            except ValueError:
                continue
            if not source.counter and source.unit not in RATES:
                continue
        unit = {"duration": "min", "longest": "min", "runtime": "s"}.get(key)
        kind = SensorDeviceClass.TIMESTAMP if key in ("crossing", "next_start", "peak_at") else None
        enabled = (
            key in weights
            or key == "peak_at"
            and "peak" in weights
            or key in ("next_start", "event")
        )
        entities.append(ForecastSensor(project, key, label, unit, kind, enabled))
    async_add_entities(entities)


class ForecastSensor(SensorEntity):
    _attr_should_poll = False
    _attr_has_entity_name = True

    def __init__(
        self, project: Project, key: str, name: str, unit=None, device_class=None, enabled=True
    ) -> None:
        self.project = project
        self._attr_entity_registry_enabled_default = enabled
        self.key = key
        self._attr_unique_id = f"{project.id}_{key}"
        self._attr_name = name
        self._attr_native_unit_of_measurement = unit
        self._attr_device_class = device_class
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, project.id)}, name=project.settings["name"]
        )
        if key in ("status", "model", "runtime", "mae", "event"):
            self._attr_entity_category = EntityCategory.DIAGNOSTIC
            self._attr_icon = "mdi:chart-timeline-variant"
        elif device_class != SensorDeviceClass.TIMESTAMP:
            self._attr_suggested_display_precision = 2

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if self.key == "mae":
            self.project.track_accuracy = True
        self.async_on_remove(self.project.listen(self.async_write_ha_state))

    @property
    def available(self) -> bool:
        return self.key == "status" or (self.project.usable and self.native_value is not None)

    @property
    def native_unit_of_measurement(self):
        if self.key == "total":
            return self.project.summary().get("total_unit")
        if self.key in ("next", "minimum", "maximum", "mae") and (result := self.project.current):
            return result["unit"] or None
        return self._attr_native_unit_of_measurement

    @property
    def native_value(self):
        if self.key == "status":
            return self.project.status
        if not self.project.usable:
            return None
        result = self.project.current
        if self.key == "next":
            now = time()
            return next(
                (
                    point["value"]
                    for point in result["points"]
                    if point["start"] + result["step_minutes"] * 60 > now
                ),
                None,
            )
        if self.key in ("model", "runtime", "mae"):
            return {
                "model": result["model"],
                "runtime": result.get("runtime_seconds"),
                "mae": self.project.published_mae,
            }[self.key]
        if self.key not in ("today_remaining", "tomorrow", "peak", "peak_time"):
            value = self.project.summary().get("peak" if self.key == "peak_at" else self.key)
            if value is not None and self._attr_device_class == SensorDeviceClass.TIMESTAMP:
                return utc(value)
            return value
        solar = self.project.solar_view(result)
        if self.key in ("peak", "peak_time"):
            peak = solar["peak"]
            if not peak:
                return None
            return peak["watts"] if self.key == "peak" else utc(peak["start"])
        total = solar[self.key]
        return total["wh"] if total["complete"] else None

    @property
    def extra_state_attributes(self):
        result = self.project.current
        attributes = {
            "forecast_status": self.project.status,
            "forecast_nominal": self.project.nominal,
            "forecast_reason": self.project.reason,
        }
        if result:
            attributes.update(
                {
                    "publication_id": result["id"],
                    "model": result["model"],
                    "issued_at": utc(result["issued_at"]).isoformat(),
                    "interval_minutes": result["step_minutes"],
                    "forecast_until": utc(
                        result["points"][-1]["start"] + result["step_minutes"] * 60
                    ).isoformat(),
                }
            )
        return attributes

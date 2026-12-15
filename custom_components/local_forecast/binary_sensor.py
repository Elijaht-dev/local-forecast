"""Whether a complete configured window can still start now."""

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.helpers.device_registry import DeviceInfo

from .const import DOMAIN


async def async_setup_entry(hass, entry, async_add_entities):
    project = hass.data[DOMAIN].projects[entry.entry_id]
    if project.settings.get("threshold") is not None:
        async_add_entities([WindowSensor(project)])


class WindowSensor(BinarySensorEntity):
    _attr_has_entity_name = True
    _attr_name = "Can start now"
    _attr_icon = "mdi:calendar-clock"

    def __init__(self, project):
        self.project = project
        self._attr_unique_id = f"{project.id}_can_start"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, project.id)}, name=project.settings["name"]
        )

    async def async_added_to_hass(self):
        self.async_on_remove(self.project.listen(self.async_write_ha_state))

    @property
    def is_on(self):
        return self.project.summary().get("can_start")

    @property
    def available(self):
        return self.is_on is not None

    @property
    def extra_state_attributes(self):
        return {"forecast_nominal": self.project.nominal, "forecast_reason": self.project.reason}

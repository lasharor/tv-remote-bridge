"""Diagnostic sensor that shows the pairing PIN on the device page."""

from __future__ import annotations

from homeassistant.components.sensor import SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .backend import describe
from .const import CONF_ENTITY, CONF_NAME, CONF_PIN, DOMAIN


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    async_add_entities([PairingPinSensor(entry), ControlMethodSensor(hass, entry)])


class PairingPinSensor(SensorEntity):
    """The PIN to enter on the iPhone or Watch when pairing."""

    _attr_has_entity_name = True
    _attr_name = "Pairing PIN"
    _attr_icon = "mdi:key-variant"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, entry: ConfigEntry) -> None:
        self._attr_unique_id = f"{entry.entry_id}_pairing_pin"
        self._attr_native_value = entry.data[CONF_PIN]
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=entry.data[CONF_NAME],
            manufacturer="TV Remote Bridge",
            model="Virtual remote receiver",
        )


class ControlMethodSensor(PairingPinSensor):
    """Which brand-specific method is used to send navigation keys."""

    _attr_name = "Control method"
    _attr_icon = "mdi:remote-tv"

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        super().__init__(entry)
        self._attr_unique_id = f"{entry.entry_id}_control_method"
        self._attr_native_value = describe(hass, entry.data[CONF_ENTITY])

"""TV Remote Bridge: lets the iPhone and Watch remote control any Home Assistant TV."""

from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr


from .controller import RemoteController

PLATFORMS = [Platform.SENSOR]

type FakeAppleTVConfigEntry = ConfigEntry[RemoteController]


async def async_setup_entry(hass: HomeAssistant, entry: FakeAppleTVConfigEntry) -> bool:
    package_logger = logging.getLogger(__package__)
    if package_logger.getEffectiveLevel() > logging.INFO:  # keep start-up lines visible; never override a debug setting
        package_logger.setLevel(logging.INFO)
    controller = RemoteController(hass, entry)
    await controller.async_start()
    entry.runtime_data = controller
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    _refresh_device_info(hass, entry)
    return True


def _refresh_device_info(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Home Assistant keeps the first manufacturer/model it saw, so bring an older device up to date."""
    registry = dr.async_get(hass)
    for device in dr.async_entries_for_config_entry(registry, entry.entry_id):
        if (device.manufacturer, device.model) != ("TV Remote Bridge", "Virtual remote receiver"):
            registry.async_update_device(device.id, manufacturer="TV Remote Bridge", model="Virtual remote receiver")

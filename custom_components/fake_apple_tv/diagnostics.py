"""Diagnostics download: what a bug report needs, without the PIN, names, addresses or identifiers."""

from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.loader import async_get_integration

from .backend import describe, platform_of
from .const import CONF_ENTITY, CONF_INPUTS, CONF_NAME, CONF_PIN, CONF_WOL_BROADCAST, CONF_WOL_MAC, DOMAIN

# Never leave the machine: the pairing PIN, the TV's, phone's, entity and input names,
# network addresses and ids.
TO_REDACT = {
    CONF_PIN, CONF_NAME, CONF_ENTITY, CONF_INPUTS, CONF_WOL_MAC, CONF_WOL_BROADCAST,
    "title", "unique_id", "entry_id", "peer", "mac", "ip", "ip_address", "host", "device_id", "uid",
}

HANDSHAKE_STEPS = 14  # the last steps of each connection, as in the log line on disconnect


def _step(label: str) -> str:
    """The kind of a handshake step ("-> _i", "systemInfo content"), never the values after it."""
    return " ".join(label.split(" ")[:2])


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: ConfigEntry) -> dict[str, Any]:
    entity_id = entry.data[CONF_ENTITY]
    state = hass.states.get(entity_id)
    integration = await async_get_integration(hass, DOMAIN)
    controller = getattr(entry, "runtime_data", None)

    clients = []
    for client in list(getattr(controller, "clients", ())):
        transport = getattr(client, "transport", None)
        clients.append({
            "model": getattr(client, "model", None),
            "connected": transport is not None and not transport.is_closing(),
            "session_started": bool(getattr(client, "session_started", False)),
            "handshake": [_step(s) for s in getattr(client, "seen", [])[-HANDSHAKE_STEPS:]],
        })

    return async_redact_data({
        "integration_version": str(integration.version),
        "entry": {"data": dict(entry.data), "options": dict(entry.options)},
        "control_method": describe(hass, entity_id),
        "media_player": {
            "platform": platform_of(hass, entity_id),
            "state": state.state if state else None,
            "attribute_names": sorted(state.attributes) if state else [],  # names only, never values
        },
        "clients": {
            "open_sessions": sum(1 for c in clients if c["connected"] and c["session_started"]),
            "connections": clients,
        },
    }, TO_REDACT)

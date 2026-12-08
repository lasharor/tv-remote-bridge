"""Make the modules importable without Home Assistant installed."""

import sys
import types
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "custom_components" / "fake_apple_tv"))


def _redact(data, to_redact):  # same behaviour as Home Assistant's async_redact_data
    if isinstance(data, dict):
        return {k: "**REDACTED**" if k in to_redact else _redact(v, to_redact) for k, v in data.items()}
    if isinstance(data, list):
        return [_redact(v, to_redact) for v in data]
    return data


def _stub_homeassistant() -> None:
    """Stand in for the Home Assistant names the integration imports, when HA is not installed.

    All stand-ins live here: a test module that adds its own would collide with these.
    """
    try:
        import homeassistant.core  # noqa: F401
        return
    except ImportError:
        pass

    def module(name: str, **attrs) -> types.ModuleType:
        mod = sys.modules[name] = types.ModuleType(name)
        mod.__dict__.update(attrs)
        parent, _, child = name.rpartition(".")
        if parent:
            setattr(sys.modules[parent], child, mod)
        return mod

    module("homeassistant")
    module("homeassistant.core", HomeAssistant=type("HomeAssistant", (), {}))
    module("homeassistant.config_entries", ConfigEntry=object)
    module("homeassistant.exceptions",
           HomeAssistantError=type("HomeAssistantError", (Exception,), {}),
           ConfigEntryNotReady=type("ConfigEntryNotReady", (Exception,), {}))
    module("homeassistant.loader", async_get_integration=None)
    module("homeassistant.components")
    module("homeassistant.components.network")
    module("homeassistant.components.zeroconf")
    module("homeassistant.components.diagnostics", async_redact_data=_redact)
    module("homeassistant.helpers")
    module("homeassistant.helpers.device_registry", CONNECTION_NETWORK_MAC="mac",
           async_get=lambda hass: hass.device_registry)
    module("homeassistant.helpers.entity_registry",
           async_get=lambda hass: hass.registry,
           async_entries_for_device=lambda reg, device_id: [
               e for e in reg.entities.values() if e.device_id == device_id
           ])


_stub_homeassistant()

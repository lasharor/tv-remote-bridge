"""Make the Home Assistant independent modules importable on their own."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "custom_components" / "fake_apple_tv"))


def _stub_homeassistant() -> None:
    """backend.py imports a few Home Assistant names; stub them when HA is not installed."""
    try:
        import homeassistant.core  # noqa: F401
        import homeassistant.helpers.entity_registry  # noqa: F401
        return
    except ImportError:
        pass
    import types

    ha = types.ModuleType("homeassistant")
    core = types.ModuleType("homeassistant.core")
    core.HomeAssistant = type("HomeAssistant", (), {})
    helpers = types.ModuleType("homeassistant.helpers")
    er = types.ModuleType("homeassistant.helpers.entity_registry")
    er.async_get = lambda hass: hass.registry
    er.async_entries_for_device = lambda reg, device_id: [
        e for e in reg.entities.values() if e.device_id == device_id
    ]
    ha.core, ha.helpers = core, helpers
    helpers.entity_registry = er
    sys.modules.update({
        "homeassistant": ha,
        "homeassistant.core": core,
        "homeassistant.helpers": helpers,
        "homeassistant.helpers.entity_registry": er,
    })


_stub_homeassistant()

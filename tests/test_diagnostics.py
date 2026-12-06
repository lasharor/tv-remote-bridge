"""Tests for the diagnostics download: what it contains, and that nothing private is in it."""

from __future__ import annotations

import asyncio
import importlib
import importlib.util
import json
import sys
import types
from types import SimpleNamespace

import pytest

from pathlib import Path

REDACTED = "**REDACTED**"
PKG_DIR = Path(__file__).parent.parent / "custom_components" / "fake_apple_tv"


def _module(name: str, **attrs) -> types.ModuleType:
    mod = types.ModuleType(name)
    mod.__dict__.update(attrs)
    sys.modules[name] = mod
    return mod


class HomeAssistantError(Exception):
    pass


def _install_stubs() -> None:
    """Small stand-ins for the Home Assistant modules the integration imports, when it is not installed."""
    if importlib.util.find_spec("homeassistant") is not None:
        return

    def async_redact_data(data, to_redact):  # same behaviour as Home Assistant's helper
        if isinstance(data, dict):
            return {k: REDACTED if k in to_redact else async_redact_data(v, to_redact) for k, v in data.items()}
        if isinstance(data, (list, tuple)):
            return [async_redact_data(v, to_redact) for v in data]
        return data

    _module("homeassistant")
    _module("homeassistant.components", network=None, zeroconf=None)
    _module("homeassistant.components.network")
    _module("homeassistant.components.zeroconf")
    _module("homeassistant.components.diagnostics", async_redact_data=async_redact_data)
    _module("homeassistant.config_entries", ConfigEntry=object)
    _module("homeassistant.core", HomeAssistant=object)
    _module("homeassistant.loader", async_get_integration=None)
    _module("homeassistant.exceptions", HomeAssistantError=HomeAssistantError, ConfigEntryNotReady=Exception)
    dr = _module("homeassistant.helpers.device_registry", CONNECTION_NETWORK_MAC="mac")
    er = _module("homeassistant.helpers.entity_registry")
    _module("homeassistant.helpers", device_registry=dr, entity_registry=er)
    if importlib.util.find_spec("zeroconf") is None:
        _module("zeroconf")
        _module("zeroconf.asyncio", AsyncServiceInfo=object)


_install_stubs()
# Load the integration as a package without running its __init__.
pkg = types.ModuleType("fat_diag_under_test")
pkg.__path__ = [str(PKG_DIR)]
sys.modules["fat_diag_under_test"] = pkg
diag = importlib.import_module("fat_diag_under_test.diagnostics")
const = importlib.import_module("fat_diag_under_test.const")
ENTITY = "media_player.lg_tv"

PIN = "123-45-678"
TV_NAME = "Living room secret TV"
MAC = "AA:BB:CC:DD:EE:FF"
BROADCAST = "192.168.77.255"
PHONE_IP = "10.9.8.7"
ENTRY_ID = "entry-id-0123456789"


class FakeHass:
    def __init__(self, state: str | None = "on", **attributes) -> None:
        self._state = None if state is None else SimpleNamespace(state=state, attributes=attributes)
        self.states = SimpleNamespace(get=lambda entity_id: self._state)


class Transport:
    def __init__(self, closing=False):
        self._closing = closing

    def is_closing(self):
        return self._closing


def client(model, started, closing=False, seen=()):
    return SimpleNamespace(model=model, session_started=started, transport=Transport(closing), seen=list(seen),
                           peer=PHONE_IP, device_name=TV_NAME)


@pytest.fixture
def setup(monkeypatch):
    hass = FakeHass("on", source="HDMI 1 secret input name", volume_level=0.4, friendly_name=TV_NAME)

    async def get_integration(h, domain):
        return SimpleNamespace(version="0.3.0")

    monkeypatch.setattr(diag, "async_get_integration", get_integration)
    ent = SimpleNamespace(platform="webostv")
    backend = importlib.import_module("fat_diag_under_test.backend")
    monkeypatch.setattr(backend, "er", SimpleNamespace(async_get=lambda h: SimpleNamespace(async_get=lambda e: ent)))

    clients = [client("iPhone15,2", True, seen=["encryption on", "-> E_OPACK", f"-> _i t=2 x=9 {PHONE_IP}",
                                                 "systemInfo content keys=['name', 'model']"]),
               client("Watch7,1", False), client("iPad14,3", True, closing=True)]
    controller = SimpleNamespace(clients=clients)
    entry = SimpleNamespace(
        entry_id=ENTRY_ID, title=TV_NAME, unique_id=ENTRY_ID, runtime_data=controller,
        data={const.CONF_ENTITY: ENTITY, const.CONF_NAME: TV_NAME, const.CONF_PIN: PIN},
        options={const.CONF_WOL_MAC: MAC, const.CONF_WOL_BROADCAST: BROADCAST,
                 const.CONF_POWER_BUTTON: const.POWER_TOGGLE, const.CONF_WAKE_METHOD: const.WAKE_WOL},
    )
    return hass, entry


def collect(setup):
    hass, entry = setup
    return asyncio.run(diag.async_get_config_entry_diagnostics(hass, entry))


def test_nothing_private_is_in_the_file(setup):
    text = json.dumps(collect(setup))
    for secret in (PIN, TV_NAME, MAC, BROADCAST, PHONE_IP, ENTRY_ID, "secret input name"):
        assert secret not in text, f"{secret!r} leaked into the diagnostics"


def test_the_private_fields_are_replaced_not_dropped(setup):
    out = collect(setup)
    assert out["entry"]["data"][const.CONF_PIN] == REDACTED
    assert out["entry"]["data"][const.CONF_NAME] == REDACTED
    assert out["entry"]["options"][const.CONF_WOL_MAC] == REDACTED
    assert out["entry"]["options"][const.CONF_WOL_BROADCAST] == REDACTED


def test_the_useful_facts_are_kept(setup):
    out = collect(setup)
    assert out["integration_version"] == "0.3.0"
    assert out["entry"]["data"][const.CONF_ENTITY] == ENTITY
    assert out["entry"]["options"][const.CONF_POWER_BUTTON] == const.POWER_TOGGLE
    assert out["entry"]["options"][const.CONF_WAKE_METHOD] == const.WAKE_WOL
    assert out["media_player"]["platform"] == "webostv"
    assert out["media_player"]["state"] == "on"
    assert out["control_method"]


def test_attributes_are_listed_by_name_only(setup):
    out = collect(setup)
    assert out["media_player"]["attribute_names"] == ["friendly_name", "source", "volume_level"]


def test_clients_show_models_and_how_many_sessions_are_open(setup):
    out = collect(setup)["clients"]
    assert sorted(c["model"] for c in out["connections"]) == ["Watch7,1", "iPad14,3", "iPhone15,2"]
    assert out["open_sessions"] == 1  # the iPhone: the watch has no session, the iPad's connection is closing


def test_handshake_steps_keep_the_kind_of_step_but_not_its_values(setup):
    out = collect(setup)["clients"]["connections"]
    steps = next(c["handshake"] for c in out if c["model"] == "iPhone15,2")
    assert steps == ["encryption on", "-> E_OPACK", "-> _i", "systemInfo content"]


def test_only_the_last_handshake_steps_are_kept(setup):
    hass, entry = setup
    entry.runtime_data.clients = [client("iPhone15,2", True, seen=[f"step{i} x" for i in range(40)])]
    steps = collect(setup)["clients"]["connections"][0]["handshake"]
    assert len(steps) == diag.HANDSHAKE_STEPS and steps[-1] == "step39 x"


def test_a_missing_media_player_and_no_controller_still_produce_a_file(setup):
    hass, entry = setup
    hass._state = None
    del entry.runtime_data
    out = collect(setup)
    assert out["media_player"]["state"] is None and out["media_player"]["attribute_names"] == []
    assert out["clients"] == {"open_sessions": 0, "connections": []}

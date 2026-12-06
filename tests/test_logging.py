"""The verbose-logging switch: quiet by default, connection and button lines at INFO when it is on."""

from __future__ import annotations

import asyncio
import importlib
import importlib.util
import logging
import sys
import types
from pathlib import Path
from types import SimpleNamespace

import pytest

PKG_DIR = Path(__file__).parent.parent / "custom_components" / "fake_apple_tv"


def _module(name: str, **attrs) -> types.ModuleType:
    mod = types.ModuleType(name)
    mod.__dict__.update(attrs)
    sys.modules[name] = mod
    return mod


def _install_stubs() -> None:
    """Small stand-ins for the Home Assistant modules the controller imports, when it is not installed."""
    if importlib.util.find_spec("homeassistant") is not None:
        return

    class HomeAssistantError(Exception):
        pass

    _module("homeassistant")
    _module("homeassistant.components", network=None, zeroconf=None)
    _module("homeassistant.components.network")
    _module("homeassistant.components.zeroconf")
    _module("homeassistant.config_entries", ConfigEntry=object)
    _module("homeassistant.core", HomeAssistant=object)
    _module("homeassistant.exceptions", HomeAssistantError=HomeAssistantError, ConfigEntryNotReady=Exception)
    dr = _module("homeassistant.helpers.device_registry", CONNECTION_NETWORK_MAC="mac")
    er = _module("homeassistant.helpers.entity_registry")
    _module("homeassistant.helpers", device_registry=dr, entity_registry=er)
    if importlib.util.find_spec("zeroconf") is None:
        _module("zeroconf")
        _module("zeroconf.asyncio", AsyncServiceInfo=object)


_install_stubs()
pkg = types.ModuleType("fat_log_under_test")
pkg.__path__ = [str(PKG_DIR)]
sys.modules["fat_log_under_test"] = pkg
ctrl = importlib.import_module("fat_log_under_test.controller")
proto = importlib.import_module("fat_log_under_test.protocol")
const = importlib.import_module("fat_log_under_test.const")

SEED = bytes(range(32))
ENTITY = "media_player.tv"


class Transport:
    def get_extra_info(self, name):
        return ("10.0.0.5", 4000) if name == "peername" else None

    def close(self):
        pass

    def is_closing(self):
        return False


def make_controller(**options):
    entry = SimpleNamespace(data={const.CONF_ENTITY: ENTITY}, options=options, title="TV", entry_id="e1")
    hass = SimpleNamespace(states=SimpleNamespace(get=lambda e: SimpleNamespace(state="off", attributes={})),
                           services=None)
    return ctrl.RemoteController(hass, entry)


def lines(caplog, logger_name):
    return [r for r in caplog.records if r.name == logger_name]


# --- the controller decides the level from the option --------------------------------------

def test_the_level_is_debug_by_default_and_info_when_verbose_is_on():
    assert make_controller().log_level() == logging.DEBUG
    assert make_controller(**{const.CONF_VERBOSE: False}).log_level() == logging.DEBUG
    assert make_controller(**{const.CONF_VERBOSE: True}).log_level() == logging.INFO


def test_changing_the_option_applies_to_the_next_line_without_a_restart():
    c = make_controller()
    assert c.log_level() == logging.DEBUG
    c.entry.options = {const.CONF_VERBOSE: True}
    assert c.log_level() == logging.INFO


# --- a connection logs at DEBUG until the switch is on -----------------------------------

def new_protocol(controller=None):
    p = proto.CompanionProtocol("TV", "1234", "UID", SEED, lambda name: None)
    if controller is not None:
        p.level_fn = controller.log_level
    return p


def connect_and_close(p):
    async def go():
        p.connection_made(Transport())
        for i in range(30):
            p._note(f"step{i}")
        p.connection_lost(None)

    asyncio.run(go())


def test_a_protocol_on_its_own_logs_connection_lines_at_debug(caplog):
    caplog.set_level(logging.DEBUG, logger=proto.__name__)
    connect_and_close(new_protocol())
    recs = lines(caplog, proto.__name__)
    assert recs and {r.levelno for r in recs} == {logging.DEBUG}


def test_with_the_switch_off_a_session_has_no_info_lines_from_the_protocol(caplog):
    caplog.set_level(logging.DEBUG, logger=proto.__name__)
    connect_and_close(new_protocol(make_controller()))
    assert [r for r in lines(caplog, proto.__name__) if r.levelno >= logging.INFO] == []


def test_with_the_switch_on_the_connection_and_handshake_lines_appear_at_info(caplog):
    caplog.set_level(logging.INFO, logger=proto.__name__)
    connect_and_close(new_protocol(make_controller(**{const.CONF_VERBOSE: True})))
    text = "\n".join(r.getMessage() for r in lines(caplog, proto.__name__))
    assert "connected" in text and "step0" in text and "disconnected" in text
    assert all(r.levelno == logging.INFO for r in lines(caplog, proto.__name__))


def test_at_the_default_info_level_the_quiet_default_shows_nothing_from_the_protocol(caplog):
    caplog.set_level(logging.INFO, logger=proto.__name__)  # what Home Assistant shows for the integration
    connect_and_close(new_protocol(make_controller()))
    assert lines(caplog, proto.__name__) == []


# --- button presses --------------------------------------------------------------------

def press(controller):
    controller.entry.async_create_background_task = lambda hass, coro, name: coro.close()
    controller.on_button("Up")


def test_a_button_press_is_logged_at_debug_by_default_and_info_when_verbose(caplog):
    caplog.set_level(logging.DEBUG, logger=ctrl.__name__)
    press(make_controller())
    quiet = [r for r in lines(caplog, ctrl.__name__) if "button Up" in r.getMessage()]
    assert [r.levelno for r in quiet] == [logging.DEBUG]

    caplog.clear()
    press(make_controller(**{const.CONF_VERBOSE: True}))
    loud = [r for r in lines(caplog, ctrl.__name__) if "button Up" in r.getMessage()]
    assert [r.levelno for r in loud] == [logging.INFO]


def test_warnings_stay_visible_whatever_the_switch(caplog):
    caplog.set_level(logging.WARNING, logger=ctrl.__name__)
    c = make_controller()

    async def boom(name):
        raise ctrl.HomeAssistantError("nope")

    c._press_locked = boom
    asyncio.run(c._press("Up"))
    assert [r.levelno for r in lines(caplog, ctrl.__name__)] == [logging.WARNING]

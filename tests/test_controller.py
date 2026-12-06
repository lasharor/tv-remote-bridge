"""Tests for the button logic in controller.py.

Home Assistant is not needed: when it is not installed, small stand-ins for the few
modules the controller imports are used, and `hass` is a fake that records service
calls. No socket is opened: `socket.socket` is replaced wherever a packet could be sent.
"""

from __future__ import annotations

import asyncio
import importlib
import importlib.util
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
    """Stand in for Home Assistant and zeroconf when they are not installed."""
    if importlib.util.find_spec("homeassistant") is not None:
        return

    class HomeAssistantError(Exception):
        pass

    class ConfigEntryNotReady(Exception):
        pass

    _module("homeassistant")
    _module("homeassistant.components", network=None, zeroconf=None)
    _module("homeassistant.components.network")
    _module("homeassistant.components.zeroconf")
    _module("homeassistant.config_entries", ConfigEntry=object)
    _module("homeassistant.core", HomeAssistant=object)
    _module("homeassistant.exceptions", HomeAssistantError=HomeAssistantError,
            ConfigEntryNotReady=ConfigEntryNotReady)
    dr = _module("homeassistant.helpers.device_registry", CONNECTION_NETWORK_MAC="mac")
    er = _module("homeassistant.helpers.entity_registry")
    _module("homeassistant.helpers", device_registry=dr, entity_registry=er)
    if importlib.util.find_spec("zeroconf") is None:
        _module("zeroconf")
        _module("zeroconf.asyncio", AsyncServiceInfo=object)


_install_stubs()
# Load the controller as part of a package, without running the package's __init__.
pkg = types.ModuleType("fat_under_test")
pkg.__path__ = [str(PKG_DIR)]
sys.modules["fat_under_test"] = pkg
ctrl = importlib.import_module("fat_under_test.controller")
const = importlib.import_module("fat_under_test.const")
HomeAssistantError = ctrl.HomeAssistantError

ENTITY = "media_player.lg_tv"
MAC = "AA:BB:CC:DD:EE:FF"


class FakeServices:
    """Records every service call; `fail` makes the named services raise."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str, dict]] = []
        self.fail: set[str] = set()

    async def async_call(self, domain, service, data, blocking=False):
        self.calls.append((domain, service, dict(data)))
        if service in self.fail:
            raise HomeAssistantError(f"{service} not supported")


class FakeHass:
    def __init__(self, state: str | None = "on", **attributes) -> None:
        self.services = FakeServices()
        self._state = None if state is None else SimpleNamespace(state=state, attributes=attributes)
        self.states = SimpleNamespace(get=lambda entity_id: self._state)

    @property
    def called(self) -> list[tuple[str, str]]:
        return [(d, s) for d, s, _ in self.services.calls]


class FakeSocket:
    """Stands in for socket.socket: collects the packets instead of sending them."""

    sent: list[tuple[bytes, tuple[str, int]]] = []

    def __init__(self, *args, **kwargs) -> None:
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def setsockopt(self, *args):
        pass

    def sendto(self, data, addr):
        FakeSocket.sent.append((data, addr))


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    FakeSocket.sent = []
    # Replace the controller's own reference, not the global socket module asyncio relies on.
    shim = SimpleNamespace(socket=FakeSocket, AF_INET=0, SOCK_DGRAM=0, SOL_SOCKET=0, SO_BROADCAST=0)
    monkeypatch.setattr(ctrl, "socket", shim)


def make(hass: FakeHass, **options) -> "ctrl.RemoteController":
    entry = SimpleNamespace(data={const.CONF_ENTITY: ENTITY}, options=options, title="Living room",
                            entry_id="abc12345")
    return ctrl.RemoteController(hass, entry)


async def press(controller, name: str) -> None:
    await controller._press(name)


def run(coro):
    return asyncio.run(coro)


def expected_packet(mac: str) -> bytes:
    return b"\xff" * 6 + bytes.fromhex(mac.replace(":", "")) * 16


# --- the wake-on-LAN packet ----------------------------------------------------------

def test_send_wol_builds_the_magic_packet_for_the_mac_and_goes_to_the_broadcast_address():
    ctrl.send_wol("aa-bb-cc-dd-ee-ff", "192.168.1.255")
    assert FakeSocket.sent
    for data, (host, port) in FakeSocket.sent:
        assert data == expected_packet(MAC)
        assert len(data) == 102
        assert host == "192.168.1.255"
    assert {port for _, (_, port) in FakeSocket.sent} == {9, 7}


def test_send_wol_defaults_to_the_default_broadcast_address():
    ctrl.send_wol(MAC)
    assert {host for _, (host, _) in FakeSocket.sent} == {const.DEFAULT_BROADCAST}


# --- the power button (iOS sends PageDown) -------------------------------------------

POWER_CASES = [
    # action, TV on?, expect turn_off, expect wake
    (const.POWER_TOGGLE, True, True, False),
    (const.POWER_TOGGLE, False, False, True),
    (const.POWER_OFF_ONLY, True, True, False),
    (const.POWER_OFF_ONLY, False, False, False),
    (const.POWER_WAKE_ONLY, True, False, False),
    (const.POWER_WAKE_ONLY, False, False, True),
    (const.POWER_IGNORE, True, False, False),
    (const.POWER_IGNORE, False, False, False),
]


@pytest.mark.parametrize("action,is_on,turn_off,wake", POWER_CASES)
def test_power_button(action, is_on, turn_off, wake):
    hass = FakeHass("on" if is_on else "off")
    c = make(hass, **{const.CONF_POWER_BUTTON: action, const.CONF_WAKE_METHOD: const.WAKE_SERVICE})
    run(press(c, "PageDown"))
    assert (("media_player", "turn_off") in hass.called) is turn_off
    assert (("media_player", "turn_on") in hass.called) is wake


@pytest.mark.parametrize("off_state", ["off", "unavailable", "standby"])
def test_every_off_like_state_counts_as_off(off_state):
    hass = FakeHass(off_state)
    run(press(make(hass, **{const.CONF_WAKE_METHOD: const.WAKE_SERVICE}), "PageDown"))
    assert hass.called == [("media_player", "turn_on")]


def test_a_missing_entity_counts_as_off():
    hass = FakeHass(None)
    run(press(make(hass, **{const.CONF_WAKE_METHOD: const.WAKE_SERVICE}), "PageDown"))
    assert hass.called == [("media_player", "turn_on")]


def test_the_power_button_defaults_to_toggle():
    on, off = FakeHass("on"), FakeHass("off")
    run(press(make(on, **{const.CONF_WAKE_METHOD: const.WAKE_SERVICE}), "PageDown"))
    run(press(make(off, **{const.CONF_WAKE_METHOD: const.WAKE_SERVICE}), "PageDown"))
    assert on.called == [("media_player", "turn_off")]
    assert off.called == [("media_player", "turn_on")]


# --- waking: the three methods -------------------------------------------------------

def test_wol_and_service_sends_the_packet_to_the_configured_mac_and_broadcast_and_turns_on():
    hass = FakeHass("off")
    c = make(hass, **{const.CONF_WAKE_METHOD: const.WAKE_BOTH, const.CONF_WOL_MAC: MAC,
                      const.CONF_WOL_BROADCAST: "10.0.0.255"})
    run(press(c, "Wake"))
    assert FakeSocket.sent and all(d == expected_packet(MAC) and a[0] == "10.0.0.255" for d, a in FakeSocket.sent)
    assert hass.called == [("media_player", "turn_on")]
    assert hass.services.calls[0][2] == {"entity_id": ENTITY}


def test_wol_only_sends_the_packet_and_does_not_call_turn_on():
    hass = FakeHass("off")
    run(press(make(hass, **{const.CONF_WAKE_METHOD: const.WAKE_WOL, const.CONF_WOL_MAC: MAC}), "Wake"))
    assert FakeSocket.sent
    assert hass.called == []


def test_service_only_never_sends_a_packet():
    hass = FakeHass("off")
    run(press(make(hass, **{const.CONF_WAKE_METHOD: const.WAKE_SERVICE, const.CONF_WOL_MAC: MAC}), "Wake"))
    assert FakeSocket.sent == []
    assert hass.called == [("media_player", "turn_on")]


def test_several_macs_each_get_a_packet():
    hass = FakeHass("off")
    other = "11:22:33:44:55:66"
    run(press(make(hass, **{const.CONF_WAKE_METHOD: const.WAKE_WOL, const.CONF_WOL_MAC: f"{MAC}, {other}"}), "Wake"))
    assert {d for d, _ in FakeSocket.sent} == {expected_packet(MAC), expected_packet(other)}


def test_a_failing_turn_on_is_swallowed_so_the_press_does_not_crash():
    hass = FakeHass("off")
    hass.services.fail.add("turn_on")
    run(press(make(hass, **{const.CONF_WAKE_METHOD: const.WAKE_SERVICE}), "Wake"))
    assert hass.called == [("media_player", "turn_on")]


def test_the_mac_comes_from_the_device_registry_when_none_is_configured(monkeypatch):
    hass = FakeHass("off")
    ent = SimpleNamespace(device_id="dev1")
    dev = SimpleNamespace(connections={("mac", MAC.lower()), ("upnp", "uuid:1")})
    monkeypatch.setattr(ctrl, "er", SimpleNamespace(async_get=lambda h: SimpleNamespace(async_get=lambda e: ent)))
    monkeypatch.setattr(ctrl, "dr", SimpleNamespace(CONNECTION_NETWORK_MAC="mac",
                                                    async_get=lambda h: SimpleNamespace(async_get=lambda d: dev)))
    run(press(make(hass, **{const.CONF_WAKE_METHOD: const.WAKE_WOL}), "Wake"))
    assert [d for d, _ in FakeSocket.sent] and all(d == expected_packet(MAC) for d, _ in FakeSocket.sent)


def test_no_known_mac_sends_no_packet(monkeypatch):
    hass = FakeHass("off")
    monkeypatch.setattr(ctrl, "er", SimpleNamespace(async_get=lambda h: SimpleNamespace(async_get=lambda e: None)))
    run(press(make(hass, **{const.CONF_WAKE_METHOD: const.WAKE_WOL}), "Wake"))
    assert FakeSocket.sent == []


# --- any other button while the TV is off ---------------------------------------------

def test_a_button_wakes_the_tv_when_wake_on_any_button_is_on_and_does_nothing_else():
    hass = FakeHass("off")
    c = make(hass, **{const.CONF_WAKE_METHOD: const.WAKE_SERVICE, const.CONF_WAKE_ON_ANY_BUTTON: True})
    run(press(c, "Up"))
    assert hass.called == [("media_player", "turn_on")]


def test_wake_on_any_button_is_on_by_default():
    hass = FakeHass("off")
    run(press(make(hass, **{const.CONF_WAKE_METHOD: const.WAKE_SERVICE}), "Select"))
    assert hass.called == [("media_player", "turn_on")]


def test_no_wake_when_wake_on_any_button_is_off():
    hass = FakeHass("off")
    c = make(hass, **{const.CONF_WAKE_METHOD: const.WAKE_BOTH, const.CONF_WOL_MAC: MAC,
                      const.CONF_WAKE_ON_ANY_BUTTON: False})
    run(press(c, "Up"))
    assert hass.called == []
    assert FakeSocket.sent == []


def test_the_power_button_still_wakes_when_wake_on_any_button_is_off():
    hass = FakeHass("off")
    c = make(hass, **{const.CONF_WAKE_METHOD: const.WAKE_SERVICE, const.CONF_WAKE_ON_ANY_BUTTON: False})
    run(press(c, "PageDown"))
    assert hass.called == [("media_player", "turn_on")]


# --- hold Home: cycle the inputs -----------------------------------------------------

def cycle(source_list, current, selected=None):
    hass = FakeHass("on", source_list=source_list, source=current)
    options = {} if selected is None else {const.CONF_INPUTS: selected}
    run(press(make(hass, **options), "HomeLong"))
    return hass.services.calls


def chosen(calls):
    assert len(calls) == 1 and calls[0][:2] == ("media_player", "select_source")
    assert calls[0][2]["entity_id"] == ENTITY
    return calls[0][2]["source"]


def test_cycling_with_no_selection_uses_every_input_and_wraps_around():
    inputs = ["HDMI 1", "HDMI 2", "TV"]
    assert chosen(cycle(inputs, "HDMI 1")) == "HDMI 2"
    assert chosen(cycle(inputs, "TV")) == "HDMI 1"


def test_cycling_with_a_selection_skips_the_inputs_that_are_not_selected():
    inputs = ["HDMI 1", "HDMI 2", "HDMI 3", "TV"]
    assert chosen(cycle(inputs, "HDMI 1", ["HDMI 1", "TV"])) == "TV"
    assert chosen(cycle(inputs, "TV", ["HDMI 1", "TV"])) == "HDMI 1"


def test_cycling_follows_the_tv_order_not_the_order_of_the_selection():
    inputs = ["HDMI 1", "HDMI 2", "HDMI 3"]
    assert chosen(cycle(inputs, "HDMI 1", ["HDMI 3", "HDMI 2"])) == "HDMI 2"


def test_when_the_current_input_is_not_selected_the_first_selected_one_is_used():
    inputs = ["HDMI 1", "HDMI 2", "HDMI 3", "TV"]
    assert chosen(cycle(inputs, "TV", ["HDMI 2", "HDMI 3"])) == "HDMI 2"
    assert chosen(cycle(inputs, None, ["HDMI 3"])) == "HDMI 3"


def test_when_the_selection_no_longer_matches_the_tv_nothing_is_selected():
    assert cycle(["HDMI 1", "HDMI 2"], "HDMI 1", ["Netflix", "Gone"]) == []


def test_a_tv_with_no_inputs_selects_nothing():
    assert cycle([], None) == []
    hass = FakeHass("on", source=None)  # no source_list attribute at all
    run(press(make(hass), "HomeLong"))
    assert hass.services.calls == []


def test_a_single_selected_input_that_is_current_stays_on_it():
    assert chosen(cycle(["HDMI 1", "HDMI 2"], "HDMI 1", ["HDMI 1"])) == "HDMI 1"


# --- volume ----------------------------------------------------------------------------

def test_volume_up_and_down_use_the_player_services():
    hass = FakeHass("on", volume_level=0.3)
    c = make(hass)
    run(press(c, "VolumeUp"))
    run(press(c, "VolumeDown"))
    assert hass.called == [("media_player", "volume_up"), ("media_player", "volume_down")]


def test_volume_up_falls_back_to_volume_set_one_step_higher():
    hass = FakeHass("on", volume_level=0.30)
    hass.services.fail.add("volume_up")
    run(press(make(hass), "VolumeUp"))
    assert hass.called == [("media_player", "volume_up"), ("media_player", "volume_set")]
    assert hass.services.calls[-1][2]["volume_level"] == pytest.approx(0.30 + ctrl.VOLUME_STEP)


def test_volume_down_falls_back_to_volume_set_one_step_lower():
    hass = FakeHass("on", volume_level=0.30)
    hass.services.fail.add("volume_down")
    run(press(make(hass), "VolumeDown"))
    assert hass.services.calls[-1][2]["volume_level"] == pytest.approx(0.30 - ctrl.VOLUME_STEP)


@pytest.mark.parametrize("start,name,end", [(0.98, "VolumeUp", 1.0), (0.02, "VolumeDown", 0.0)])
def test_the_fallback_stays_between_zero_and_one(start, name, end):
    hass = FakeHass("on", volume_level=start)
    hass.services.fail.update({"volume_up", "volume_down"})
    run(press(make(hass), name))
    assert hass.services.calls[-1][2]["volume_level"] == end


def test_no_fallback_when_the_volume_is_unknown_and_the_failure_is_logged_not_raised():
    hass = FakeHass("on")  # no volume_level
    hass.services.fail.add("volume_up")
    run(press(make(hass), "VolumeUp"))  # _press catches the HomeAssistantError
    assert hass.called == [("media_player", "volume_up")]


# --- other buttons that are decided here -------------------------------------------------

def test_mute_toggles_from_the_current_state():
    for muted, expect in ((False, True), (True, False)):
        hass = FakeHass("on", is_volume_muted=muted)
        run(press(make(hass), "PageUp"))
        assert hass.services.calls == [("media_player", "volume_mute",
                                        {"entity_id": ENTITY, "is_volume_muted": expect})]


@pytest.mark.parametrize("name,service", [("PlayPause", "media_play_pause"), ("ChannelIncrement", "media_next_track"),
                                          ("ChannelDecrement", "media_previous_track"), ("Sleep", "turn_off")])
def test_media_buttons_call_the_standard_service(name, service):
    hass = FakeHass("on")
    run(press(make(hass), name))
    assert hass.called == [("media_player", service)]


def test_an_unmapped_button_does_nothing():
    hass = FakeHass("on")
    run(press(make(hass), "Nonsense"))
    assert hass.called == []


def test_presses_are_serialised_by_the_lock():
    hass = FakeHass("on")
    c = make(hass)

    async def go():
        await asyncio.gather(*(c._press("PlayPause") for _ in range(5)))

    run(go())
    assert len(hass.called) == 5

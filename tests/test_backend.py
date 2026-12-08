"""Tests for the per-brand navigation key tables in backend.py."""

import asyncio
from types import SimpleNamespace

import backend
import pytest

REQUIRED_KEYS = ("UP", "DOWN", "LEFT", "RIGHT", "SELECT", "BACK", "HOME")


@pytest.mark.parametrize("name", sorted(backend.BACKENDS))
def test_backend_has_required_keys(name):
    missing = [k for k in REQUIRED_KEYS if k not in backend.BACKENDS[name].keys]
    assert not missing, f"{name} lacks {missing}"


@pytest.mark.parametrize("name", sorted(backend.BACKENDS))
def test_keys_are_canonical_and_nonempty(name):
    for key, value in backend.BACKENDS[name].keys.items():
        assert key in backend.NAV_KEYS
        assert isinstance(value, str) and value


@pytest.mark.parametrize("name", sorted(backend.BACKENDS))
def test_via_remote_means_remote_send_command(name):
    b = backend.BACKENDS[name]
    if b.via_remote:
        assert (b.domain, b.service) == ("remote", "send_command")
    else:
        assert b.domain != "remote"


@pytest.mark.parametrize("name", sorted(backend.BACKENDS))
def test_as_list_matches_service_field(name):
    b = backend.BACKENDS[name]
    # remote.send_command takes a list in "command"; the other services take a single string.
    assert b.as_list == (b.service == "send_command")
    if b.as_list:
        assert b.field == "command"


# --- describe() / async_send_key() with a fake registry ---


class _Registry:
    def __init__(self, entities):
        self.entities = {e.entity_id: e for e in entities}

    def async_get(self, entity_id):
        return self.entities.get(entity_id)


def _ent(entity_id, platform, device_id="dev1", disabled=False):
    return SimpleNamespace(
        entity_id=entity_id, platform=platform, device_id=device_id,
        domain=entity_id.split(".")[0], disabled=disabled,
    )


class _Services:
    def __init__(self):
        self.calls = []

    async def async_call(self, domain, service, payload, blocking=False):
        self.calls.append((domain, service, payload, blocking))


def _hass(*entities):
    return SimpleNamespace(registry=_Registry(entities), services=_Services())


def test_describe_known_platform():
    hass = _hass(_ent("media_player.tv", "webostv"))
    assert backend.describe(hass, "media_player.tv") == "LG webOS"


def test_describe_unknown_platform():
    hass = _hass(_ent("media_player.tv", "somebrand"))
    text = backend.describe(hass, "media_player.tv")
    assert "somebrand" in text and text.startswith("Basic")


def test_send_key_direct_service():
    hass = _hass(_ent("media_player.tv", "webostv"))
    assert asyncio.run(backend.async_send_key(hass, "media_player.tv", "SELECT"))
    assert hass.services.calls == [
        ("webostv", "button", {"entity_id": "media_player.tv", "button": "ENTER"}, True)
    ]


def test_send_key_via_remote_entity():
    hass = _hass(_ent("media_player.tv", "roku"), _ent("remote.tv", "roku"))
    assert asyncio.run(backend.async_send_key(hass, "media_player.tv", "UP"))
    assert hass.services.calls == [
        ("remote", "send_command", {"entity_id": "remote.tv", "command": ["up"]}, True)
    ]


def test_send_key_via_remote_without_remote_entity():
    hass = _hass(_ent("media_player.tv", "roku"))
    assert not asyncio.run(backend.async_send_key(hass, "media_player.tv", "UP"))
    assert hass.services.calls == []


def test_send_key_unsupported_key_or_platform():
    hass = _hass(_ent("media_player.a", "roku"), _ent("media_player.b", "unknown"))
    assert not asyncio.run(backend.async_send_key(hass, "media_player.a", "MENU"))
    assert not asyncio.run(backend.async_send_key(hass, "media_player.b", "UP"))
    assert hass.services.calls == []

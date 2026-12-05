"""Tests for the Companion protocol server and the OPACK decoder.

pyatv's own Companion client plays the part of an iPhone. No Home Assistant is needed.
"""

import asyncio
import hashlib
import random
import string
import time
import uuid

import opack_flex
import protocol
import pyatv
from pyatv.conf import AppleTV, ManualService
from pyatv.const import Protocol
from pyatv.support import opack


def _identity(label: str):
    seed = hashlib.sha256(label.encode()).digest()
    return seed, str(uuid.UUID(bytes=seed[:16])).upper()


async def _pair_and_press(label: str, pin: str, presses: list[str]):
    seed, uid = _identity(label)
    pressed: list[str] = []
    loop = asyncio.get_running_loop()
    server = await loop.create_server(
        lambda: protocol.CompanionProtocol(label, pin, uid, seed, pressed.append), "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    conf = AppleTV("127.0.0.1", label)
    conf.add_service(ManualService("x", Protocol.Companion, port, {}))
    pairing = await pyatv.pair(conf, Protocol.Companion, loop)
    await pairing.begin()
    pairing.pin(int(pin))
    await pairing.finish()
    assert pairing.has_paired
    conf.set_credentials(Protocol.Companion, pairing.service.credentials)
    atv = await pyatv.connect(conf, loop)
    for press in presses:
        await getattr(atv.remote_control, press)()
    await asyncio.sleep(0.3)
    atv.close()
    server.close()
    return pressed, pairing.service.credentials


def test_pair_and_buttons():
    pressed, _ = asyncio.run(_pair_and_press("tv-one", "2468", ["up", "select", "menu"]))
    assert pressed == ["Up", "Select", "Menu"]


def test_two_tvs_have_different_identities():
    _, creds_a = asyncio.run(_pair_and_press("tv-a", "1111", ["up"]))
    _, creds_b = asyncio.run(_pair_and_press("tv-b", "1111", ["up"]))
    assert creds_a != creds_b


def test_wrong_pin_is_rejected():
    seed, uid = _identity("pin")

    async def run():
        loop = asyncio.get_running_loop()
        server = await loop.create_server(
            lambda: protocol.CompanionProtocol("pin", "1234", uid, seed, lambda n: None), "127.0.0.1", 0)
        conf = AppleTV("127.0.0.1", "pin")
        conf.add_service(ManualService("x", Protocol.Companion, server.sockets[0].getsockname()[1], {}))
        pairing = await pyatv.pair(conf, Protocol.Companion, loop)
        await pairing.begin()
        pairing.pin(9999)
        try:
            await pairing.finish()
        except Exception:  # noqa: BLE001
            pass
        server.close()
        return pairing.has_paired

    assert asyncio.run(run()) is False


def _proto():
    p = protocol.CompanionProtocol.__new__(protocol.CompanionProtocol)
    p.pressed = []
    p.on_button = p.pressed.append
    p.down = {}
    p.touch = None
    p.seen = []
    p.peer = "test"
    return p


def test_short_and_long_home_press():
    p = _proto()
    p.handle_hid({"_hidC": 7, "_hBtS": 1})
    p.handle_hid({"_hidC": 7, "_hBtS": 0})
    p.handle_hid({"_hidC": 7, "_hBtS": 1})
    time.sleep(protocol.CompanionProtocol.LONG_PRESS_SECS + 0.1)
    p.handle_hid({"_hidC": 7, "_hBtS": 0})
    assert p.pressed == ["Home", "HomeLong"]


def test_ios26_mute_and_power_codes():
    p = _proto()
    p.handle_hid({"_hidC": 18, "_hBtS": 0})  # mute
    p.handle_hid({"_hidC": 19, "_hBtS": 1})
    p.handle_hid({"_hidC": 19, "_hBtS": 2})  # power
    assert p.pressed == ["PageUp", "PageDown"]


def _swipe(points):
    p = _proto()
    for i, (x, y) in enumerate(points):
        phase = 1 if i == 0 else (4 if i == len(points) - 1 else 2)
        p.handle_touch({"_tPh": phase, "_cx": x, "_cy": y})
    return p.pressed


def test_swipes_become_arrow_presses():
    assert set(_swipe([(147, 597), (364, 494), (683, 451), (942, 442)])) == {"Right"}
    up = _swipe([(500, 800), (500, 650), (500, 500), (500, 350), (500, 300)])
    assert up and set(up) == {"Up"}
    left = _swipe([(900, 500), (750, 500), (600, 500), (450, 500), (400, 500)])
    assert left and set(left) == {"Left"}


def test_tap_selects_and_tiny_drag_does_nothing():
    assert _swipe([(500, 500), (502, 501), (502, 501)]) == ["Select"]
    assert _swipe([(500, 500), (520, 505), (540, 510)]) == []


def test_idle_probe_connection_is_closed_but_a_session_is_kept():
    class Transport:
        closed = False

        def get_extra_info(self, _):
            return ("127.0.0.1", 1)

        def close(self):
            self.closed = True

        def write(self, _):
            pass

    async def run():
        seed, uid = _identity("probe")
        probe = protocol.CompanionProtocol("t", "1234", uid, seed, lambda n: None)
        probe.connection_made(Transport())
        probe.handle_message({"_i": "_systemInfo", "_t": 2, "_x": 3_000_000_000, "_c": {}})
        real = protocol.CompanionProtocol("t", "1234", uid, seed, lambda n: None)
        real.connection_made(Transport())
        real.handle_message({"_i": "_systemInfo", "_t": 2, "_x": 1000, "_c": {}})
        real.handle_message({"_i": "_sessionStart", "_t": 2, "_x": 1001, "_c": {}})
        probe.KICK_AFTER_PROBE = 0.1
        probe._schedule_kick(0.1)
        real._schedule_kick(0.1)
        await asyncio.sleep(0.4)
        return probe.transport.closed, real.transport.closed

    assert asyncio.run(run()) == (True, False)


def test_message_with_identifier_in_model_key_is_still_answered():
    sent = []
    p = _proto()
    p.transport = None
    p.device_name, p.uid, p.mac = "t", "U", bytes(6)
    p.send_to_client = lambda frame, data: sent.append(data)
    p.handle_message({"model": "_systemInfo", "_t": 2, "_x": 7, "_c": {}})
    assert [d["_i"] for d in sent if d["_t"] == 3] == ["_systemInfo"]


def _random_message(rng, depth=0):
    kind = rng.random()
    if depth > 2 or kind < 0.35:
        return rng.choice([rng.randint(0, 100000), "".join(rng.choices(string.ascii_lowercase[:6], k=rng.randint(1, 4))), True, None, b"\x01\x02"])
    if kind < 0.7:
        return {rng.choice(["_i", "_c", "a", "bb", "name"]): _random_message(rng, depth + 1) for _ in range(rng.randint(1, 4))}
    return [_random_message(rng, depth + 1) for _ in range(rng.randint(1, 4))]


def test_opack_encoder_without_back_references_round_trips_everywhere():
    rng = random.Random(1)
    for _ in range(300):
        msg = {"_i": "x", "_c": _random_message(rng), "_x": rng.randint(0, 9)}
        raw = opack_flex.pack(msg)
        assert opack.unpack(raw)[0] == msg  # pyatv's decoder
        assert opack_flex.decode(raw)[0] == msg  # ours, whatever rule it tries first


def test_opack_decoder_understands_pyatv_style_back_references():
    rng = random.Random(2)
    for _ in range(300):
        msg = {"_i": "x", "_c": _random_message(rng), "_x": rng.randint(0, 9)}
        raw = opack.pack(msg)  # uses back-references
        assert opack_flex.unpack_with(raw, "containers+dedupe")[0] == msg

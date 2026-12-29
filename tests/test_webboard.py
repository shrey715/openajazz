"""AJAZZ web-driver family.  Expected bytes come from hcristosm/ak820-linux's self-test and
chudoyoodo/ajazz-ak820-max-he, both tested on real keyboards."""

import socket
import threading

import pytest

from openajazz import control, device, effects, keys, protocol, state, webboard
from openajazz.ak820pro import light_record
from openajazz.webboard import WebBoard

LED = {n: keys.LED_BY_CODE[keys.key_code(n)] for n in ("esc", "w", "enter", "end", "lshift", "up")}


def info(vid=0x0C45, pid=0x8044, damaged=0, slow=0):
    d = bytearray(48)
    d[4:8] = vid.to_bytes(2, "little") + pid.to_bytes(2, "little")
    d[30], d[32] = slow, damaged
    return bytes(d)


@pytest.fixture
def plug_in(monkeypatch):
    """A keyboard that answers like the real ones; returns (open it, reports it got)."""
    def make(answer=info(), product="AK820MAX", size=64, silent_first=False):
        ours, theirs = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        monkeypatch.setattr(webboard.os, "open", lambda *a: ours.detach())
        monkeypatch.setattr(webboard.fcntl, "flock", lambda *a: None)
        for name in ("TIMEOUT", "SLOW_TIMEOUT"):
            monkeypatch.setattr(webboard, name, 0.05)
        got = []

        def firmware():
            while p := theirs.recv(4096):
                p = p[1:]
                got.append(p)
                if answer is None or (silent_first and len(got) == 1):
                    continue
                theirs.send(b"\x55\xfa".ljust(size, b"\0"))  # an unrelated event comes first
                at = p[3] | p[4] << 8
                data = answer[at:at + p[2]] if p[1] == 0x10 else p[8:]
                theirs.send((b"\x55" + p[1:8] + data).ljust(size, b"\0"))
        threading.Thread(target=firmware, daemon=True).start()
        iface = protocol.HidInterface("/dev/hidraw9", 0x8044, "1-1:1.2", True, 3,
                                      keys.WEB_BOARDS[product], 0x0C45, size)
        return (lambda: WebBoard(iface)), got
    return make


def test_packets_match_the_references():
    # hcristosm ak820.py, selftest_web
    p = webboard.packets(0x23, webboard.effect_data(light_record(1, (255, 0, 0), False, 5, 3)), 64)
    assert len(p) == 1 and len(p[0]) == 64
    assert p[0][:24] == bytes.fromhex("aa23100000000100" "01ff0000ff000000000503000000aa55")
    assert [x[:8] for x in webboard.packets(0x10, bytes(48), 32)] == [
        b"\xaa\x10\x18\0\0\0\0\0", b"\xaa\x10\x18\x18\0\0\x01\0"]
    # chudoyoodo core.py, apply_light with its defaults (spectrum, rainbow)
    assert webboard.effect_data(light_record(8, (255, 0, 0), True, 5, 3)) == bytes(
        [8, 255, 0, 0, 0xFF, 0, 0, 0, 1, 5, 3, 0, 0, 0, 0xAA, 0x55])


def test_only_the_lighting_commands_exist():
    for cmd in set(range(256)) - {0x10, 0x13, 0x23, 0x24}:
        with pytest.raises(ValueError):
            webboard.packets(cmd, bytes(8), 64)


def test_key_slots():
    slots = {n: keys.WEB_SLOT_BY_LED[led] for n, led in LED.items()}
    assert slots == {"esc": 0, "w": 34, "enter": 76, "end": 107, "lshift": 64, "up": 90}
    assert len(set(keys.WEB_SLOT_BY_LED.values())) == 82
    t = webboard.color_table({LED["w"]: (1, 2, 3), LED["enter"]: (9, 9, 9)})
    assert len(t) == 512 and t[34 * 4:34 * 4 + 4] == bytes([34, 1, 2, 3]) and t[:4] == bytes(4)
    assert t[97 * 4:97 * 4 + 4] == bytes([97, 9, 9, 9]) and t[127 * 4] == 127


def test_identifies_before_anything_is_written(plug_in):
    open_it, got = plug_in()
    with open_it() as kb:
        assert [p[1] for p in got] == [0x10]
        kb.set_light(107, 3, 2, 1, keys.palette_index("cyan"))
        assert got[1][8:24] == bytes([7, 0, 255, 255, 0xFF, 0, 0, 0, 0, 3, 2, 0, 0, 0, 0xAA, 0x55])
        kb.set_light(110, direction=0)
        kb.set_light(110, direction=1)
        assert [p[19] for p in got[2:4]] == [3, 2]  # down, up
        kb.lights_off()
        assert got[4][8] == 0


@pytest.mark.parametrize("answer,error", [
    (info(pid=0x8009), "nothing was changed"), (info(damaged=1), "damaged firmware"), (None, "didn't answer")])
def test_wrong_or_no_identity_means_no_writes(plug_in, answer, error):
    open_it, got = plug_in(answer)
    with pytest.raises(protocol.DeviceError, match=error):
        open_it()
    assert {p[1] for p in got} == {0x10}


def test_unplugged_while_opening(plug_in, monkeypatch):
    open_it, _ = plug_in()
    closed = []
    real_close = webboard.os.close
    monkeypatch.setattr(webboard.os, "write", lambda *a: (_ for _ in ()).throw(OSError(5, "I/O error")))
    monkeypatch.setattr(webboard.os, "close", lambda fd: (closed.append(fd), real_close(fd)))
    with pytest.raises(protocol.DeviceError, match="couldn't talk"):
        open_it()
    assert len(closed) == 1


def test_lost_reply_is_retried(plug_in):
    open_it, got = plug_in(silent_first=True)
    open_it().close()
    assert [p[1] for p in got] == [0x10, 0x10]


@pytest.mark.parametrize("size,reports", [(64, 10), (32, 22)])
def test_per_key_colours(plug_in, size, reports):
    open_it, got = plug_in(size=size)
    with open_it() as kb:
        got.clear()
        kb.set_custom_colors({LED["w"]: (255, 0, 0)}, 4)
    assert got[0][8] == 0x80 and got[0][17] == 4
    table = [p for p in got if p[1] == 0x24]
    assert len(table) == reports and [p[6] for p in table] == [0] * (reports - 1) + [1]
    assert b"".join(p[8:8 + p[2]] for p in table) == webboard.color_table({LED["w"]: (255, 0, 0)})


def test_other_layouts_get_effects_only(plug_in):
    open_it, got = plug_in(product="AK980 MAX")
    st = state.default_state()
    st["light"]["mode"] = keys.CUSTOM_MODE  # saved with another keyboard
    with open_it() as kb:
        got.clear()
        assert keys.CUSTOM_MODE not in kb.board.modes
        with pytest.raises(protocol.DeviceError, match="per-key"):
            control.upload_custom(kb, st, {})
        assert got == []
        control.lights_on(kb, st)
        assert got[0][8] == 1  # static


def test_nothing_else_is_possible(plug_in):
    open_it, got = plug_in()
    with open_it() as kb:
        got.clear()
        for call in (lambda: kb.remap(0, 4, 5), lambda: kb.set_macro(0, 4, []), kb.factory_reset, kb.reset_keys,
                     lambda: kb.raw(b"\x0f"), kb.enter_live_mode, lambda: kb.send_frame({}), lambda: kb.set_sleep(1)):
            with pytest.raises(protocol.DeviceError, match="only lighting"):
                call()
        assert got == []


def test_product_names():
    assert keys.web_board(0x8044, "SONiX AK820MAX").name == "AK820 MAX"
    assert keys.web_board(0x8044, "ak820max").can == {"per-key"}
    assert keys.web_board(0x8044, "AJAZZ AK029").can == frozenset()
    assert keys.web_board(0x8802, "SONiX AJAZZ AK980 V2 PRO").name == "AK980 V2 PRO"
    for pid, name in ((0x8044, "Some Keyboard"), (0x80B9, "AK820 MAX Lightles"), (0x809B, "AK820MAX"),
                      (0xFEFE, "2.4G Dongle"), (0x8044, "NOTAK820MAX")):
        assert keys.web_board(pid, name) is None


def test_every_board_has_working_effects():
    for board in keys.WEB_BOARDS.values():
        assert board.static_mode in board.modes
        assert all(effects.frame(m, 5, 3, 0, 7, 1.0) for m in board.modes if m != keys.CUSTOM_MODE)


def test_opened_with_its_own_driver(monkeypatch):
    opened = []
    monkeypatch.setattr(device, "WebBoard", lambda iface, log: opened.append(iface))
    found = [protocol.HidInterface(f"/dev/hidraw{i}", 0x8044, "", i == 2, 3, keys.WEB_BOARDS["AK820MAX"], 0x0C45)
             for i in range(3)]
    monkeypatch.setattr(protocol, "find_interfaces", lambda: found)
    monkeypatch.setattr(device, "find_interfaces", lambda: found)
    device.open_keyboard()
    device.open_keyboard("/dev/hidraw2")
    assert opened == [found[2]] * 2
    with pytest.raises(protocol.DeviceError):
        device.open_keyboard("/dev/hidraw0")  # the typing interface

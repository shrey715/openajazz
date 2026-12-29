"""AK820 Pro family driver.  Expected bytes come from the captures and self-tests of
igordev96/AJAZZ-AK820-Pro-Driver, deddroid/ak820-rs and hcristosm/ak820-linux."""

from pathlib import Path

import pytest

from openajazz import ak820pro, cli, control, device, effects, keys, protocol, state
from openajazz.ak820pro import Ak820Pro

LED = {name: keys.LED_BY_CODE[keys.key_code(name)] for name in ("esc", "w", "e", "r", "t", "q", "end", "pagedown")}


class Firmware:
    """Stands in for the ioctls: stamps a status on each command, like the real mailbox."""

    def __init__(self, refuse=(), silent=False, flaky=False):
        self.sent, self.refuse, self.silent, self.reads = [], refuse, silent, 0
        self.flaky = flaky

    def ioctl(self, fd, request, buf):
        assert len(buf) == 65 and buf[0] == 0
        if request == 0xC0414806:
            self.sent.append(bytes(buf[1:]))
            self.reads = 0
            return
        assert request == 0xC0414807
        self.reads += 1
        if self.flaky and self.reads == 1:
            raise OSError(32, "Broken pipe")
        reply = bytearray(self.sent[-1])
        if self.reads > 1 and not self.silent:  # the first read still shows our own packet
            reply[3] = 0xFF if reply[1] in self.refuse else 0x01
        buf[1:] = reply

    @property
    def commands(self):
        return [p[1] for p in self.sent if p[0] == 0x04 and not any(p[9:])]


@pytest.fixture
def board(tmp_path, monkeypatch):
    def make(**kw):
        fw = Firmware(**kw)
        node = tmp_path / "hidraw9"
        node.touch()
        monkeypatch.setattr(ak820pro.fcntl, "ioctl", fw.ioctl)
        for name in ("PAUSE", "ANNOUNCE_PAUSE"):
            monkeypatch.setattr(ak820pro, name, 0)
        monkeypatch.setattr(ak820pro, "REPLY_TIMEOUT", 0.05)
        return Ak820Pro(str(node)), fw
    return make


def test_light_record_matches_captured_bytes():
    # igordev96 record.test.ts, "matches the captured static record"
    p = ak820pro.light_record(1, (255, 128, 0), False, 5, 3, 0)
    assert p[:16] == bytes([1, 0xFF, 0x80, 0, 0, 0, 0, 0, 0, 5, 3, 0, 0, 0, 0xAA, 0x55])
    assert p[16:] == bytes(48)
    # deddroid lighting.rs, packet_layout
    p = ak820pro.light_record(0x0B, (0x11, 0x22, 0x33), False, 5, 3, 1)
    assert p[:4] == bytes([0x0B, 0x11, 0x22, 0x33]) and p[8:12] == bytes([0, 5, 3, 1])
    # igordev96 perKey.test.ts, per-key trigger
    p = ak820pro.light_record(0x80, brightness=5)
    assert p[:16] == bytes([0x80, 0, 0, 0, 0, 0, 0, 0, 0, 5, 0, 0, 0, 0, 0xAA, 0x55])


def test_color_table_matches_captured_records():
    # igordev96 perKey.test.ts: W red, E green, R blue, T white
    table = ak820pro.color_table(ak820pro.by_key_index({
        LED["w"]: (255, 0, 0), LED["e"]: (0, 255, 0), LED["r"]: (0, 0, 255), LED["t"]: (255, 255, 255)}))
    slot = lambda i: table[i * 4:i * 4 + 4]
    assert [slot(i) for i in (39, 40, 41, 42)] == [
        b"\x27\xff\0\0", b"\x28\0\xff\0", b"\x29\0\0\xff", b"\x2a\xff\xff\xff"]
    assert slot(38) == b"\x26\0\0\0" and slot(122) == bytes(4)
    assert len(table) == 576 and table[-2:] == b"\xaa\x55"


def test_live_data_layout():
    # hcristosm ak820.py selftest
    lp = ak820pro.live_data({2: (4, 5, 6), 1: (1, 2, 3)})
    assert len(lp) == 512 and lp[:8] == b"\x01\x01\x02\x03\x02\x04\x05\x06" and lp[8:] == bytes(504)


def test_key_indices():
    # 81 keys (igordev96 key-index-table.md); this board has no End key
    assert len(keys.PRO_KEY_INDEX) == len(set(keys.PRO_KEY_INDEX.values())) == 81
    assert {c for c, *_ in keys.PHYSICAL_KEYS} - set(keys.PRO_KEY_INDEX) == {keys.key_code("end")}
    expected = {"esc": 1, "f12": 13, "delete": 119, "grave": 19, "0": 29, "equal": 31, "backspace": 103,
                "home": 117, "tab": 37, "rbracket": 49, "backslash": 67, "pageup": 118, "capslock": 55,
                "a": 56, "quote": 66, "enter": 85, "pagedown": 121, "lshift": 73, "z": 74, "slash": 83,
                "rshift": 84, "up": 101, "lctrl": 91, "lwin": 92, "lalt": 93, "space": 94, "ralt": 95,
                "fn": 96, "rctrl": 98, "left": 99, "down": 100, "right": 102}
    assert {n: keys.PRO_KEY_INDEX[keys.key_code(n)] for n in expected} == expected


def test_effect_session(board):
    kb, fw = board()
    kb.set_light(107, brightness=3, speed=2, direction=1, color=keys.palette_index("cyan"))
    assert fw.commands == [0x18, 0x13, 0x02, 0xF0]
    assert fw.sent[1][8] == 1
    # breathing has no direction, so it isn't sent
    assert fw.sent[2] == ak820pro.light_record(7, (0, 255, 255), False, 3, 2, 0)


def test_rainbow_flag_only_where_the_effect_has_it(board):
    kb, fw = board()
    kb.set_light(111, direction=1, color=keys.RAINBOW)
    kb.set_light(108, color=keys.RAINBOW)
    assert (fw.sent[2][8], fw.sent[2][11]) == (1, 1)
    assert fw.sent[7][0] == 8 and fw.sent[7][8] == 0


def test_custom_colours_and_off(board):
    kb, fw = board()
    kb.set_custom_colors({LED["esc"]: (1, 2, 3)}, 4)
    assert fw.commands == [0x18, 0x13, 0x02, 0xF0, 0x18, 0x23, 0x02, 0xF0]
    assert fw.sent[6][8] == 9 and fw.sent[7][4:8] == bytes([1, 1, 2, 3])
    fw.sent.clear()
    kb.lights_off()
    assert fw.sent[2] == ak820pro.light_record(0)


def test_live_frame_isnt_saved(board):
    kb, fw = board()
    kb.enter_live_mode()
    assert fw.sent == []
    kb.send_frame({LED["esc"]: (9, 9, 9)})
    assert len(fw.sent) == 10
    assert (fw.sent[0][1], fw.sent[0][8], fw.sent[-1][1]) == (0x20, 8, 0x02)
    assert fw.reads == 1  # the reply is read after the commit


def test_a_failed_read_is_retried(board):
    kb, fw = board(flaky=True)
    kb.set_light(101)
    assert fw.commands == [0x18, 0x13, 0x02, 0xF0]
    kb.send_frame({})


@pytest.mark.parametrize("refused,sent", [(0x18, [0x18, 0xF0]), (0x13, [0x18, 0x13, 0xF0])])
def test_refused_session_stops_before_any_data(board, refused, sent):
    kb, fw = board(refuse=(refused,))
    with pytest.raises(protocol.DeviceError, match="refused"):
        kb.set_light(101)
    assert fw.commands == sent and len(fw.sent) == len(sent)


def test_no_answer(board):
    kb, fw = board(silent=True)
    with pytest.raises(protocol.DeviceError, match="didn't answer"):
        kb.set_light(101)
    assert fw.commands == [0x18, 0xF0]


def test_nothing_but_lighting_is_sent(board):
    kb, fw = board()
    st = state.default_state()
    st["remaps"]["0:4"] = 5
    before = str(st)
    for call in (lambda: control.remap(kb, st, 0, 4, 5), lambda: control.set_macro(kb, st, 0, 4, "a"),
                 lambda: control.restore_key(kb, st, 0, 4), lambda: control.reset_keys(kb, st),
                 lambda: control.apply_settings(kb, st, 1, 1, False),
                 lambda: control.factory_reset(kb, st), lambda: kb.raw(b"\x08")):
        with pytest.raises(protocol.DeviceError, match="only lighting"):
            call()
    assert fw.sent == [] and str(st) == before


def test_status_and_unplug(board):
    kb, _ = board()
    st = kb.status()
    assert st.online and st.battery is None and not st.on_charger
    Path(kb.path).unlink()
    with pytest.raises(OSError):
        kb.status()


def test_lights_on_with_an_effect_saved_for_the_other_board(board):
    kb, fw = board()
    st = state.default_state()  # mode 7, a Max Plus effect
    control.lights_on(kb, st)
    assert fw.sent[2][0] == 1  # static
    sent = []
    st["light"]["mode"] = 107
    control.lights_on(protocol.Keyboard(dry_run=True, log=sent.append), st)
    assert sent[0][4:6] == bytes([0x07, 6])  # static there too


def test_driver_choice(tmp_path, monkeypatch):
    node = tmp_path / "hidraw9"
    node.touch()
    for board, cls in ((keys.AK820_PRO, Ak820Pro), (keys.MAX_PLUS, protocol.Keyboard)):
        found = [protocol.HidInterface(str(node), 0, "", True, board=board)]
        monkeypatch.setattr(protocol, "find_interfaces", lambda f=found: f)
        monkeypatch.setattr(device, "find_interfaces", lambda f=found: f)
        for path in (None, str(node)):
            with device.open_keyboard(path) as kb:
                assert type(kb) is cls


def test_cli_resolves_effect_names_for_the_board(board, monkeypatch, tmp_path):
    kb, fw = board()
    monkeypatch.setattr(device, "open_keyboard", lambda *a, **k: kb)
    monkeypatch.setattr(state, "CONFIG_DIR", tmp_path)
    monkeypatch.setattr(state, "STATE_FILE", tmp_path / "state.json")
    assert cli.main(["light", "rolling", "-c", "red", "-b", "2"]) == 0
    assert fw.sent[2][:4] == bytes([11, 255, 0, 0])
    assert state.load()["light"]["mode"] == 111


def test_every_effect_has_a_preview():
    for mode in keys.PRO_MODES:
        if mode != keys.CUSTOM_MODE:
            assert len(effects.frame(mode, 5, 3, 1, keys.RAINBOW, 1.3)) == 82


def test_notices_ship_with_the_web_app():
    root = Path(__file__).parent.parent
    notices = (root / "THIRD_PARTY_NOTICES.txt").read_text()
    assert notices == (root / "web/licenses.txt").read_text()
    for name in ("igordev96", "deddroid", "hcristosm", "prasoon", "chudoyoodo"):
        assert f"Copyright (c) 2026 {name}\n" in notices


def test_udev_rule_file_matches_the_cli():
    assert (Path(__file__).parent.parent / "udev/70-openajazz.rules").read_text() == cli.UDEV_RULE

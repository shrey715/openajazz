import json

import pytest

from openajazz import cli, device, keys, protocol

KEYBOARD = bytes.fromhex("05010906a1010508190129051500250195057501910295017503910105071ae000"
                         "2ae7001500250195087501810295017508810119002aff00150026ff0095068100c0")
MOUSE = bytes.fromhex("05010902a1010901a100c0c0")
CONTROL = bytes.fromhex("0602ff0902a10109021500c0")


def vendor(page):
    return bytes([0x06]) + page.to_bytes(2, "little") + bytes.fromhex("0901a1010902c0")


@pytest.fixture
def plug(tmp_path, monkeypatch):
    """plug(ids, parent, descriptor, name): add a fake hidraw node to a sysfs tree."""
    root = tmp_path / "class"
    root.mkdir()
    monkeypatch.setattr(protocol, "HIDRAW_ROOT", str(root))
    count = 0

    def add(ids, parent, desc, name="kbd"):
        nonlocal count
        device = tmp_path / "devices" / parent / f"hid{count}"
        device.mkdir(parents=True)
        bus, vid, pid = ids
        (device / "uevent").write_text(
            f"HID_ID={bus:04X}:{vid:08X}:{pid:08X}\nHID_NAME={name}\n"
            "HID_PHYS=usb-secret-phys/input0\nHID_UNIQ=secret-serial\n")
        (device / "report_descriptor").write_bytes(desc)
        node = root / f"hidraw{count}"
        node.mkdir()
        (node / "device").symlink_to(device)
        count += 1
    return add


def run(capsys, *args):
    cli.main([*args, "devices"])
    return capsys.readouterr().out


def plug_other(plug, name="AK820MAX Keyboard"):
    """The "BY" AK820 Max Plus, which openajazz can't drive."""
    for i, desc in enumerate((KEYBOARD, vendor(0xFF00), vendor(0xFF01))):
        plug((3, 0x258A, 0x010C), f"1-2/1-2:1.{i}", desc, name)


def plug_pro(plug, *vendor_pages):
    for i, desc in enumerate((KEYBOARD, *map(vendor, vendor_pages))):
        plug((3, 0x0C45, 0x8009), f"1-4/1-4:1.{i}", desc, "AK820 MAX")


def test_top_level_usages():
    assert protocol.top_level_usages(KEYBOARD) == [(0x01, 0x06)]
    assert protocol.top_level_usages(KEYBOARD + CONTROL) == [(0x01, 0x06), (0xFF02, 0x02)]
    assert protocol.top_level_usages(MOUSE) == [(0x01, 0x02)]  # nested one ignored
    # 4-byte usage carries its own page; a truncated descriptor doesn't crash
    assert protocol.top_level_usages(bytes.fromhex("0b010013ffa101c0")) == [(0xFF13, 0x01)]
    assert protocol.top_level_usages(b"\x06\x13") == []


def test_unsupported_board_is_listed_but_never_usable(plug, capsys):
    plug_other(plug)
    assert protocol.find_interfaces() == []
    with pytest.raises(protocol.DeviceError):
        protocol.find_control_interface()
    out = run(capsys)
    assert "No supported keyboard found" in out
    assert out.count("258a:010c  AK820MAX Keyboard  (USB)") == 1
    assert "ff00:0001" in out and "ff01:0001" in out
    assert "secret" not in out + run(capsys, "--json")


def test_supported_board_is_not_repeated(plug, capsys):
    plug((3, 0x1A2C, 0xA036), "1-1/1-1:1.0", CONTROL)
    plug((3, 0x1A2C, 0xA036), "1-1/1-1:1.1", KEYBOARD)
    assert len(protocol.find_interfaces()) == 2
    assert protocol.find_other_keyboards() == []
    assert "Other keyboards" not in run(capsys)


def test_ak820_pro_family_is_supported(plug, capsys):
    plug_pro(plug, 0xFF68, 0xFF13)
    control = protocol.find_control_interface()
    assert (control.path, control.board) == ("/dev/hidraw2", keys.AK820_PRO)
    assert device.connected_board() is keys.AK820_PRO
    assert protocol.find_other_keyboards() == []
    assert "AK820 Pro family" in run(capsys)


def test_same_id_with_the_other_firmware_is_not_supported(plug):
    plug_pro(plug, 0xFF67, 0xFF68)
    assert protocol.find_interfaces() == []
    assert {i.product_id for i in protocol.find_other_keyboards()} == {0x8009}


def test_max_plus_wins_when_both_are_plugged_in(plug):
    plug_pro(plug, 0xFF68, 0xFF13)
    plug((3, 0x1A2C, 0xA036), "1-1/1-1:1.0", CONTROL)
    assert protocol.find_control_interface().board is keys.MAX_PLUS
    assert device.connected_board() is keys.MAX_PLUS


def test_same_vendor_unknown_product_is_listed(plug):
    plug((3, 0x1A2C, 0x1234), "1-1/1-1:1.0", KEYBOARD)
    assert protocol.find_interfaces() == []
    assert [i.product_id for i in protocol.find_other_keyboards()] == [0x1234]


def test_unknown_product_with_control_interface_is_only_supported(plug):
    plug((3, 0x1A2C, 0x1234), "1-1/1-1:1.0", CONTROL)
    plug((3, 0x1A2C, 0x1234), "1-1/1-1:1.1", KEYBOARD)
    assert len(protocol.find_interfaces()) == 1
    assert protocol.find_other_keyboards() == []


def test_non_keyboards_are_skipped(plug, capsys):
    plug((3, 0x046D, 0x0001), "1-3/1-3:1.0", MOUSE)
    plug((0x18, 0x04F3, 0x30F7), "i2c-1/i2c-ASUE", KEYBOARD)
    assert protocol.find_other_keyboards() == []
    assert "Is the cable or dongle plugged in?" in run(capsys)


def test_name_is_not_markup_and_long_lines_stay_whole(plug, capsys):
    name = "[bold]AK980[/bold] " + "x" * 120
    plug_other(plug, name)
    assert name in run(capsys)


def test_json(plug, capsys):
    plug((3, 0x1A2C, 0xA036), "1-1/1-1:1.0", CONTROL)
    plug_other(plug)
    rows = json.loads(run(capsys, "--json"))
    assert [r["supported"] for r in rows] == [True, False, False, False]
    assert [r["control"] for r in rows] == [True, False, False, False]
    assert rows[2]["vendor_id"] == "258a" and rows[2]["usages"] == ["ff00:0001"]

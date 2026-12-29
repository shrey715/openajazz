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


def pipe(page, size, usage=0x61):
    """A vendor collection with `size`-byte input and output reports."""
    n = size.to_bytes(2, "little").hex()
    return bytes.fromhex(f"06{page.to_bytes(2, 'little').hex()}09{usage:02x}a1010962150026ff00"
                         f"96{n}750881020963150026ff0096{n}75089102c0")


def plug_web(plug, pid, name, *pipes):
    for i, desc in enumerate((KEYBOARD, KEYBOARD, *pipes)):
        plug((3, 0x0C45, pid), f"1-5/1-5:1.{i}", desc, name)


def test_report_sizes():
    # FF68 descriptor of a real 0c45:8009, from hcristosm/ak820-linux
    real = bytes.fromhex("0668ff0961a1010962150026ff009540750881020963150026ff0096001075089102c0")
    c = protocol.top_level_collections(KEYBOARD + real)[1]
    assert (c.page, c.usage, c.input, c.output) == (0xFF68, 0x61, 64, 4096)


@pytest.mark.parametrize("pid,product,name", [(0x8044, "AK820MAX", "AK820 MAX"), (0x8050, "AK980 MAX", "AK980 MAX"),
                                              (0x8009, "AK820", "AK820 Pro")])
def test_web_driver_keyboards(plug, capsys, pid, product, name):
    plug_web(plug, pid, f"SONiX {product}", pipe(0xFF68, 64), pipe(0xFF67, 4104))
    control = protocol.find_control_interface()
    assert (control.path, control.board.name, control.report_size) == ("/dev/hidraw2", name, 64)
    assert (control.vendor_id, control.product_id) == (0x0C45, pid)
    assert protocol.find_other_keyboards() == []
    assert name in run(capsys)


def test_ff13_firmware_never_gets_the_web_driver(plug):
    # there, FF68 is the screen's data pipe
    plug_web(plug, 0x8009, "SONiX AK820", pipe(0xFF68, 64), vendor(0xFF13))
    assert protocol.find_control_interface().board is keys.AK820_PRO


@pytest.mark.parametrize("pid,name,pipes", [
    (0x8044, "SONiX Something", [pipe(0xFF68, 64)]),                   # another product with this id
    (0x80B9, "AK820 MAX Lightles", [pipe(0xFF68, 64)]),                # has no lights
    (0x8044, "AK820MAX", [pipe(0xFF68, 4096)]),                        # not a command pipe
    (0x8044, "AK820MAX", [pipe(0xFF60, 64), pipe(0xFF00, 64)])])       # can't tell which one
def test_doubtful_web_keyboards_are_only_listed(plug, pid, name, pipes):
    plug_web(plug, pid, name, *pipes)
    assert protocol.find_interfaces() == []
    assert {i.product_id for i in protocol.find_other_keyboards()} == {pid}


def test_another_page_is_fine_when_it_is_the_only_one(plug):
    plug_web(plug, 0x8044, "AK820MAX", pipe(0xFF60, 32))
    assert protocol.find_control_interface().report_size == 32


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

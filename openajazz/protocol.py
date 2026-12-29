"""Wire protocol for the AJAZZ AK820 Max Plus, reconstructed from DeviceDriver.exe v1.0.4.6.

Every command is a 64-byte HID *output* report (report ID 0) on the vendor
collection with usage page 0xFF02 / usage 0x02:

    AA 55 CC 33 <cmd> <args...> 00...

See PROTOCOL.md for the evidence (function addresses) behind each command.
"""

from __future__ import annotations

import glob
import os
import select
import time
from dataclasses import dataclass

from . import keys

VENDOR_ID = 0x1A2C
PRODUCTS = {0xA036: "USB (wired)", 0x8FFF: "2.4G dongle"}
# AK820 Pro family, driven by ak820pro.py
PRO_VENDOR_ID = 0x0C45
PRO_PRODUCTS = {0x8009: "USB (wired)", 0x800A: "USB (wired)"}
PRO_CONTROL_USAGE = (0xFF13, 0x01)
# web-driver family, driven by webboard.py: the pages AJAZZ's own driver accepts
WEB_VENDOR_ID = PRO_VENDOR_ID
WEB_PAGES = (0xFF68, 0xFF80, 0xFF60, 0xFF00, 0xFF01, 0xFF1B)
MAGIC = bytes([0xAA, 0x55, 0xCC, 0x33])
REPORT_LEN = 64
CHUNK = 54  # payload bytes per bulk packet (64 - 4 magic - 1 cmd - 5 spare)

CMD_KEY_CHUNK0 = 0x00  # 0x00..0x02: macro / combo key assignment, 3 chunks
CMD_REMAP = 0x04
CMD_LIGHT = 0x07
CMD_FACTORY_RESET = 0x08
CMD_STREAM_BEGIN = 0x09
CMD_CUSTOM_BEGIN = 0x0B
CMD_SLEEP = 0x0C
CMD_RESPONSE = 0x0D
CMD_STATUS = 0x0E
CMD_RESET_KEYS = 0x0F
CMD_FN_SWITCH = 0x10
CMD_FRAME_BASE = 0xF0   # 0xF0..0xF5: live (non-persistent) LED frame
CMD_CUSTOM_BASE = 0xF6  # 0xF6..0xFB: custom-mode per-key colours (persistent)

LED_SLOTS = 6 * CHUNK // 3  # 108 RGB triplets

HIDRAW_ROOT = "/sys/class/hidraw"
BUS_NAMES = {0x03: "USB", 0x05: "Bluetooth"}


class DeviceError(RuntimeError):
    pass


@dataclass
class HidInterface:
    path: str
    product_id: int
    interface: str
    is_control: bool
    bus: int = 0x03
    board: keys.Board = keys.MAX_PLUS
    vendor_id: int = VENDOR_ID
    report_size: int = 64

    @property
    def connection(self) -> str:
        if self.bus == 0x05:
            return "Bluetooth"
        if self.board in keys.WEB_BOARDS.values():
            return "USB (wired)"
        return {**PRODUCTS, **PRO_PRODUCTS}.get(self.product_id, f"PID {self.product_id:04x}")


def _is_control_descriptor(desc: bytes) -> bool:
    # Usage Page (Vendor 0xFF02) followed by Usage (0x02) -- the collection
    # DeviceDriver.exe selects in sub_43fd60.
    return bytes([0x06, 0x02, 0xFF, 0x09, 0x02]) in desc


@dataclass
class Collection:
    """A top-level collection of a report descriptor, with its largest report sizes in bytes."""
    page: int
    usage: int
    input: int = 0
    output: int = 0


def top_level_collections(desc: bytes) -> list[Collection]:
    found, stack = [], []
    page, usage, depth, i = 0, None, 0, 0
    bits = count = report = 0
    sizes: dict[tuple[str, int], int] = {}

    def flush():
        if found:
            for kind in ("input", "output"):
                setattr(found[-1], kind, max((n for (k, _), n in sizes.items() if k == kind), default=0) // 8)
        sizes.clear()

    while i < len(desc):
        prefix = desc[i]
        if prefix == 0xFE:  # long item: size byte, tag byte, data
            i += 3 + (desc[i + 1] if i + 1 < len(desc) else 0)
            continue
        size = (0, 1, 2, 4)[prefix & 3]
        value = int.from_bytes(desc[i + 1:i + 1 + size], "little")
        i += 1 + size
        tag = prefix & 0xFC
        if tag == 0x04:  # Usage Page
            page = value
        elif tag == 0x74:  # Report Size
            bits = value
        elif tag == 0x94:  # Report Count
            count = value
        elif tag == 0x84:  # Report ID
            report = value
        elif tag == 0xA4:  # Push
            stack.append((page, bits, count, report))
        elif tag == 0xB4 and stack:  # Pop
            page, bits, count, report = stack.pop()
        elif tag == 0x08 and usage is None:  # Usage; 4-byte ones carry their page
            usage = (value >> 16, value & 0xFFFF) if size == 4 else (None, value)
        elif tag in (0x80, 0x90):  # Input, Output
            kind = ("input" if tag == 0x80 else "output", report)
            sizes[kind] = sizes.get(kind, 0) + bits * count
        elif tag == 0xA0:  # Collection
            if depth == 0:
                flush()
                own = usage or (None, 0)
                found.append(Collection(page if own[0] is None else own[0], own[1]))
            depth += 1
        elif tag == 0xC0:  # End Collection
            depth = max(depth - 1, 0)
        if prefix & 0x0C == 0:  # main items clear the local usage
            usage = None
    flush()
    return found


def top_level_usages(desc: bytes) -> list[tuple[int, int]]:
    """(usage page, usage) of every top-level collection in a report descriptor."""
    return [(c.page, c.usage) for c in top_level_collections(desc)]


@dataclass
class _Node:
    path: str
    bus: int
    vid: int
    pid: int
    name: str
    interface: str
    device: object  # same value for every interface of one physical keyboard
    descriptor: bytes
    usages: list[tuple[int, int]]


def _scan() -> list[_Node]:
    nodes = []
    for node in sorted(glob.glob(os.path.join(HIDRAW_ROOT, "hidraw*"))):
        try:
            with open(os.path.join(node, "device/uevent"), errors="replace") as f:
                info = dict(l.rstrip("\n").split("=", 1) for l in f if "=" in l)
            bus, vid, pid = (int(x, 16) for x in info["HID_ID"].split(":"))
            with open(os.path.join(node, "device/report_descriptor"), "rb") as f:
                desc = f.read()
        except (OSError, KeyError, ValueError):
            continue
        parent = os.path.realpath(os.path.join(node, "device/.."))
        # USB interfaces ("1-1:1.0") of one device share the part before the colon.
        device = parent.rsplit(":", 1)[0] if bus == 0x03 else (bus, vid, pid)
        nodes.append(_Node("/dev/" + os.path.basename(node), bus, vid, pid,
                           info.get("HID_NAME", ""), os.path.basename(parent), device,
                           desc, top_level_usages(desc)))
    return nodes


def _web_controls(nodes: list[_Node]) -> dict:
    """Web-driver keyboards: device -> (control interface, report size)."""
    options: dict[object, list] = {}
    for n in nodes:
        if n.bus == 0x03 and n.vid == WEB_VENDOR_ID and keys.web_board(n.pid, n.name):
            for c in top_level_collections(n.descriptor):
                if c.page in WEB_PAGES and c.output in (32, 64) and c.input == c.output:
                    options.setdefault(n.device, []).append((c.page, n, c.output))
    chosen = {}
    for device, found in options.items():
        # FF68 is the one seen on tested keyboards; otherwise there must be no doubt
        best = [o for o in found if o[0] == 0xFF68] or found
        if len(best) == 1:
            chosen[device] = best[0][1:]
    return chosen


def find_interfaces() -> list[HidInterface]:
    """Interfaces of the attached keyboards that openajazz can drive."""
    nodes = _scan()
    # 0c45:8009 also ships with firmware that has no 0xFF13 page and speaks another
    # protocol, so the id alone isn't enough.
    pro = {n.device for n in nodes if n.bus == 0x03 and n.vid == PRO_VENDOR_ID
           and n.pid in PRO_PRODUCTS and PRO_CONTROL_USAGE in n.usages}
    web = _web_controls([n for n in nodes if n.device not in pro])
    found = []
    for n in nodes:
        if n.device in pro:
            found.append(HidInterface(n.path, n.pid, n.interface, PRO_CONTROL_USAGE in n.usages,
                                      n.bus, keys.AK820_PRO, n.vid))
        elif n.device in web:
            control, size = web[n.device]
            found.append(HidInterface(n.path, n.pid, n.interface, n is control, n.bus,
                                      keys.web_board(n.pid, n.name), n.vid, size))
        # Known USB ids, or any other link (e.g. Bluetooth) from the same
        # vendor that exposes the config collection.
        elif n.vid == VENDOR_ID and (n.pid in PRODUCTS or _is_control_descriptor(n.descriptor)):
            found.append(HidInterface(n.path, n.pid, n.interface,
                                      _is_control_descriptor(n.descriptor), n.bus))
    return found


@dataclass
class OtherInterface:
    """One interface of a keyboard openajazz can't drive (for bug reports only)."""
    path: str
    vendor_id: int
    product_id: int
    name: str
    interface: str
    bus: int
    usages: list[tuple[int, int]]  # (usage page, usage) per top-level collection

    @property
    def connection(self) -> str:
        return BUS_NAMES[self.bus]


def find_other_keyboards() -> list[OtherInterface]:
    """Every interface of the attached keyboards that find_interfaces() finds nothing on.

    USB ids can't tell which of them are AJAZZ boards (some use a chip vendor's
    id), so this returns all keyboards. Nothing here is ever opened or written to.
    """
    supported = {i.path for i in find_interfaces()}
    devices: dict[object, list[_Node]] = {}
    for n in _scan():
        if n.bus in BUS_NAMES:
            devices.setdefault(n.device, []).append(n)
    # Keep whole devices: the settings interface usually isn't the typing one.
    return [OtherInterface(n.path, n.vid, n.pid, n.name, n.interface, n.bus, n.usages)
            for group in devices.values()
            if any((0x01, 0x06) in n.usages for n in group)
            and not any(n.path in supported for n in group) for n in group]


def find_control_interface() -> HidInterface:
    controls = [i for i in find_interfaces() if i.is_control]
    if not controls:
        raise DeviceError("no supported keyboard found "
                          f"(looked for {VENDOR_ID:04x}:a036, {VENDOR_ID:04x}:8fff and "
                          f"{PRO_VENDOR_ID:04x}:8009)")
    # Prefer the wired connection if both the cable and the dongle are present.
    controls.sort(key=lambda i: (i.board is not keys.MAX_PLUS, i.product_id != 0xA036))
    return controls[0]


def encode_delay(release: bool, delay_ms: int) -> int:
    """Macro event timing byte, mirroring sub_4232d0.

    bit7 = release, bits6..5 = time base, bits4..0 = count.
    """
    d = min(max(delay_ms, 0), 31000)
    hi = lo = 0
    if d <= 10:
        count = 1
    elif d <= 310:
        count = d // 10
    elif d <= 1550:
        count, lo = d // 50, 1
    elif d <= 3100:
        count, lo = d // 100, 1  # vendor driver uses the same base as /50 here
    else:
        count, hi, lo = d // 1000, 1, 1
    return (release << 7) | (hi << 6) | (lo << 5) | (count & 0x1F)


@dataclass
class Status:
    battery: int | None
    power: int  # keys.POWER_STATES

    @property
    def power_name(self) -> str:
        return keys.POWER_STATES.get(self.power, f"unknown ({self.power})")

    @property
    def online(self) -> bool:
        return self.power != 0

    @property
    def on_charger(self) -> bool:
        return self.power in (1, 3)


SIMULATED_STATUS = (MAGIC + bytes([CMD_STATUS, 87, 2])).ljust(REPORT_LEN, b"\x00")


class Keyboard:
    board = keys.MAX_PLUS

    def __init__(self, path: str | None = None, dry_run: bool = False, log=None):
        self.dry_run = dry_run
        self.log = log
        self.fd = None
        self.path = path
        if dry_run:
            self.path = path or "(dry-run)"
            return
        if self.path is None:
            self.path = find_control_interface().path
        try:
            self.fd = os.open(self.path, os.O_RDWR | os.O_NONBLOCK)
        except PermissionError as e:
            raise DeviceError(f"permission denied on {self.path}; install the udev rule "
                              "(see README) or run with sudo") from e

    def close(self):
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    # -- transport ---------------------------------------------------------

    def _drain(self):
        while self.fd is not None and select.select([self.fd], [], [], 0)[0]:
            try:
                os.read(self.fd, REPORT_LEN)
            except BlockingIOError:
                break

    def _write(self, report: bytes):
        assert len(report) == REPORT_LEN
        if self.log:
            self.log(report)
        if self.dry_run:
            return
        os.write(self.fd, b"\x00" + report)

    def _read(self, timeout: float) -> bytes | None:
        if self.dry_run:
            return SIMULATED_STATUS
        if not select.select([self.fd], [], [], timeout)[0]:
            return None
        return os.read(self.fd, REPORT_LEN)

    def send(self, cmd: int, args: bytes = b"", reply: bool = False,
             timeout: float = 0.5) -> bytes | None:
        report = (MAGIC + bytes([cmd]) + args).ljust(REPORT_LEN, b"\x00")
        self._drain()
        self._write(report)
        if not reply:
            return None
        time.sleep(0.1)
        deadline = time.monotonic() + timeout
        while (left := deadline - time.monotonic()) > 0:
            resp = self._read(left)
            if resp is None:
                break
            if resp[:4] == MAGIC and resp[4] == cmd:
                return resp
        return None

    def _send_chunks(self, base_cmd: int, data: bytes, count: int, gap: float):
        data = data.ljust(count * CHUNK, b"\x00")
        for i in range(count):
            self.send(base_cmd + i, data[i * CHUNK:(i + 1) * CHUNK])
            time.sleep(gap)

    # -- commands ----------------------------------------------------------

    def status(self) -> Status | None:
        resp = self.send(CMD_STATUS, reply=True)
        if resp is None:
            return None
        battery = resp[5] if resp[5] <= 100 else None
        return Status(battery=battery, power=resp[6])

    def set_light(self, mode: int, brightness: int = keys.DEFAULT_BRIGHTNESS,
                  speed: int = keys.DEFAULT_SPEED, direction: int = 0,
                  color: int = keys.RAINBOW):
        for name, v in (("brightness", brightness), ("speed", speed)):
            if not 1 <= v <= keys.MAX_LEVEL:
                raise ValueError(f"{name} must be 1..{keys.MAX_LEVEL}")
        if direction not in (0, 1):
            raise ValueError("direction must be 0 (left to right) or 1 (right to left)")
        if not 0 <= color < len(keys.PALETTE):
            raise ValueError(f"colour index must be 0..{len(keys.PALETTE) - 1}")
        self.send(CMD_LIGHT, bytes([mode - 1, brightness - 1, speed - 1, direction, color]))
        time.sleep(0.01)

    @staticmethod
    def _led_buffer(colors: dict[int, tuple[int, int, int]]) -> bytes:
        buf = bytearray(LED_SLOTS * 3)
        for led, (r, g, b) in colors.items():
            if 0 <= led < LED_SLOTS:
                buf[led * 3:led * 3 + 3] = bytes((r, g, b))
        return bytes(buf)

    def set_custom_colors(self, colors: dict[int, tuple[int, int, int]],
                          brightness: int = keys.DEFAULT_BRIGHTNESS):
        """Switch to custom mode and store per-LED colours (sub_411130/sub_429ed0).

        07 17 .. -> 0B -> F6..FB is the sequence confirmed on hardware.
        """
        self.set_light(keys.CUSTOM_MODE, brightness)
        self.send(CMD_CUSTOM_BEGIN)
        time.sleep(0.01)
        self._send_chunks(CMD_CUSTOM_BASE, self._led_buffer(colors), 6, 0.003)

    def lights_off(self):
        """No off command exists; an all-black custom map does the job."""
        self.set_custom_colors({}, brightness=1)

    def enter_live_mode(self, mode: int = keys.MUSIC_MODE):
        """Select a host-driven mode (22 music / 23 screen) and open the frame stream.

        Frames are not stored.  When they stop, the keyboard goes back to its
        stored effect on its own (hardware-verified at 20 fps).
        """
        self.set_light(mode, 5, 3)
        self.send(CMD_STREAM_BEGIN)  # the vendor app waits for a reply that never comes
        time.sleep(0.05)

    def send_frame(self, colors: dict[int, tuple[int, int, int]]):
        """One live LED frame (sub_427980).  Call enter_live_mode() first."""
        buf = self._led_buffer(colors)
        for i in range(6):
            self._write((MAGIC + bytes([CMD_FRAME_BASE + i]) +
                         buf[i * CHUNK:(i + 1) * CHUNK]).ljust(REPORT_LEN, b"\x00"))

    def set_sleep(self, option: int):
        """1 = 5 min, 2 = 15 min, 3 = 30 min, 4 = never."""
        self.send(CMD_SLEEP, bytes([option]))

    def set_response(self, gear: int):
        """Key response time gear 1..3 (1 = fastest)."""
        self.send(CMD_RESPONSE, bytes([gear]))

    def set_fn_switch(self, fn_mode: bool):
        self.send(CMD_FN_SWITCH, bytes([1 if fn_mode else 0]))

    def remap(self, layer: int, src: int, dst: int):
        """layer 0 = base, 1 = Fn.  dst = HID usage or media code (0 = disabled?)."""
        self.send(CMD_REMAP, bytes([layer + 1, src, dst]))
        time.sleep(0.2)

    def set_macro(self, layer: int, src: int, events: list[tuple[int, bool, int]],
                  repeat: int = 1):
        """events: (hid code, release?, delay ms).  sub_4106b0 / sub_410c10."""
        if len(events) > 60:
            raise ValueError("at most 60 macro events")
        body = bytearray([layer + 1, src, repeat & 0xFF, len(events)])
        for code, release, delay in events:
            body += bytes([code, encode_delay(release, delay)])
        self._send_chunks(CMD_KEY_CHUNK0, bytes(body), 3, 0.02)
        time.sleep(0.15)

    def reset_keys(self):
        self.send(CMD_RESET_KEYS)
        time.sleep(0.1)

    def factory_reset(self):
        self.send(CMD_FACTORY_RESET)
        time.sleep(0.1)

    def raw(self, data: bytes, reply: bool = False) -> bytes | None:
        return self.send(data[0], data[1:], reply=reply)

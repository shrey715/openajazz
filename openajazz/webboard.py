"""Lighting for the keyboards AJAZZ configures through its web driver (Sonix, 0c45:xxxx).

One protocol covers a whole family (AK820 MAX, AK980 MAX, AK680 MAX, newer AK820s and
more): `AA` output reports, each answered by a `55` input report.  See "Web-driver
family" in PROTOCOL.md.

This is our own implementation.  The protocol was read from AJAZZ's web driver for
interoperability and checked against hcristosm/ak820-linux (MIT, Copyright (c) 2026
hcristosm) and chudoyoodo/ajazz-ak820-max-he (MIT, Copyright (c) 2026 chudoyoodo),
which were both tested on real keyboards.  Notices: THIRD_PARTY_NOTICES.txt.

The same reports also carry firmware updates, calibration and resets, so only the
commands in ALLOWED can be sent, and nothing is written before the keyboard has
identified itself.
"""

from __future__ import annotations

import errno
import fcntl
import os
import select
import threading
import time

from . import keys
from .ak820pro import effect_record, light_record
from .protocol import DeviceError, HidInterface, Status

GET_INFO, GET_EFFECT = 0x10, 0x13
SET_EFFECT, SET_KEY_COLORS = 0x23, 0x24
ALLOWED = frozenset({GET_INFO, GET_EFFECT, SET_EFFECT, SET_KEY_COLORS})

HEADER = 8
INFO_LEN, EFFECT_LEN, TABLE_LEN = 48, 16, 512  # the table is 128 slots of (slot, r, g, b)
TRIES, TIMEOUT, SLOW_TIMEOUT = 3, 0.5, 2.0


def packets(cmd: int, data: bytes, size: int) -> list[bytes]:
    """AA cmd length offset(2) 0 last 0, then the data, in reports of `size` bytes."""
    if cmd not in ALLOWED:
        raise ValueError(f"command {cmd:02x} isn't allowed")
    step = size - HEADER
    out = []
    for at in range(0, len(data), step):
        part = data[at:at + step]
        head = bytes([0xAA, cmd, len(part), at & 0xFF, at >> 8, 0, at + step >= len(data), 0])
        out.append((head + part).ljust(size, b"\0"))
    return out


def effect_data(record: bytes) -> bytes:
    """The AK820 Pro's lighting record, as this firmware takes it."""
    data = bytearray(record[:EFFECT_LEN])
    data[4] = 0xFF  # AJAZZ's driver always sends this
    if data[0] == keys.PRO_MODES_SCROLLING:
        data[11] = 2 if data[11] else 3  # up / down
    return bytes(data)


def color_table(colors: dict[int, tuple[int, int, int]]) -> bytes:
    """openajazz LED numbers -> the whole table; keys without a colour are off."""
    slots = {slot: tuple(colors.get(led, (0, 0, 0))) for led, slot in keys.WEB_SLOT_BY_LED.items()}
    for iso, neighbour in keys.WEB_ISO_SLOTS.items():  # keys we don't draw
        slots[iso] = slots[neighbour]
    return b"".join(bytes([slot, *slots.get(slot, (0, 0, 0))]) for slot in range(TABLE_LEN // 4))


class WebBoard:
    """Not a subclass of the other drivers: their packets mean other things here."""

    def __init__(self, iface: HidInterface | None = None, board: keys.Board | None = None,
                 dry_run: bool = False, log=None):
        self.board = iface.board if iface else board
        self.path = iface.path if iface else "(dry-run)"
        self.size = iface.report_size if iface else 64
        self.dry_run = dry_run
        self.log = log
        self.fd = None
        self.timeout = TIMEOUT
        self._lock = threading.RLock()
        if dry_run:
            return
        try:
            self.fd = os.open(self.path, os.O_RDWR | os.O_NONBLOCK)
        except PermissionError as e:
            raise DeviceError(f"permission denied on {self.path}; run `openajazz udev --install` "
                              "and replug the keyboard, or run with sudo") from e
        try:
            self._identify(iface)
        except OSError as e:
            self.close()
            raise DeviceError(f"couldn't talk to the keyboard: {e}") from e
        except BaseException:
            self.close()
            raise

    def close(self):
        with self._lock:
            if self.fd is not None:
                os.close(self.fd)
                self.fd = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    # -- transport ---------------------------------------------------------

    def _read(self, timeout: float) -> bytes | None:
        if not select.select([self.fd], [], [], max(0, timeout))[0]:
            return None
        report = os.read(self.fd, 4096)
        if not report:
            raise OSError(errno.ENODEV, "keyboard unplugged")
        return report

    def _exchange(self, packet: bytes, timeout: float) -> bytes:
        """Send one report until the keyboard answers it.  Unrelated reports are skipped."""
        for _ in range(TRIES):
            os.write(self.fd, b"\0" + packet)
            end = time.monotonic() + timeout
            while reply := self._read(end - time.monotonic()):
                if reply[:2] == bytes([0x55, packet[1]]):
                    return reply
        raise DeviceError("the keyboard didn't answer. Close other programs or browser tabs that "
                          "use it, then unplug it and plug it back in")

    def _command(self, cmd: int, data: bytes, timeout: float | None = None) -> bytes:
        """Send all of `data`; returns the data of the answers."""
        out = b""
        with self._lock:
            if self.fd is not None:
                fcntl.flock(self.fd, fcntl.LOCK_EX)  # one command at a time, also between processes
                while self._read(0):
                    pass
            try:
                for packet in packets(cmd, data, self.size):
                    if self.log:
                        self.log(packet)
                    if not self.dry_run:
                        out += self._exchange(packet, timeout or self.timeout)[HEADER:self.size]
            finally:
                if self.fd is not None:
                    fcntl.flock(self.fd, fcntl.LOCK_UN)
        return out[:len(data)]

    def _identify(self, iface: HidInterface):
        info = self._command(GET_INFO, bytes(INFO_LEN))
        vid, pid = (int.from_bytes(info[i:i + 2], "little") for i in (4, 6))
        if (vid, pid) != (iface.vendor_id, iface.product_id):
            raise DeviceError(f"the keyboard identified itself as {vid:04x}:{pid:04x} instead of "
                              f"{iface.vendor_id:04x}:{iface.product_id:04x}, so nothing was changed")
        if info[32] == 1:
            raise DeviceError("the keyboard reports damaged firmware, so nothing was changed")
        if info[30] == 1:
            self.timeout = SLOW_TIMEOUT

    # -- lighting ----------------------------------------------------------

    def status(self) -> Status:
        if not self.dry_run and not os.path.exists(self.path):
            raise OSError(errno.ENODEV, "keyboard unplugged", self.path)
        return Status(battery=None, power=keys.POWER_CABLE)

    def set_light(self, mode: int, brightness: int = keys.DEFAULT_BRIGHTNESS,
                  speed: int = keys.DEFAULT_SPEED, direction: int = 0, color: int = keys.RAINBOW):
        self._command(SET_EFFECT, effect_data(effect_record(mode, brightness, speed, direction, color)))

    def set_custom_colors(self, colors: dict[int, tuple[int, int, int]],
                          brightness: int = keys.DEFAULT_BRIGHTNESS):
        if "per-key" not in self.board.can:
            raise DeviceError(f"per-key colours aren't supported on the {self.board.name} yet")
        with self._lock:
            self._command(SET_EFFECT, effect_data(light_record(
                keys.PRO_CUSTOM_EFFECT, (255, 255, 255), brightness=brightness)))
            self._command(SET_KEY_COLORS, color_table(colors), SLOW_TIMEOUT)

    def lights_off(self):
        self._command(SET_EFFECT, effect_data(light_record(0)))

    # -- not supported -----------------------------------------------------

    def _unsupported(self, *_args, **_kwargs):
        raise DeviceError(f"only lighting is supported on the {self.board.name} so far")

    enter_live_mode = send_frame = _unsupported
    set_sleep = set_response = set_fn_switch = _unsupported
    remap = set_macro = reset_keys = factory_reset = raw = _unsupported

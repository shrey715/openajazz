"""Lighting driver for the AK820 Pro family (0c45:8009 / 0c45:800a, HID page 0xFF13).

These boards share a name with the AK820 Max Plus but not its protocol: commands
are 64-byte HID *feature* reports, and every change is a whole session
(begin, announce, data, commit, save).  See "AK820 Pro family" in PROTOCOL.md.

The protocol, key indices and effect list come from these MIT-licensed projects:
  * igordev96/AJAZZ-AK820-Pro-Driver, Copyright (c) 2026 igordev96
  * deddroid/ak820-rs, Copyright (c) 2026 deddroid
  * hcristosm/ak820-linux, Copyright (c) 2026 hcristosm
Full notices: THIRD_PARTY_NOTICES.txt.

This is deliberately not a subclass of protocol.Keyboard: an inherited method
would send the Max Plus's packets to the wrong keyboard.  Remaps and macros are
left out because this firmware only accepts a whole new key table at once, and
the layout is only known for the AK820 Pro itself.
"""

from __future__ import annotations

import errno
import fcntl
import os
import threading
import time

from . import keys
from .protocol import DeviceError, Status

PACKET = 64
TABLE_LEN = 576   # 144 slots of (index, r, g, b), the last two bytes are AA 55
FRAME_LEN = 512
MAX_FPS = 20

CMD_BEGIN, CMD_COMMIT, CMD_SAVE = 0x18, 0x02, 0xF0
CMD_LIGHT, CMD_KEY_COLORS, CMD_LIVE = 0x13, 0x23, 0x20
STATUS_OK = 0x01

PAUSE = 0.035           # the vendor app waits this long around every packet
ANNOUNCE_PAUSE = 0.12   # the firmware needs a moment to enter the data phase
REPLY_TIMEOUT = 3.0

_HIDIOCSFEATURE = 0xC0000000 | (PACKET + 1) << 16 | ord("H") << 8 | 0x06
_HIDIOCGFEATURE = 0xC0000000 | (PACKET + 1) << 16 | ord("H") << 8 | 0x07


def control_packet(cmd: int, count: int = 0) -> bytes:
    """04 <cmd>, with the number of data packets that follow in byte 8."""
    return bytes([0x04, cmd, 0, 0, 0, 0, 0, 0, count]).ljust(PACKET, b"\0")


def light_record(effect: int, rgb: tuple[int, int, int] = (0, 0, 0), rainbow: bool = False,
                 brightness: int = 0, speed: int = 0, direction: int = 0) -> bytes:
    p = bytearray(PACKET)
    p[0] = effect
    p[1:4] = bytes(rgb)
    p[8:12] = bytes([rainbow, brightness, speed, direction])
    p[14:16] = b"\xaa\x55"
    return bytes(p)


def effect_record(mode: int, brightness: int, speed: int, direction: int, color: int) -> bytes:
    """The record for one of keys.PRO_MODES, with our palette colours."""
    if mode not in keys.PRO_MODES or mode == keys.CUSTOM_MODE:
        raise ValueError(f"effect {mode} doesn't exist on this keyboard")
    for name, v in (("brightness", brightness), ("speed", speed)):
        if not 1 <= v <= keys.MAX_LEVEL:
            raise ValueError(f"{name} must be 1..{keys.MAX_LEVEL}")
    if direction not in (0, 1):
        raise ValueError("direction must be 0 or 1")
    if not 0 <= color < len(keys.PALETTE):
        raise ValueError(f"colour index must be 0..{len(keys.PALETTE) - 1}")
    attr = keys.PRO_MODES[mode][1]
    rgb = keys.PALETTE[color][1]
    return light_record(mode - keys.PRO_MODE_BASE, rgb or (255, 0, 0),
                        rgb is None and bool(attr & keys.ATTR_COLOR), brightness, speed,
                        direction if attr & keys.ATTR_DIRECTION else 0)


def by_key_index(colors: dict[int, tuple[int, int, int]]) -> dict[int, tuple[int, int, int]]:
    """openajazz LED numbers (AK820 Max Plus) -> this board's key indices.

    Every key of the board is included, black unless it has a colour.
    """
    return {index: tuple(colors.get(led, (0, 0, 0))) for led, index in keys.PRO_INDEX_BY_LED.items()}


def color_table(colors: dict[int, tuple[int, int, int]]) -> bytes:
    p = bytearray(TABLE_LEN)
    for index, rgb in colors.items():
        p[index * 4:index * 4 + 4] = bytes([index, *rgb])
    p[-2:] = b"\xaa\x55"
    return bytes(p)


def live_data(colors: dict[int, tuple[int, int, int]]) -> bytes:
    return b"".join(bytes([i, *rgb]) for i, rgb in sorted(colors.items())).ljust(FRAME_LEN, b"\0")


class Ak820Pro:
    board = keys.AK820_PRO

    def __init__(self, path: str | None = None, dry_run: bool = False, log=None):
        self.path = path or "(dry-run)"
        self.dry_run = dry_run
        self.log = log
        self.fd = None
        self._lock = threading.RLock()  # the firmware has one reply slot: one session at a time
        self._next_frame = 0.0
        if dry_run:
            return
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

    def _pause(self, seconds: float):
        if not self.dry_run:
            time.sleep(seconds)

    def _set_feature(self, packet: bytes, log: bool = True):
        assert len(packet) == PACKET
        if self.log and log:
            self.log(packet)
        if not self.dry_run:
            fcntl.ioctl(self.fd, _HIDIOCSFEATURE, b"\0" + packet)

    def _get_feature(self) -> bytes | None:
        """The reply slot, or None if this read failed (the next one may work)."""
        buf = bytearray(PACKET + 1)
        try:
            fcntl.ioctl(self.fd, _HIDIOCGFEATURE, buf)
        except OSError:
            return None
        return bytes(buf[1:])

    def _command(self, cmd: int, count: int = 0) -> int | None:
        """Send a command and return the status the firmware stamps on it (None: no answer).

        Until the firmware has handled it, a read returns our own packet with status 0.
        """
        self._pause(PAUSE)
        self._set_feature(control_packet(cmd, count))
        if self.dry_run:
            return STATUS_OK
        deadline = time.monotonic() + REPLY_TIMEOUT
        while time.monotonic() < deadline:
            time.sleep(PAUSE)
            reply = self._get_feature()
            if reply and reply[1] == cmd and reply[3] != 0:
                return reply[3]
        return None

    def _session(self, cmd: int, data: bytes):
        """begin -> announce -> data -> commit -> save.  Stops at the first refusal."""
        packets = [data[i:i + PACKET] for i in range(0, len(data), PACKET)]
        with self._lock:
            for step, count in ((CMD_BEGIN, 0), (cmd, len(packets))):
                self._expect_ok(step, self._command(step, count))
            self._pause(ANNOUNCE_PAUSE)
            for packet in packets:
                self._pause(PAUSE)
                self._set_feature(packet)
            self._expect_ok(CMD_COMMIT, self._command(CMD_COMMIT))
            self._command(CMD_SAVE)

    def _expect_ok(self, cmd: int, status: int | None):
        if status == STATUS_OK:
            return
        self._set_feature(control_packet(CMD_SAVE))  # closes the session, nothing was committed
        raise DeviceError("the keyboard didn't answer" if status is None else
                          f"the keyboard refused the change (command {cmd:02x}, status {status:02x})")

    # -- lighting ----------------------------------------------------------

    def status(self) -> Status:
        """This firmware doesn't report its battery over the cable."""
        if not self.dry_run and not os.path.exists(self.path):
            raise OSError(errno.ENODEV, "keyboard unplugged", self.path)
        return Status(battery=None, power=keys.POWER_CABLE)

    def set_light(self, mode: int, brightness: int = keys.DEFAULT_BRIGHTNESS,
                  speed: int = keys.DEFAULT_SPEED, direction: int = 0,
                  color: int = keys.RAINBOW):
        self._session(CMD_LIGHT, effect_record(mode, brightness, speed, direction, color))

    def set_custom_colors(self, colors: dict[int, tuple[int, int, int]],
                          brightness: int = keys.DEFAULT_BRIGHTNESS):
        with self._lock:
            self._session(CMD_LIGHT, light_record(keys.PRO_CUSTOM_EFFECT, brightness=brightness))
            self._session(CMD_KEY_COLORS, color_table(by_key_index(colors)))

    def lights_off(self):
        self._session(CMD_LIGHT, light_record(0))

    def enter_live_mode(self, mode: int = keys.MUSIC_MODE):
        """Nothing to do: frames show right away, and the saved effect returns when they stop."""

    def send_frame(self, colors: dict[int, tuple[int, int, int]]):
        """One live frame, not saved.  Waits as needed to stay under MAX_FPS."""
        data = live_data(by_key_index(colors))
        with self._lock:
            self._pause(max(0.0, self._next_frame - time.monotonic()))
            self._next_frame = time.monotonic() + 1 / MAX_FPS
            self._pause(0.005)
            self._set_feature(control_packet(CMD_LIVE, len(data) // PACKET), log=False)
            for i in range(0, len(data), PACKET):
                self._pause(0.002)
                self._set_feature(data[i:i + PACKET], log=False)
            self._pause(0.005)
            self._set_feature(control_packet(CMD_COMMIT), log=False)
            self._pause(0.005)
            if not self.dry_run:
                self._get_feature()  # nobody needs it, but reading it keeps the interface in step

    # -- not supported -----------------------------------------------------

    def _unsupported(self, *_args, **_kwargs):
        raise DeviceError(f"only lighting is supported on the {self.board.name} so far")

    set_sleep = set_response = set_fn_switch = _unsupported
    remap = set_macro = reset_keys = factory_reset = raw = _unsupported

"""Opens whichever supported keyboard is attached with the driver that fits it."""

from __future__ import annotations

from . import keys
from .ak820pro import Ak820Pro
from .webboard import WebBoard
from .protocol import DeviceError, Keyboard, find_control_interface, find_interfaces

AnyKeyboard = Keyboard | Ak820Pro | WebBoard


def open_keyboard(path: str | None = None, dry_run: bool = False, log=None) -> AnyKeyboard:
    if dry_run:
        return Keyboard(path, dry_run=True, log=log)
    if path is None:
        iface = find_control_interface()
    else:
        iface = next((i for i in find_interfaces() if i.path == path), None)
    if iface is not None and iface.board is keys.AK820_PRO:
        return Ak820Pro(iface.path, log=log)
    if iface is not None and iface.board in keys.WEB_BOARDS.values():
        if not iface.is_control:
            raise DeviceError(f"{iface.path} isn't the keyboard's control interface")
        return WebBoard(iface, log=log)
    return Keyboard(path or iface.path, log=log)


def connected_board() -> keys.Board:
    """The attached keyboard's board, or the AK820 Max Plus when there is none."""
    try:
        return find_control_interface().board
    except DeviceError:
        return keys.MAX_PLUS

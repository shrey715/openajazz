"""Key, LED and lighting tables recovered from the vendor driver package.

Sources (vendor installer v1.0.4.6):
  * PHYSICAL_KEYS / lighting modes: layouts/kb-k600t.xml
  * MEDIA codes: XYUI.dll  KeyFuncControl::InitItemInfo item data
  * HID usages: USB HID Usage Tables, keyboard page (0x07)
  * PRO_*: see ak820pro.py
"""

from dataclasses import dataclass

# HID keyboard-page usages, canonical lowercase names.
HID_USAGES = {
    **{chr(ord("a") + i): 0x04 + i for i in range(26)},
    **{str((i + 1) % 10): 0x1E + i for i in range(10)},
    "enter": 0x28, "esc": 0x29, "backspace": 0x2A, "tab": 0x2B, "space": 0x2C,
    "minus": 0x2D, "equal": 0x2E, "lbracket": 0x2F, "rbracket": 0x30,
    "backslash": 0x31, "semicolon": 0x33, "quote": 0x34, "grave": 0x35,
    "comma": 0x36, "period": 0x37, "slash": 0x38, "capslock": 0x39,
    **{f"f{i}": 0x3A + i - 1 for i in range(1, 13)},
    **{f"f{i}": 0x68 + i - 13 for i in range(13, 25)},
    "printscreen": 0x46, "scrolllock": 0x47, "pause": 0x48, "insert": 0x49,
    "home": 0x4A, "pageup": 0x4B, "delete": 0x4C, "end": 0x4D, "pagedown": 0x4E,
    "right": 0x4F, "left": 0x50, "down": 0x51, "up": 0x52, "numlock": 0x53,
    "kp_slash": 0x54, "kp_asterisk": 0x55, "kp_minus": 0x56, "kp_plus": 0x57,
    "kp_enter": 0x58, **{f"kp{(i + 1) % 10}": 0x59 + i for i in range(10)},
    "kp_dot": 0x63, "app": 0x65,
    "lctrl": 0xE0, "lshift": 0xE1, "lalt": 0xE2, "lwin": 0xE3,
    "rctrl": 0xE4, "rshift": 0xE5, "ralt": 0xE6, "rwin": 0xE7,
}

ALIASES = {
    "escape": "esc", "return": "enter", "del": "delete", "ins": "insert",
    "pgup": "pageup", "pgdn": "pagedown", "caps": "capslock", "bksp": "backspace",
    "ctrl": "lctrl", "shift": "lshift", "alt": "lalt", "win": "lwin",
    "super": "lwin", "meta": "lwin", "menu": "app", "`": "grave", "-": "minus",
    "=": "equal", "[": "lbracket", "]": "rbracket", "\\": "backslash",
    ";": "semicolon", "'": "quote", ",": "comma", ".": "period", "/": "slash",
}

# Single-byte "multimedia" function codes understood by the firmware
# (XYUI.dll KeyFuncControl item data, observed 0xE8..0xF9).
MEDIA_CODES = {
    "media": 0xE8, "voldown": 0xE9, "volup": 0xEA, "mute": 0xEB, "stop": 0xEC,
    "prev": 0xED, "playpause": 0xEE, "next": 0xEF, "email": 0xF0,
    "www_home": 0xF1, "calculator": 0xF2, "www_back": 0xF3, "www_forward": 0xF4,
    "www_stop": 0xF5, "www_refresh": 0xF6, "www_search": 0xF7,
    "www_favorites": 0xF8, "mycomputer": 0xF9,
}

FN_CODE = 0xAF  # vendor code for the Fn key in the layout file

# (hid code, legend, led/matrix index, row, column) for the 82 physical keys.
PHYSICAL_KEYS = [
    (0x29, "Esc", 15, 0, 0), (0x3A, "F1", 14, 0, 1), (0x3B, "F2", 13, 0, 2),
    (0x3C, "F3", 12, 0, 3), (0x3D, "F4", 11, 0, 4), (0x3E, "F5", 10, 0, 5),
    (0x3F, "F6", 9, 0, 6), (0x40, "F7", 8, 0, 7), (0x41, "F8", 7, 0, 8),
    (0x42, "F9", 6, 0, 9), (0x43, "F10", 5, 0, 10), (0x44, "F11", 4, 0, 11),
    (0x45, "F12", 3, 0, 12), (0x4C, "Del", 43, 0, 13),
    (0x35, "`", 16, 1, 0), (0x1E, "1", 17, 1, 1), (0x1F, "2", 18, 1, 2),
    (0x20, "3", 19, 1, 3), (0x21, "4", 20, 1, 4), (0x22, "5", 21, 1, 5),
    (0x23, "6", 22, 1, 6), (0x24, "7", 23, 1, 7), (0x25, "8", 24, 1, 8),
    (0x26, "9", 25, 1, 9), (0x27, "0", 26, 1, 10), (0x2D, "-", 27, 1, 11),
    (0x2E, "=", 28, 1, 12), (0x2A, "Bksp", 29, 1, 13), (0x4A, "Home", 31, 1, 14),
    (0x2B, "Tab", 57, 2, 0), (0x14, "Q", 56, 2, 1), (0x1A, "W", 55, 2, 2),
    (0x08, "E", 54, 2, 3), (0x15, "R", 53, 2, 4), (0x17, "T", 52, 2, 5),
    (0x1C, "Y", 51, 2, 6), (0x18, "U", 50, 2, 7), (0x0C, "I", 49, 2, 8),
    (0x12, "O", 48, 2, 9), (0x13, "P", 47, 2, 10), (0x2F, "[", 46, 2, 11),
    (0x30, "]", 45, 2, 12), (0x31, "\\", 44, 2, 13), (0x4B, "PgUp", 32, 2, 14),
    (0x39, "Caps", 58, 3, 0), (0x04, "A", 59, 3, 1), (0x16, "S", 60, 3, 2),
    (0x07, "D", 61, 3, 3), (0x09, "F", 62, 3, 4), (0x0A, "G", 63, 3, 5),
    (0x0B, "H", 64, 3, 6), (0x0D, "J", 65, 3, 7), (0x0E, "K", 66, 3, 8),
    (0x0F, "L", 67, 3, 9), (0x33, ";", 68, 3, 10), (0x34, "'", 69, 3, 11),
    (0x28, "Enter", 70, 3, 12), (0x4E, "PgDn", 41, 3, 13),
    (0xE1, "Shift", 90, 4, 0), (0x1D, "Z", 89, 4, 1), (0x1B, "X", 88, 4, 2),
    (0x06, "C", 87, 4, 3), (0x19, "V", 86, 4, 4), (0x05, "B", 85, 4, 5),
    (0x11, "N", 84, 4, 6), (0x10, "M", 83, 4, 7), (0x36, ",", 82, 4, 8),
    (0x37, ".", 81, 4, 9), (0x38, "/", 80, 4, 10), (0xE5, "Shift", 79, 4, 11),
    (0x52, "↑", 78, 4, 12), (0x4D, "End", 42, 4, 13),
    (0xE0, "Ctrl", 91, 5, 0), (0xE3, "Win", 92, 5, 1), (0xE2, "Alt", 93, 5, 2),
    (0x2C, "Space", 94, 5, 3), (0xE6, "Alt", 95, 5, 4), (FN_CODE, "Fn", 97, 5, 5),
    (0xE4, "Ctrl", 98, 5, 6), (0x50, "←", 99, 5, 7), (0x51, "↓", 100, 5, 8),
    (0x4F, "→", 101, 5, 9),
]

LED_BY_CODE = {code: led for code, _, led, _, _ in PHYSICAL_KEYS}

# Key geometry on a standard 75% unit grid (1u keys, 0.25u gaps, lowered arrow
# cluster).  The vendor layout file has the same keys but ragged coordinates,
# so drawing uses this instead.  Rects are (x, y, w, h) in vendor-ish pixels
# (33 px per unit), keyed by LED index.
UNIT = 33
_ROW_Y = [0, 1.25, 2.25, 3.25, 4.25, 5.25]
# per row, in PHYSICAL_KEYS column order: (gap before, width, extra y)
_ROW_SPECS = {
    0: [(0, 1, 0)] + [(0.25 if i in (0, 4, 8) else 0, 1, 0) for i in range(12)] + [(1.5, 1, 0)],
    1: [(0, 1, 0)] * 13 + [(0, 2, 0), (0.25, 1, 0)],
    2: [(0, 1.5, 0)] + [(0, 1, 0)] * 12 + [(0, 1.5, 0), (0.25, 1, 0)],
    3: [(0, 1.75, 0)] + [(0, 1, 0)] * 11 + [(0, 2.25, 0), (0.25, 1, 0)],
    4: [(0, 2.25, 0)] + [(0, 1, 0)] * 10 + [(0, 1.75, 0), (0.25, 1, 0.25), (0, 1, 0)],
    5: [(0, 1.25, 0)] * 3 + [(0, 6.25, 0)] + [(0, 1, 0)] * 3 + [(0.25, 1, 0.25)] + [(0, 1, 0.25)] * 2,
}


def _build_rects() -> dict[int, tuple[int, int, int, int]]:
    rects = {}
    for row, spec in _ROW_SPECS.items():
        keys_in_row = sorted((k for k in PHYSICAL_KEYS if k[3] == row), key=lambda k: k[4])
        assert len(keys_in_row) == len(spec), f"row {row} spec mismatch"
        x = 0.0
        for (_, _, led, _, _), (gap, width, dy) in zip(keys_in_row, spec):
            x += gap
            rects[led] = (round(30 + x * UNIT), round(40 + (_ROW_Y[row] + dy) * UNIT),
                          round(width * UNIT), UNIT)
            x += width
    return rects


KEY_RECTS = _build_rects()

# Lighting modes enabled in kb-k600t.xml.  attribute bits: 1 brightness,
# 2 speed, 4 direction, 64 colour, 256 custom per-key, 512/1024 host-driven.
ATTR_BRIGHTNESS, ATTR_SPEED, ATTR_DIRECTION, ATTR_COLOR = 1, 2, 4, 64
LIGHT_MODES = {
    1: ("Left and right ripples", 71), 2: ("Starry dots", 3),
    3: ("Up and down ripples", 71), 4: ("Bidirectional ejection", 67),
    5: ("Spectral cycle", 3), 6: ("Kaleidoscope", 71),
    7: ("Static constant light", 65), 8: ("Overall breathing", 67),
    9: ("Cross operation", 71), 11: ("Single key breathing", 67),
    12: ("Jiangshan picture scroll", 67), 15: ("Top three, bottom three", 67),
    16: ("Rain falling pavilion", 67), 17: ("Windmill", 67),
    18: ("Sine wave", 67), 19: ("Galloping horse", 71),
    22: ("Music rhythm (host driven)", 512), 23: ("Screen rhythm (host driven)", 1024),
    24: ("Custom per-key", 256),
}
# Short names for the CLI (same slugs as prasoondev/ajazz-linux).
EFFECT_SLUGS = {
    "ripple-lr": 1, "starry": 2, "ripple-ud": 3, "ejection": 4, "spectrum": 5,
    "kaleidoscope": 6, "static": 7, "breathing": 8, "cross": 9, "key-breathing": 11,
    "scroll": 12, "top-bottom": 15, "rain": 16, "windmill": 17, "sine": 18,
    "galloping": 19, "music": 22, "screen": 23, "custom": 24,
}
SLUG_BY_MODE = {mode: slug for slug, mode in EFFECT_SLUGS.items()}
CUSTOM_MODE, MUSIC_MODE, SCREEN_MODE = 24, 22, 23

# AK820 Pro family (0c45:8009).  Effect list and key indices from the MIT-licensed
# igordev96/AJAZZ-AK820-Pro-Driver, deddroid/ak820-rs and hcristosm/ak820-linux.
# Our mode number is 100 + the firmware's, so it never clashes with LIGHT_MODES.
PRO_MODE_BASE = 100
PRO_CUSTOM_EFFECT = 0x80  # the firmware's number for per-key colours
PRO_MODES = {
    101: ("Static", 65), 102: ("Single on", 67), 103: ("Single off", 67),
    104: ("Glittering", 67), 105: ("Falling", 67), 106: ("Colourful", 3),
    107: ("Breathing", 67), 108: ("Spectrum", 3), 109: ("Outward", 67),
    110: ("Scrolling (down / up)", 71), 111: ("Rolling", 71), 112: ("Rotating", 71),
    113: ("Explode", 67), 114: ("Launch", 67), 115: ("Ripples", 67),
    116: ("Flowing", 71), 117: ("Pulsating", 67), 118: ("Tilt", 71),
    119: ("Shuttle", 67), CUSTOM_MODE: LIGHT_MODES[CUSTOM_MODE],
}
PRO_SLUGS = {
    "static": 101, "single-on": 102, "single-off": 103, "glittering": 104, "falling": 105,
    "colourful": 106, "breathing": 107, "spectrum": 108, "outward": 109, "scrolling": 110,
    "rolling": 111, "rotating": 112, "explode": 113, "launch": 114, "ripples": 115,
    "flowing": 116, "pulsating": 117, "tilt": 118, "shuttle": 119, "custom": CUSTOM_MODE,
}
# On-screen previews borrow the closest formula in effects.py.
PRO_PREVIEW_AS = {
    101: 7, 102: 11, 103: 11, 104: 2, 105: 3, 106: 5, 107: 8, 108: 5, 109: 6, 110: 3,
    111: 1, 112: 17, 113: 6, 114: 9, 115: 6, 116: 18, 117: 8, 118: 1, 119: 9,
}
# HID usage -> key index (also the light index).  This board has no End key.
PRO_KEY_INDEX = {
    0x29: 1, **{0x3A + i: 2 + i for i in range(12)}, 0x4C: 119,          # Esc F1..F12 Del
    0x35: 19, **{0x1E + i: 20 + i for i in range(10)}, 0x2D: 30, 0x2E: 31, 0x2A: 103, 0x4A: 117,
    0x2B: 37, **{c: 38 + i for i, c in enumerate(
        (0x14, 0x1A, 0x08, 0x15, 0x17, 0x1C, 0x18, 0x0C, 0x12, 0x13, 0x2F, 0x30))}, 0x31: 67, 0x4B: 118,
    0x39: 55, **{c: 56 + i for i, c in enumerate(
        (0x04, 0x16, 0x07, 0x09, 0x0A, 0x0B, 0x0D, 0x0E, 0x0F, 0x33, 0x34))}, 0x28: 85, 0x4E: 121,
    0xE1: 73, **{c: 74 + i for i, c in enumerate(
        (0x1D, 0x1B, 0x06, 0x19, 0x05, 0x11, 0x10, 0x36, 0x37, 0x38, 0xE5))}, 0x52: 101,
    0xE0: 91, 0xE3: 92, 0xE2: 93, 0x2C: 94, 0xE6: 95, FN_CODE: 96, 0xE4: 98,
    0x50: 99, 0x51: 100, 0x4F: 102,
}
PRO_INDEX_BY_LED = {LED_BY_CODE[code]: index for code, index in PRO_KEY_INDEX.items()}
PRO_MODES_SCROLLING = 10  # the one effect that runs up / down

# AJAZZ's web-driver family (webboard.py) has the same effects, but counts keys from 0 in
# rows of 16 where the AK820 Pro counts from 1 in rows of 18.  The conversion is
# hcristosm/ak820-linux's, and holds for every layout in AJAZZ's web driver.
WEB_SLOT_BY_LED = {led: (i - 1) // 18 * 16 + (i - 1) % 18 for led, i in PRO_INDEX_BY_LED.items()}
WEB_SLOT_BY_LED[LED_BY_CODE[0x4D]] = 107  # End
WEB_ISO_SLOTS = {97: 76, 98: 64}  # ISO keys next to Enter and left Shift copy those

ALL_MODES = {**LIGHT_MODES, **PRO_MODES}


@dataclass(frozen=True, eq=False)
class Board:
    """What the apps need to know about a keyboard model."""
    name: str
    modes: dict
    slugs: dict
    static_mode: int
    can: frozenset  # keys (remaps, macros, settings), per-key, live (preview and music sync)

    def slug(self, mode: int) -> str:
        return next((s for s, m in self.slugs.items() if m == mode), "")

    def fit_mode(self, mode: int) -> int:
        """`mode` if this board has it as a stored effect, else its static effect."""
        ok = mode in self.modes and mode not in (MUSIC_MODE, SCREEN_MODE)
        return mode if ok else self.static_mode


MAX_PLUS = Board("AK820 Max Plus", LIGHT_MODES, EFFECT_SLUGS, 7, frozenset({"keys", "per-key", "live"}))
AK820_PRO = Board("AK820 Pro family", PRO_MODES, PRO_SLUGS, 101, frozenset({"per-key", "live"}))

# Web-driver family: USB product id -> the product names seen with it.  An id alone isn't
# enough, 8044 is three different keyboards.  Per-key colours only where the layout is
# the one we draw; on the others the keys we don't know would go dark.
WEB_PRODUCTS = {
    0x8006: ("AK870MC",), 0x8009: ("AK820", "AK980 PRO"), 0x800A: ("AK820", "820PRO"),
    0x800D: ("AJAZZ SK98",), 0x800F: ("AJAZZ SK98",), 0x8029: ("AK980 PRO",), 0x8033: ("AK820MAX",),
    0x8039: ("AK980 PRO",), 0x8043: ("AK980 MAX",), 0x8044: ("AK820MAX", "AJAZZ AK029", "QS87"),
    0x8045: ("AJAZZ AK029",), 0x8046: ("AJAZZ AK029",), 0x8049: ("820PRO",),
    **{pid: ("AK980 MAX",) for pid in range(0x8050, 0x8055)}, 0x8070: ("AK820MAX",),
    0x8099: ("AK820",), 0x80A0: ("AK820MAX",), 0x80B0: ("AK820MAX",), 0x80B1: ("AK820MAX",),
    0x80B2: ("AJAZZ AK680 MAX",), 0x80B4: ("AJAZZ AK680 MAX",), 0x80B7: ("AJAZZ ALUX75 PRO",),
    0x80BC: ("AJAZZ AK680 V2",), 0x80C1: ("AJAZZ AK680 V2",), 0x80C2: ("AJAZZ AK680 V2",),
    0x80D5: ("AJAZZ AK039",), 0x80D6: ("AJAZZ AK039",), 0x8802: ("AK980 PRO", "AJAZZ AK980 V2 PRO"),
    0x8803: ("AJAZZ AK980 V2 PRO",), **{pid: ("AK820",) for pid in range(0x880D, 0x8813)},
}
WEB_PER_KEY = ("AK820", "820PRO", "AK820MAX")
_WEB_NAMES = {"AK820": "AK820 Pro", "820PRO": "AK820 Pro", "AK820MAX": "AK820 MAX"}
WEB_BOARDS = {
    product: Board(_WEB_NAMES.get(product, product.removeprefix("AJAZZ ")),
                   PRO_MODES if product in WEB_PER_KEY else
                   {m: v for m, v in PRO_MODES.items() if m != CUSTOM_MODE},
                   PRO_SLUGS, 101, frozenset({"per-key"} if product in WEB_PER_KEY else ()))
    for product in sorted({p for names in WEB_PRODUCTS.values() for p in names})}


def web_board(product_id: int, name: str) -> Board | None:
    """The board for a USB id and product name (Linux puts the manufacturer in front)."""
    words = f" {name.strip().lower()}"
    return next((WEB_BOARDS[p] for p in sorted(WEB_PRODUCTS.get(product_id, ()), key=len, reverse=True)
                 if words.endswith(f" {p.lower()}")), None)
DEFAULT_BRIGHTNESS, DEFAULT_SPEED, MAX_LEVEL = 5, 4, 5

# Fixed effect palette, colorindex 0..7 (vendor buttons 0x58..0x5F).
# Confirmed on hardware by prasoondev/ajazz-linux.
PALETTE = [
    ("red", (255, 0, 0)), ("green", (0, 255, 0)), ("blue", (0, 0, 255)),
    ("yellow", (255, 255, 0)), ("magenta", (255, 0, 255)), ("cyan", (0, 255, 255)),
    ("white", (255, 255, 255)), ("rainbow", None),
]
PALETTE_INDEX = {name: i for i, (name, _) in enumerate(PALETTE)}
RAINBOW = PALETTE_INDEX["rainbow"]
DIRECTIONS = {"left-to-right": 0, "right-to-left": 1}  # hardware-verified

# Status reply byte 6 (hardware-verified by prasoondev/ajazz-linux).
POWER_STATES = {0: "no keyboard / no data", 1: "charging", 2: "on battery",
                3: "fully charged"}
POWER_CABLE = 4  # ours: AK820 Pro family, which doesn't report its battery over the cable
POWER_STATES[POWER_CABLE] = "on the cable"


def effect_mode(name: str, board: Board = MAX_PLUS) -> int:
    """Lighting mode from a slug ('breathing'), a number ('8') or a name prefix."""
    n = name.strip().lower()
    if n.isdigit():
        return int(n)
    if n in board.slugs:
        return board.slugs[n]
    hits = [m for m, (title, _) in board.modes.items() if title.lower().startswith(n)]
    if len(hits) == 1:
        return hits[0]
    raise KeyError(f"unknown effect '{name}' (try `openajazz modes`)")


def palette_index(name: str) -> int:
    n = name.strip().lower()
    if n.isdigit() and int(n) < len(PALETTE):
        return int(n)
    if n in PALETTE_INDEX:
        return PALETTE_INDEX[n]
    raise KeyError(f"unknown palette colour '{name}' "
                   f"({', '.join(PALETTE_INDEX)})")


def direction_value(name: str) -> int:
    n = name.strip().lower()
    aliases = {"0": 0, "1": 1, "ltr": 0, "rtl": 1, "right": 0, "left": 1,
               "left-to-right": 0, "right-to-left": 1}
    if n not in aliases:
        raise KeyError(f"unknown direction '{name}' (left-to-right / right-to-left)")
    return aliases[n]


def _norm(name: str) -> str:
    n = name.strip().lower()
    return ALIASES.get(n, n)


def key_code(name: str) -> int:
    """Physical key / HID usage from a name ('a', 'f5', 'lctrl') or hex ('0x29')."""
    if name.lower().startswith("0x"):
        return int(name, 16)
    n = _norm(name)
    if n == "fn":
        return FN_CODE
    if n in HID_USAGES:
        return HID_USAGES[n]
    raise KeyError(f"unknown key '{name}'")


def target_code(name: str) -> int:
    """Remap target: a HID key name, a media function name, or hex."""
    n = _norm(name)
    if n in MEDIA_CODES:
        return MEDIA_CODES[n]
    return key_code(name)


def code_name(code: int) -> str:
    for table in (HID_USAGES, MEDIA_CODES):
        for name, c in table.items():
            if c == code:
                return name
    return "fn" if code == FN_CODE else f"0x{code:02x}"

"""Keyboard shortcut parsing shared by the overlay hotkey thread and the UI."""

from __future__ import annotations

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008

_NAMED = {
    "SPACE": 0x20, "ENTER": 0x0D, "RETURN": 0x0D, "ESC": 0x1B, "ESCAPE": 0x1B,
    "TAB": 0x09, "BACKSPACE": 0x08, "DELETE": 0x2E, "DEL": 0x2E, "INSERT": 0x2D,
    "HOME": 0x24, "END": 0x23, "PAGEUP": 0x21, "PAGEDOWN": 0x22,
    "UP": 0x26, "DOWN": 0x28, "LEFT": 0x25, "RIGHT": 0x27,
    "`": 0xC0, "-": 0xBD, "=": 0xBB, "[": 0xDB, "]": 0xDD, "\\": 0xDC, ";": 0xBA,
    "'": 0xDE, ",": 0xBC, ".": 0xBE, "/": 0xBF,
}
for _i in range(1, 25):
    _NAMED[f"F{_i}"] = 0x6F + _i  # F1=0x70 .. F24=0x87


def _parse(text: str) -> tuple[int, int, str]:
    s = (text or "").strip()
    if not s:
        raise ValueError("shortcut is blank")
    parts = [p.strip() for p in s.replace("-", "+").split("+") if p.strip()]
    if not parts:
        raise ValueError("shortcut is blank")
    mods = 0
    key = None
    for part in parts:
        up = part.upper()
        if up in {"CTRL", "CONTROL"}:
            mods |= MOD_CONTROL
        elif up in {"ALT", "OPTION"}:
            mods |= MOD_ALT
        elif up == "SHIFT":
            mods |= MOD_SHIFT
        elif up in {"WIN", "WINDOWS", "META", "SUPER"}:
            mods |= MOD_WIN
        else:
            if key is not None:
                raise ValueError(f"more than one key in {text!r}")
            key = up
    if key is None:
        raise ValueError(f"shortcut {text!r} has no key")
    if key in _NAMED:
        vk = _NAMED[key]
    elif len(key) == 1 and key.isascii() and key.isalnum():
        vk = ord(key)
    else:
        raise ValueError(f"unknown key {key!r}")
    return mods, vk, key


def parse_shortcut(text: str) -> tuple[int, int]:
    """'Ctrl+Alt+Q' -> (modifier mask, virtual-key code). Raises ValueError."""
    mods, vk, _key = _parse(text)
    if mods == 0 and vk not in {0x70 + i for i in range(24)}:
        raise ValueError("a shortcut needs Ctrl, Alt, Shift or Win")
    return mods, vk


def parse_hotkey(text: str, allow_single: bool = True) -> tuple[int, int]:
    """Parse a voice hotkey: a combo ('Ctrl+Alt+Q') or one key ('Space')."""
    mods, vk, _key = _parse(text)
    if mods == 0 and not allow_single:
        raise ValueError("a shortcut needs Ctrl, Alt, Shift or Win")
    return mods, vk


def _key_display(vk: int) -> str:
    for name, code in _NAMED.items():
        if code == vk and len(name) > 1:
            return name.title()
    for ch, code in _NAMED.items():
        if code == vk and len(ch) == 1:
            return ch
    if 0x30 <= vk <= 0x5A:
        return chr(vk)
    return f"VK{vk:02X}"


def format_shortcut(mods: int, vk: int) -> str:
    parts = []
    if mods & MOD_CONTROL:
        parts.append("Ctrl")
    if mods & MOD_ALT:
        parts.append("Alt")
    if mods & MOD_SHIFT:
        parts.append("Shift")
    if mods & MOD_WIN:
        parts.append("Win")
    parts.append(_key_display(vk))
    return "+".join(parts)


def normalize_hotkey(text: str) -> str:
    """Canonical storage form: 'Space', 'Ctrl+Alt+Q', 'F8'. Raises ValueError."""
    mods, vk = parse_hotkey(text, allow_single=True)
    return format_shortcut(mods, vk)


def display_hotkey(text: str) -> str:
    """Human label: 'Double-tap Space' for single keys, else the combo."""
    try:
        mods, vk = parse_hotkey(text, allow_single=True)
    except ValueError:
        return (text or "").strip()
    label = format_shortcut(mods, vk)
    return label if mods else f"Double-tap {label}"


def hotkey_from_key_event(key: str, ctrl: bool = False, alt: bool = False, shift: bool = False,
                          meta: bool = False) -> str | None:
    """Turn a browser KeyboardEvent into a hotkey string, or None if unusable."""
    mods = 0
    if ctrl:
        mods |= MOD_CONTROL
    if alt:
        mods |= MOD_ALT
    if shift:
        mods |= MOD_SHIFT
    if meta:
        mods |= MOD_WIN
    raw = key or ""
    if raw == " ":
        return format_shortcut(mods, _NAMED["SPACE"])
    k = raw.strip()
    if not k or k in {"Control", "Alt", "Shift", "Meta", "OS", "CapsLock", "Dead"}:
        return None
    if len(k) == 1:
        name = k.upper()
        if name in _NAMED:
            return format_shortcut(mods, _NAMED[name])
        if name.isascii() and name.isalnum():
            return format_shortcut(mods, ord(name))
        return None
    up = k.upper()
    if up in _NAMED:
        return format_shortcut(mods, _NAMED[up])
    return None

"""Virtual-key and modifier-mask parsing/formatting for configurable key bindings."""

from __future__ import annotations

# Modifier bitmask constants (frozen contract with tray_app and settings_ui)
MOD_NONE = 0
MOD_CTRL = 1
MOD_ALT = 2
MOD_SHIFT = 4

# Default volume virtual-key codes
VK_VOLUME_MUTE = 0xAD
VK_VOLUME_DOWN = 0xAE
VK_VOLUME_UP = 0xAF

# Default binding strings (frozen contract with tray_app and settings_ui)
DEFAULT_KEY_VOLUME_UP = "VolumeUp"
DEFAULT_KEY_VOLUME_DOWN = "VolumeDown"
DEFAULT_KEY_VOLUME_MUTE = "VolumeMute"

# Modifier virtual-key codes (Shift/Ctrl/Alt/Win)
_MODIFIER_VKS: frozenset[int] = frozenset(
    {
        0x10,  # VK_SHIFT
        0x11,  # VK_CONTROL
        0x12,  # VK_MENU
        0x5B,  # VK_LWIN
        0x5C,  # VK_RWIN
        0xA0,  # VK_LSHIFT
        0xA1,  # VK_RSHIFT
        0xA2,  # VK_LCONTROL
        0xA3,  # VK_RCONTROL
        0xA4,  # VK_LMENU
        0xA5,  # VK_RMENU
    }
)

_MODIFIER_NAMES: dict[str, int] = {
    "ctrl": MOD_CTRL,
    "control": MOD_CTRL,
    "alt": MOD_ALT,
    "shift": MOD_SHIFT,
}


def _build_key_tables() -> tuple[dict[str, int], dict[int, str]]:
    canonical: list[tuple[str, int]] = [
        ("VolumeUp", VK_VOLUME_UP),
        ("VolumeDown", VK_VOLUME_DOWN),
        ("VolumeMute", VK_VOLUME_MUTE),
        ("MediaNext", 0xB0),
        ("MediaPrev", 0xB1),
        ("MediaPlayPause", 0xB3),
        ("Up", 0x26),
        ("Down", 0x28),
        ("Left", 0x25),
        ("Right", 0x27),
        ("PageUp", 0x21),
        ("PageDown", 0x22),
        ("Home", 0x24),
        ("End", 0x23),
        ("Insert", 0x2D),
        ("Delete", 0x2E),
        ("Space", 0x20),
        ("Add", 0x6B),
        ("Subtract", 0x6D),
    ]

    for i in range(1, 25):
        canonical.append((f"F{i}", 0x6F + i))  # F1=0x70 .. F24=0x87

    for code in range(ord("A"), ord("Z") + 1):
        canonical.append((chr(code), code))  # A=0x41 .. Z=0x5A

    for digit in range(10):
        canonical.append((str(digit), 0x30 + digit))  # 0=0x30 .. 9=0x39

    for digit in range(10):
        canonical.append((f"Numpad{digit}", 0x60 + digit))  # Numpad0=0x60 .. Numpad9=0x69

    name_to_vk: dict[str, int] = {}
    vk_to_name: dict[int, str] = {}
    for name, vk in canonical:
        name_to_vk[name.lower()] = vk
        vk_to_name[vk] = name
    return name_to_vk, vk_to_name


_NAME_TO_VK, _VK_TO_NAME = _build_key_tables()


def is_modifier_vk(vk: int) -> bool:
    """Return True if vk is a Shift, Ctrl, Alt, or Win modifier virtual key."""
    return int(vk) in _MODIFIER_VKS


def parse_binding(spec: str, default_vk: int) -> tuple[int, int]:
    """Parse a keybinding string like 'Ctrl+Alt+Up' into (vk_code, mod_mask).

    Falls back to (default_vk, MOD_NONE) on invalid input.
    """
    if not isinstance(spec, str):
        return (int(default_vk), MOD_NONE)

    trimmed = spec.strip()
    if not trimmed:
        return (int(default_vk), MOD_NONE)

    parts = [part.strip() for part in trimmed.split("+")]
    if any(not part for part in parts):
        return (int(default_vk), MOD_NONE)

    mod_mask = MOD_NONE
    for mod_part in parts[:-1]:
        bit = _MODIFIER_NAMES.get(mod_part.lower())
        if bit is None:
            return (int(default_vk), MOD_NONE)
        mod_mask |= bit

    key_part = parts[-1].lower()
    vk = _NAME_TO_VK.get(key_part)
    if vk is None:
        if key_part.startswith("vk_0x") and len(key_part) > 5:
            try:
                parsed = int(key_part[5:], 16)
            except ValueError:
                return (int(default_vk), MOD_NONE)
            if 1 <= parsed <= 0xFE and not is_modifier_vk(parsed):
                vk = parsed
            else:
                return (int(default_vk), MOD_NONE)
        else:
            return (int(default_vk), MOD_NONE)

    if is_modifier_vk(vk):
        return (int(default_vk), MOD_NONE)

    return (vk, mod_mask)


def format_binding(vk: int, mod_mask: int) -> str:
    """Format a (vk, mod_mask) pair into a canonical string like 'Ctrl+Alt+Up'."""
    vk_int = int(vk) & 0xFF
    mask_int = int(mod_mask) & (MOD_CTRL | MOD_ALT | MOD_SHIFT)

    parts: list[str] = []
    if mask_int & MOD_CTRL:
        parts.append("Ctrl")
    if mask_int & MOD_ALT:
        parts.append("Alt")
    if mask_int & MOD_SHIFT:
        parts.append("Shift")

    key_name = _VK_TO_NAME.get(vk_int, f"VK_0x{vk_int:02X}")
    parts.append(key_name)
    return "+".join(parts)


def normalize_binding(spec: str, default_vk: int) -> str:
    """Parse and format a keybinding string into its canonical representation."""
    vk, mod_mask = parse_binding(spec, default_vk)
    return format_binding(vk, mod_mask)

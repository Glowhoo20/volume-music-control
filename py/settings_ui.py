"""Dark-themed, zero-dependency tkinter Settings & Key Bindings GUI (v1.1.0).

Launched as a short-lived subprocess by the resident tray app:
    pythonw.exe -m py.settings_ui <config_path> [tray_hwnd]

So the tray process keeps 0 extra RAM when the settings window is closed.
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import json
import os
import sys
import tkinter as tk
from tkinter import messagebox, ttk

from py.keybindings import (
    DEFAULT_KEY_VOLUME_DOWN,
    DEFAULT_KEY_VOLUME_MUTE,
    DEFAULT_KEY_VOLUME_UP,
    MOD_ALT,
    MOD_CTRL,
    MOD_SHIFT,
    format_binding,
    is_modifier_vk,
    normalize_binding,
    parse_binding,
)


# ---------------------------------------------------------------------------
# Constants & IPC Contract
# ---------------------------------------------------------------------------
APP_VERSION = "v1.1.0"
WINDOW_TITLE = "VolumeMusicControl — Ayarlar"
SETTINGS_MUTEX_NAME = "Local\\VolumeMusicControl_SettingsUI"
ERROR_ALREADY_EXISTS = 183

WM_APP = 0x8000
WM_APP_RELOAD_CONFIG = WM_APP + 3
WM_APP_SET_CAPTURE_MODE = WM_APP + 4

VK_SHIFT = 0x10
VK_CONTROL = 0x11
VK_MENU = 0x12
VK_ESCAPE = 0x1B

SW_RESTORE = 9
DWMWA_USE_IMMERSIVE_DARK_MODE = 20

# Dark Theme Palette
BG_WINDOW = "#16171C"
BG_CARD = "#1E2028"
BG_INPUT = "#2B2E3A"
BG_HOVER = "#353948"
BORDER_SUBTLE = "#303443"
TEXT_PRIMARY = "#F1F5F9"
TEXT_MUTED = "#94A3B8"
ACCENT_GREEN = "#1ED760"
ACCENT_GREEN_HOVER = "#19C355"
ACCENT_GREEN_TEXT = "#0A140E"
ACCENT_CAPTURE = "#F59E0B"
ACCENT_CAPTURE_TEXT = "#16171C"

DEFAULT_TARGET_PROCESSES = [
    "spotify",
    "youtube music",
    "youtube-music-desktop-app",
    "youtubemusic",
    "ytmdesktop",
    "youtube music desktop app",
    "pear-desktop",
]

DEFAULT_BROWSER_PROCESSES = [
    "chrome",
    "msedge",
    "brave",
    "opera",
    "vivaldi",
    "firefox",
    "zen",
]

DEFAULT_BROWSER_KEYWORDS = [
    "youtube music",
    "spotify",
]

PASSTHROUGH_OPTIONS = ("Shift", "Alt", "Ctrl", "None")


# ---------------------------------------------------------------------------
# 64-bit safe Win32 Bindings
# ---------------------------------------------------------------------------
HWND = wintypes.HWND
HANDLE = wintypes.HANDLE
UINT = wintypes.UINT
BOOL = wintypes.BOOL
DWORD = wintypes.DWORD
LPCWSTR = wintypes.LPCWSTR
LPVOID = ctypes.c_void_p
INT = ctypes.c_int
SHORT = ctypes.c_short
WPARAM = ctypes.c_size_t
LPARAM = ctypes.c_ssize_t

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
user32 = ctypes.WinDLL("user32", use_last_error=True)

kernel32.CreateMutexW.argtypes = [LPVOID, BOOL, LPCWSTR]
kernel32.CreateMutexW.restype = HANDLE

kernel32.CloseHandle.argtypes = [HANDLE]
kernel32.CloseHandle.restype = BOOL

user32.PostMessageW.argtypes = [HWND, UINT, WPARAM, LPARAM]
user32.PostMessageW.restype = BOOL

user32.GetAsyncKeyState.argtypes = [INT]
user32.GetAsyncKeyState.restype = SHORT

user32.FindWindowW.argtypes = [LPCWSTR, LPCWSTR]
user32.FindWindowW.restype = HWND

user32.ShowWindow.argtypes = [HWND, INT]
user32.ShowWindow.restype = BOOL

user32.SetForegroundWindow.argtypes = [HWND]
user32.SetForegroundWindow.restype = BOOL

user32.GetParent.argtypes = [HWND]
user32.GetParent.restype = HWND


def _enable_dpi_awareness() -> None:
    try:
        shcore = ctypes.WinDLL("shcore", use_last_error=True)
        shcore.SetProcessDpiAwareness.argtypes = [INT]
        shcore.SetProcessDpiAwareness.restype = ctypes.c_long
        shcore.SetProcessDpiAwareness(1)
    except Exception:
        try:
            user32.SetProcessDPIAware.argtypes = []
            user32.SetProcessDPIAware.restype = BOOL
            user32.SetProcessDPIAware()
        except Exception:
            pass


def _enable_dark_titlebar(root: tk.Tk) -> None:
    """Apply Windows 10/11 dark titlebar attribute if supported."""
    try:
        root.update_idletasks()
        hwnd = user32.GetParent(root.winfo_id()) or root.winfo_id()
        dwmapi = ctypes.WinDLL("dwmapi", use_last_error=True)
        dwmapi.DwmSetWindowAttribute.argtypes = [HWND, DWORD, LPVOID, DWORD]
        dwmapi.DwmSetWindowAttribute.restype = ctypes.c_long
        value = ctypes.c_int(1)
        dwmapi.DwmSetWindowAttribute(
            hwnd,
            DWMWA_USE_IMMERSIVE_DARK_MODE,
            ctypes.byref(value),
            ctypes.sizeof(value),
        )
    except Exception:
        pass


def _post_tray_message(tray_hwnd: int, msg: int, wparam: int = 0, lparam: int = 0) -> None:
    if tray_hwnd:
        try:
            user32.PostMessageW(HWND(tray_hwnd), UINT(msg), WPARAM(wparam), LPARAM(lparam))
        except Exception:
            pass


def _acquire_single_instance_mutex() -> int | None:
    """Return mutex handle if this is the first instance, else focus existing & return None."""
    handle = kernel32.CreateMutexW(None, False, SETTINGS_MUTEX_NAME)
    if not handle:
        return None
    if ctypes.get_last_error() == ERROR_ALREADY_EXISTS:
        kernel32.CloseHandle(handle)
        try:
            existing = user32.FindWindowW(None, WINDOW_TITLE)
            if existing:
                user32.ShowWindow(existing, SW_RESTORE)
                user32.SetForegroundWindow(existing)
        except Exception:
            pass
        return None
    return int(handle)


def _release_mutex(handle: int | None) -> None:
    if handle:
        try:
            kernel32.CloseHandle(HANDLE(handle))
        except Exception:
            pass


# ---------------------------------------------------------------------------
# Config Helpers (v1.1.0 schema)
# ---------------------------------------------------------------------------
def default_config() -> dict:
    return {
        "StepPercent": 2,
        "InterceptMute": True,
        "FallbackToSystemVolume": False,
        "ShowOsd": True,
        "ShowTrackInOsd": True,
        "PassthroughModifier": "Shift",
        "KeyVolumeUp": DEFAULT_KEY_VOLUME_UP,
        "KeyVolumeDown": DEFAULT_KEY_VOLUME_DOWN,
        "KeyVolumeMute": DEFAULT_KEY_VOLUME_MUTE,
        "TargetProcesses": list(DEFAULT_TARGET_PROCESSES),
        "MatchBrowserByWindowTitle": True,
        "BrowserProcesses": list(DEFAULT_BROWSER_PROCESSES),
        "BrowserWindowTitleKeywords": list(DEFAULT_BROWSER_KEYWORDS),
    }


def _normalize_modifier(value: object) -> str:
    if not isinstance(value, str):
        return "Shift"
    trimmed = value.strip().lower()
    if trimmed == "shift":
        return "Shift"
    if trimmed == "alt":
        return "Alt"
    if trimmed in ("ctrl", "control"):
        return "Ctrl"
    if trimmed == "none":
        return "None"
    return "Shift"


def _clean_str_list(value: object, fallback: list[str]) -> list[str]:
    if not isinstance(value, list):
        return list(fallback)
    cleaned = [item.strip() for item in value if isinstance(item, str) and item.strip()]
    return cleaned if cleaned else list(fallback)


def normalize_config(raw: object) -> dict:
    cfg = default_config()
    if not isinstance(raw, dict):
        return cfg

    step = raw.get("StepPercent", 2)
    if isinstance(step, bool) or not isinstance(step, (int, float)):
        step = 2
    step_int = int(step)
    cfg["StepPercent"] = max(1, min(step_int, 25))

    cfg["InterceptMute"] = bool(raw.get("InterceptMute", True))
    cfg["FallbackToSystemVolume"] = bool(raw.get("FallbackToSystemVolume", False))
    cfg["ShowOsd"] = bool(raw.get("ShowOsd", True))
    cfg["ShowTrackInOsd"] = bool(raw.get("ShowTrackInOsd", True))
    cfg["PassthroughModifier"] = _normalize_modifier(raw.get("PassthroughModifier", "Shift"))

    cfg["KeyVolumeUp"] = normalize_binding(raw.get("KeyVolumeUp"), DEFAULT_KEY_VOLUME_UP)
    cfg["KeyVolumeDown"] = normalize_binding(raw.get("KeyVolumeDown"), DEFAULT_KEY_VOLUME_DOWN)
    cfg["KeyVolumeMute"] = normalize_binding(raw.get("KeyVolumeMute"), DEFAULT_KEY_VOLUME_MUTE)

    cfg["TargetProcesses"] = _clean_str_list(raw.get("TargetProcesses"), DEFAULT_TARGET_PROCESSES)
    cfg["MatchBrowserByWindowTitle"] = bool(raw.get("MatchBrowserByWindowTitle", True))
    cfg["BrowserProcesses"] = _clean_str_list(raw.get("BrowserProcesses"), DEFAULT_BROWSER_PROCESSES)
    cfg["BrowserWindowTitleKeywords"] = _clean_str_list(
        raw.get("BrowserWindowTitleKeywords"), DEFAULT_BROWSER_KEYWORDS
    )
    return cfg


def load_config(path: str) -> dict:
    if not os.path.isfile(path):
        return default_config()
    try:
        with open(path, "r", encoding="utf-8-sig") as fh:
            return normalize_config(json.load(fh))
    except Exception:
        return default_config()


def save_config(path: str, cfg: dict) -> None:
    parent = os.path.dirname(os.path.abspath(path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    tmp_path = f"{path}.tmp"
    payload = json.dumps(cfg, indent=2, ensure_ascii=False) + "\n"
    with open(tmp_path, "w", encoding="utf-8") as fh:
        fh.write(payload)
    os.replace(tmp_path, path)


# ---------------------------------------------------------------------------
# Settings GUI Application
# ---------------------------------------------------------------------------
class SettingsApp:
    def __init__(self, root: tk.Tk, config_path: str, tray_hwnd: int) -> None:
        self.root = root
        self.config_path = config_path
        self.tray_hwnd = tray_hwnd
        self.config = load_config(config_path)

        # Capture state
        self._capturing_key: str | None = None
        self._capture_mode_active: bool = False
        self._capture_bind_id: str | None = None

        # Tk variables
        self.var_step = tk.StringVar()
        self.var_intercept_mute = tk.BooleanVar()
        self.var_fallback_sys = tk.BooleanVar()
        self.var_show_osd = tk.BooleanVar()
        self.var_show_track = tk.BooleanVar()
        self.var_passthrough = tk.StringVar()
        self.var_match_browser = tk.BooleanVar()
        self.var_browser_procs = tk.StringVar()
        self.var_browser_keywords = tk.StringVar()

        self.binding_vars: dict[str, tk.StringVar] = {
            "KeyVolumeUp": tk.StringVar(),
            "KeyVolumeDown": tk.StringVar(),
            "KeyVolumeMute": tk.StringVar(),
        }
        self.binding_defaults: dict[str, str] = {
            "KeyVolumeUp": DEFAULT_KEY_VOLUME_UP,
            "KeyVolumeDown": DEFAULT_KEY_VOLUME_DOWN,
            "KeyVolumeMute": DEFAULT_KEY_VOLUME_MUTE,
        }
        self._capture_buttons: dict[str, tk.Button] = {}
        self._binding_badges: dict[str, tk.Label] = {}

        self._configure_window()
        self._configure_styles()
        self._build_ui()
        self._populate_fields(self.config)
        self._center_window(600, 520)
        _enable_dark_titlebar(self.root)

        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    # ------------------------------------------------------------------
    # Window & Theme Setup
    # ------------------------------------------------------------------
    def _configure_window(self) -> None:
        self.root.title(WINDOW_TITLE)
        self.root.configure(bg=BG_WINDOW)
        self.root.minsize(560, 490)
        self.root.resizable(False, False)

    def _configure_styles(self) -> None:
        style = ttk.Style(self.root)
        style.theme_use("clam")

        style.configure(".", background=BG_WINDOW, foreground=TEXT_PRIMARY, font=("Segoe UI", 9))

        # Notebook & Tabs
        style.configure(
            "Dark.TNotebook",
            background=BG_WINDOW,
            borderwidth=0,
            tabmargins=[0, 0, 0, 0],
        )
        style.configure(
            "Dark.TNotebook.Tab",
            background=BG_CARD,
            foreground=TEXT_MUTED,
            padding=[16, 8],
            borderwidth=0,
            font=("Segoe UI Semibold", 9),
        )
        style.map(
            "Dark.TNotebook.Tab",
            background=[("selected", BG_INPUT), ("active", "#262934")],
            foreground=[("selected", TEXT_PRIMARY), ("active", TEXT_PRIMARY)],
        )

        # Frames
        style.configure("Window.TFrame", background=BG_WINDOW)
        style.configure("Card.TFrame", background=BG_CARD)

        # Labels
        style.configure("Card.TLabel", background=BG_CARD, foreground=TEXT_PRIMARY, font=("Segoe UI", 9))
        style.configure("Muted.TLabel", background=BG_CARD, foreground=TEXT_MUTED, font=("Segoe UI", 8))
        style.configure("Section.TLabel", background=BG_CARD, foreground=TEXT_PRIMARY, font=("Segoe UI Semibold", 10))

        # Checkbuttons
        style.configure(
            "Dark.TCheckbutton",
            background=BG_CARD,
            foreground=TEXT_PRIMARY,
            font=("Segoe UI", 9),
            focuscolor=BG_CARD,
            indicatorcolor=BG_INPUT,
            indicatorrelief="flat",
            padding=[2, 4],
        )
        style.map(
            "Dark.TCheckbutton",
            background=[("active", BG_CARD)],
            foreground=[("active", TEXT_PRIMARY)],
            indicatorcolor=[("selected", ACCENT_GREEN), ("active", BG_HOVER)],
        )

        # Entry, Spinbox, Combobox
        style.configure(
            "Dark.TEntry",
            fieldbackground=BG_INPUT,
            background=BG_INPUT,
            foreground=TEXT_PRIMARY,
            insertcolor=TEXT_PRIMARY,
            bordercolor=BORDER_SUBTLE,
            lightcolor=BORDER_SUBTLE,
            darkcolor=BORDER_SUBTLE,
            padding=[8, 5],
        )
        style.configure(
            "Dark.TSpinbox",
            fieldbackground=BG_INPUT,
            background=BG_INPUT,
            foreground=TEXT_PRIMARY,
            arrowcolor=TEXT_PRIMARY,
            insertcolor=TEXT_PRIMARY,
            bordercolor=BORDER_SUBTLE,
            lightcolor=BORDER_SUBTLE,
            darkcolor=BORDER_SUBTLE,
            padding=[6, 4],
        )
        style.map(
            "Dark.TSpinbox",
            background=[("active", BG_HOVER)],
            fieldbackground=[("readonly", BG_INPUT)],
        )
        style.configure(
            "Dark.TCombobox",
            fieldbackground=BG_INPUT,
            background=BG_INPUT,
            foreground=TEXT_PRIMARY,
            arrowcolor=TEXT_PRIMARY,
            bordercolor=BORDER_SUBTLE,
            lightcolor=BORDER_SUBTLE,
            darkcolor=BORDER_SUBTLE,
            padding=[8, 5],
        )
        style.map(
            "Dark.TCombobox",
            fieldbackground=[("readonly", BG_INPUT)],
            selectbackground=[("readonly", BG_INPUT)],
            selectforeground=[("readonly", TEXT_PRIMARY)],
            background=[("active", BG_HOVER)],
        )

        # Combobox dropdown popup colors
        self.root.option_add("*TCombobox*Listbox.background", BG_INPUT)
        self.root.option_add("*TCombobox*Listbox.foreground", TEXT_PRIMARY)
        self.root.option_add("*TCombobox*Listbox.selectBackground", ACCENT_GREEN)
        self.root.option_add("*TCombobox*Listbox.selectForeground", ACCENT_GREEN_TEXT)
        self.root.option_add("*TCombobox*Listbox.font", ("Segoe UI", 9))

    def _center_window(self, width: int, height: int) -> None:
        self.root.update_idletasks()
        screen_w = self.root.winfo_screenwidth()
        screen_h = self.root.winfo_screenheight()
        x = max(0, (screen_w - width) // 2)
        y = max(0, (screen_h - height) // 2)
        self.root.geometry(f"{width}x{height}+{x}+{y}")

    # ------------------------------------------------------------------
    # UI Construction
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        outer = tk.Frame(self.root, bg=BG_WINDOW)
        outer.pack(fill="both", expand=True, padx=18, pady=(16, 14))

        # Header
        header = tk.Frame(outer, bg=BG_WINDOW)
        header.pack(fill="x", pady=(0, 12))

        title_row = tk.Frame(header, bg=BG_WINDOW)
        title_row.pack(fill="x")
        tk.Label(
            title_row,
            text="VolumeMusicControl",
            bg=BG_WINDOW,
            fg=TEXT_PRIMARY,
            font=("Segoe UI Semibold", 13),
        ).pack(side="left")
        tk.Label(
            title_row,
            text=f"  {APP_VERSION}",
            bg=BG_WINDOW,
            fg=ACCENT_GREEN,
            font=("Segoe UI Semibold", 9),
        ).pack(side="left", pady=(4, 0))

        tk.Label(
            header,
            text="Müzik sesi kontrolü, tuş atamaları ve hedef uygulama yapılandırması",
            bg=BG_WINDOW,
            fg=TEXT_MUTED,
            font=("Segoe UI", 8),
        ).pack(anchor="w", pady=(2, 0))

        # Notebook
        self.notebook = ttk.Notebook(outer, style="Dark.TNotebook")
        self.notebook.pack(fill="both", expand=True)
        self.notebook.bind("<<NotebookTabChanged>>", self._on_tab_changed)

        tab_general = ttk.Frame(self.notebook, style="Card.TFrame")
        tab_keys = ttk.Frame(self.notebook, style="Card.TFrame")
        tab_targets = ttk.Frame(self.notebook, style="Card.TFrame")

        self.notebook.add(tab_general, text="Genel")
        self.notebook.add(tab_keys, text="Tuş Atamaları")
        self.notebook.add(tab_targets, text="Hedef Uygulamalar")

        self._build_general_tab(tab_general)
        self._build_keybindings_tab(tab_keys)
        self._build_targets_tab(tab_targets)

        # Footer
        footer = tk.Frame(outer, bg=BG_WINDOW)
        footer.pack(fill="x", pady=(14, 0))

        self._make_button(
            footer,
            text="Varsayılanlara Sıfırla",
            command=self._on_reset_defaults,
            bg=BG_INPUT,
            fg=TEXT_PRIMARY,
            hover_bg=BG_HOVER,
            padx=12,
        ).pack(side="left")

        self._make_button(
            footer,
            text="Kaydet",
            command=self._on_save,
            bg=ACCENT_GREEN,
            fg=ACCENT_GREEN_TEXT,
            hover_bg=ACCENT_GREEN_HOVER,
            font=("Segoe UI Semibold", 9),
            padx=20,
        ).pack(side="right", padx=(8, 0))

        self._make_button(
            footer,
            text="İptal",
            command=self._on_close,
            bg=BG_INPUT,
            fg=TEXT_PRIMARY,
            hover_bg=BG_HOVER,
            padx=16,
        ).pack(side="right")

    def _make_button(
        self,
        parent: tk.Widget,
        text: str,
        command,
        bg: str,
        fg: str,
        hover_bg: str,
        font: tuple = ("Segoe UI", 9),
        padx: int = 12,
        pady: int = 6,
        width: int | None = None,
    ) -> tk.Button:
        btn = tk.Button(
            parent,
            text=text,
            command=command,
            bg=bg,
            fg=fg,
            activebackground=hover_bg,
            activeforeground=fg,
            relief="flat",
            bd=0,
            cursor="hand2",
            font=font,
            padx=padx,
            pady=pady,
            highlightthickness=0,
        )
        if width is not None:
            btn.configure(width=width)

        def _on_enter(_event):
            if btn.cget("bg") == bg:
                btn.configure(bg=hover_bg)

        def _on_leave(_event):
            if btn.cget("bg") == hover_bg:
                btn.configure(bg=bg)

        btn.bind("<Enter>", _on_enter)
        btn.bind("<Leave>", _on_leave)
        return btn

    # ------------------------------------------------------------------
    # Tab 1: Genel
    # ------------------------------------------------------------------
    def _build_general_tab(self, parent: ttk.Frame) -> None:
        body = tk.Frame(parent, bg=BG_CARD)
        body.pack(fill="both", expand=True, padx=18, pady=16)

        # Step percent row
        step_row = tk.Frame(body, bg=BG_CARD)
        step_row.pack(fill="x", pady=(0, 12))
        tk.Label(
            step_row,
            text="Ses Adımı (%)",
            bg=BG_CARD,
            fg=TEXT_PRIMARY,
            font=("Segoe UI Semibold", 9),
        ).pack(side="left")

        spin = ttk.Spinbox(
            step_row,
            from_=1,
            to=25,
            width=6,
            textvariable=self.var_step,
            style="Dark.TSpinbox",
            justify="center",
        )
        spin.pack(side="right")

        # Divider
        tk.Frame(body, bg=BORDER_SUBTLE, height=1).pack(fill="x", pady=(0, 10))

        # Checkboxes
        checks = [
            ("Mute Tuşunu Sadece Müziğe Yönlendir", self.var_intercept_mute),
            ("Aktif Müzik Yoksa Sistem Sesini Değiştir", self.var_fallback_sys),
            ("OSD Ses Göstergesini Göster", self.var_show_osd),
            ("OSD'de Aktif Şarkıyı Göster", self.var_show_track),
        ]
        for label_text, var in checks:
            cb = ttk.Checkbutton(
                body,
                text=label_text,
                variable=var,
                style="Dark.TCheckbutton",
                cursor="hand2",
            )
            cb.pack(anchor="w", pady=3)

        # Divider
        tk.Frame(body, bg=BORDER_SUBTLE, height=1).pack(fill="x", pady=(12, 12))

        # Passthrough Modifier
        pass_row = tk.Frame(body, bg=BG_CARD)
        pass_row.pack(fill="x")
        tk.Label(
            pass_row,
            text="Sistem Sesi Geçiş Tuşu",
            bg=BG_CARD,
            fg=TEXT_PRIMARY,
            font=("Segoe UI Semibold", 9),
        ).pack(side="left")

        combo = ttk.Combobox(
            pass_row,
            textvariable=self.var_passthrough,
            values=PASSTHROUGH_OPTIONS,
            state="readonly",
            width=12,
            style="Dark.TCombobox",
        )
        combo.pack(side="right")

        tk.Label(
            body,
            text="Shift + Ses Aç / Kıs / Mute tuşları doğrudan Windows sesini ve sessize almayı kontrol eder.",
            bg=BG_CARD,
            fg=TEXT_MUTED,
            font=("Segoe UI", 8),
            wraplength=510,
            justify="left",
        ).pack(anchor="w", pady=(8, 0))

    # ------------------------------------------------------------------
    # Tab 2: Tuş Atamaları
    # ------------------------------------------------------------------
    def _build_keybindings_tab(self, parent: ttk.Frame) -> None:
        body = tk.Frame(parent, bg=BG_CARD)
        body.pack(fill="both", expand=True, padx=18, pady=16)

        tk.Label(
            body,
            text="Müzik sesini kontrol edecek tuşları özelleştirin. Atama sırasında yakalama geçici olarak duraklatılır.",
            bg=BG_CARD,
            fg=TEXT_MUTED,
            font=("Segoe UI", 8),
            wraplength=515,
            justify="left",
        ).pack(anchor="w", pady=(0, 14))

        rows = [
            ("KeyVolumeUp", "Ses Aç"),
            ("KeyVolumeDown", "Ses Kıs"),
            ("KeyVolumeMute", "Sessize Al (Mute)"),
        ]

        for config_key, label_text in rows:
            card = tk.Frame(
                body,
                bg=BG_WINDOW,
                highlightbackground=BORDER_SUBTLE,
                highlightthickness=1,
            )
            card.pack(fill="x", pady=6)

            inner = tk.Frame(card, bg=BG_WINDOW)
            inner.pack(fill="x", padx=12, pady=10)

            tk.Label(
                inner,
                text=label_text,
                bg=BG_WINDOW,
                fg=TEXT_PRIMARY,
                font=("Segoe UI Semibold", 9),
                width=16,
                anchor="w",
            ).pack(side="left")

            badge = tk.Label(
                inner,
                textvariable=self.binding_vars[config_key],
                bg=BG_INPUT,
                fg=TEXT_PRIMARY,
                font=("Segoe UI Semibold", 9),
                padx=10,
                pady=4,
                width=14,
                anchor="center",
                highlightbackground=BORDER_SUBTLE,
                highlightthickness=1,
            )
            badge.pack(side="left", padx=(6, 10))
            self._binding_badges[config_key] = badge

            btn_reset = self._make_button(
                inner,
                text="Varsayılan",
                command=lambda k=config_key: self._on_reset_single_binding(k),
                bg=BG_INPUT,
                fg=TEXT_MUTED,
                hover_bg=BG_HOVER,
                padx=10,
                pady=4,
            )
            btn_reset.pack(side="right")

            btn_assign = self._make_button(
                inner,
                text="Tuş Ata...",
                command=lambda k=config_key: self._start_capture(k),
                bg=BG_INPUT,
                fg=TEXT_PRIMARY,
                hover_bg=BG_HOVER,
                padx=10,
                pady=4,
            )
            btn_assign.pack(side="right", padx=(0, 6))
            self._capture_buttons[config_key] = btn_assign

        tk.Label(
            body,
            text="İpucu: Tek başına Ctrl, Alt veya Shift atanamaz. İptal etmek için Esc tuşuna basın.",
            bg=BG_CARD,
            fg=TEXT_MUTED,
            font=("Segoe UI", 8),
        ).pack(anchor="w", pady=(12, 0))

    # ------------------------------------------------------------------
    # Tab 3: Hedef Uygulamalar
    # ------------------------------------------------------------------
    def _build_targets_tab(self, parent: ttk.Frame) -> None:
        body = tk.Frame(parent, bg=BG_CARD)
        body.pack(fill="both", expand=True, padx=18, pady=14)

        tk.Label(
            body,
            text="Doğrudan Hedef Süreçler (her satırda bir tane)",
            bg=BG_CARD,
            fg=TEXT_PRIMARY,
            font=("Segoe UI Semibold", 9),
        ).pack(anchor="w", pady=(0, 6))

        text_frame = tk.Frame(
            body,
            bg=BG_INPUT,
            highlightbackground=BORDER_SUBTLE,
            highlightthickness=1,
        )
        text_frame.pack(fill="x", pady=(0, 12))

        self.txt_targets = tk.Text(
            text_frame,
            height=6,
            bg=BG_INPUT,
            fg=TEXT_PRIMARY,
            insertbackground=TEXT_PRIMARY,
            selectbackground=ACCENT_GREEN,
            selectforeground=ACCENT_GREEN_TEXT,
            relief="flat",
            bd=0,
            font=("Segoe UI", 9),
            padx=8,
            pady=6,
        )
        self.txt_targets.pack(fill="both", expand=True)

        ttk.Checkbutton(
            body,
            text="Tarayıcı Pencere Başlığından Eşleştir",
            variable=self.var_match_browser,
            style="Dark.TCheckbutton",
            cursor="hand2",
        ).pack(anchor="w", pady=(0, 10))

        tk.Label(
            body,
            text="Tarayıcı Süreçleri (virgülle ayrılmış)",
            bg=BG_CARD,
            fg=TEXT_PRIMARY,
            font=("Segoe UI Semibold", 9),
        ).pack(anchor="w", pady=(0, 4))
        ttk.Entry(
            body,
            textvariable=self.var_browser_procs,
            style="Dark.TEntry",
        ).pack(fill="x", pady=(0, 10))

        tk.Label(
            body,
            text="Pencere Başlığı Anahtar Kelimeleri (virgülle ayrılmış)",
            bg=BG_CARD,
            fg=TEXT_PRIMARY,
            font=("Segoe UI Semibold", 9),
        ).pack(anchor="w", pady=(0, 4))
        ttk.Entry(
            body,
            textvariable=self.var_browser_keywords,
            style="Dark.TEntry",
        ).pack(fill="x")

    # ------------------------------------------------------------------
    # Data Binding
    # ------------------------------------------------------------------
    def _populate_fields(self, cfg: dict) -> None:
        self.var_step.set(str(cfg["StepPercent"]))
        self.var_intercept_mute.set(bool(cfg["InterceptMute"]))
        self.var_fallback_sys.set(bool(cfg["FallbackToSystemVolume"]))
        self.var_show_osd.set(bool(cfg["ShowOsd"]))
        self.var_show_track.set(bool(cfg["ShowTrackInOsd"]))
        self.var_passthrough.set(cfg["PassthroughModifier"])

        for key, default_val in self.binding_defaults.items():
            self.binding_vars[key].set(normalize_binding(cfg.get(key), default_val))

        self.txt_targets.delete("1.0", "end")
        self.txt_targets.insert("1.0", "\n".join(cfg["TargetProcesses"]))

        self.var_match_browser.set(bool(cfg["MatchBrowserByWindowTitle"]))
        self.var_browser_procs.set(", ".join(cfg["BrowserProcesses"]))
        self.var_browser_keywords.set(", ".join(cfg["BrowserWindowTitleKeywords"]))

    def _collect_config(self) -> dict:
        try:
            step_val = int(self.var_step.get().strip())
        except ValueError:
            step_val = 2
        step_val = max(1, min(step_val, 25))

        raw_targets = self.txt_targets.get("1.0", "end").splitlines()
        target_procs = [line.strip() for line in raw_targets if line.strip()]
        if not target_procs:
            target_procs = list(DEFAULT_TARGET_PROCESSES)

        browser_procs = [
            item.strip() for item in self.var_browser_procs.get().split(",") if item.strip()
        ]
        if not browser_procs:
            browser_procs = list(DEFAULT_BROWSER_PROCESSES)

        browser_keywords = [
            item.strip() for item in self.var_browser_keywords.get().split(",") if item.strip()
        ]
        if not browser_keywords:
            browser_keywords = list(DEFAULT_BROWSER_KEYWORDS)

        return {
            "StepPercent": step_val,
            "InterceptMute": bool(self.var_intercept_mute.get()),
            "FallbackToSystemVolume": bool(self.var_fallback_sys.get()),
            "ShowOsd": bool(self.var_show_osd.get()),
            "ShowTrackInOsd": bool(self.var_show_track.get()),
            "PassthroughModifier": _normalize_modifier(self.var_passthrough.get()),
            "KeyVolumeUp": normalize_binding(
                self.binding_vars["KeyVolumeUp"].get(), DEFAULT_KEY_VOLUME_UP
            ),
            "KeyVolumeDown": normalize_binding(
                self.binding_vars["KeyVolumeDown"].get(), DEFAULT_KEY_VOLUME_DOWN
            ),
            "KeyVolumeMute": normalize_binding(
                self.binding_vars["KeyVolumeMute"].get(), DEFAULT_KEY_VOLUME_MUTE
            ),
            "TargetProcesses": target_procs,
            "MatchBrowserByWindowTitle": bool(self.var_match_browser.get()),
            "BrowserProcesses": browser_procs,
            "BrowserWindowTitleKeywords": browser_keywords,
        }

    # ------------------------------------------------------------------
    # Key Capture Flow
    # ------------------------------------------------------------------
    def _set_tray_capture_mode(self, enabled: bool) -> None:
        if enabled and not self._capture_mode_active:
            _post_tray_message(self.tray_hwnd, WM_APP_SET_CAPTURE_MODE, 1, 0)
            self._capture_mode_active = True
        elif not enabled and self._capture_mode_active:
            _post_tray_message(self.tray_hwnd, WM_APP_SET_CAPTURE_MODE, 0, 0)
            self._capture_mode_active = False

    def _start_capture(self, config_key: str) -> None:
        # Clicking the already-active capture button cancels capture.
        if self._capturing_key == config_key:
            self._end_capture()
            return

        if self._capturing_key is not None:
            self._reset_capture_button_style(self._capturing_key)

        self._capturing_key = config_key
        self._set_tray_capture_mode(True)

        btn = self._capture_buttons[config_key]
        btn.configure(
            text="Bir tuşa basın... (İptal: Esc)",
            bg=ACCENT_CAPTURE,
            fg=ACCENT_CAPTURE_TEXT,
            activebackground=ACCENT_CAPTURE,
            activeforeground=ACCENT_CAPTURE_TEXT,
        )
        self._binding_badges[config_key].configure(highlightbackground=ACCENT_CAPTURE)

        self.root.focus_force()
        if self._capture_bind_id is None:
            self._capture_bind_id = self.root.bind_all("<KeyPress>", self._on_capture_key)

    def _reset_capture_button_style(self, config_key: str) -> None:
        btn = self._capture_buttons.get(config_key)
        if btn is not None:
            btn.configure(
                text="Tuş Ata...",
                bg=BG_INPUT,
                fg=TEXT_PRIMARY,
                activebackground=BG_HOVER,
                activeforeground=TEXT_PRIMARY,
            )
        badge = self._binding_badges.get(config_key)
        if badge is not None:
            badge.configure(highlightbackground=BORDER_SUBTLE)

    def _end_capture(self) -> None:
        try:
            if self._capture_bind_id is not None:
                try:
                    self.root.unbind_all("<KeyPress>")
                except Exception:
                    pass
                self._capture_bind_id = None

            if self._capturing_key is not None:
                self._reset_capture_button_style(self._capturing_key)
                self._capturing_key = None
        finally:
            self._set_tray_capture_mode(False)

    def ensure_capture_released(self) -> None:
        """Safety net called on close/exit so tray hook is never left paused."""
        self._end_capture()

    def _get_current_modifier_mask(self) -> int:
        mask = 0
        if user32.GetAsyncKeyState(VK_CONTROL) & 0x8000:
            mask |= MOD_CTRL
        if user32.GetAsyncKeyState(VK_MENU) & 0x8000:
            mask |= MOD_ALT
        if user32.GetAsyncKeyState(VK_SHIFT) & 0x8000:
            mask |= MOD_SHIFT
        return mask

    def _on_capture_key(self, event: tk.Event) -> str:
        if self._capturing_key is None:
            return ""

        vk = int(getattr(event, "keycode", 0) or 0)
        if vk <= 0:
            return "break"

        if is_modifier_vk(vk):
            return "break"

        if vk == VK_ESCAPE:
            self._end_capture()
            return "break"

        target_key = self._capturing_key
        mod_mask = self._get_current_modifier_mask()
        formatted = format_binding(vk, mod_mask)
        normalized = normalize_binding(formatted, self.binding_defaults[target_key])

        # Validate round-trip with parse_binding before committing
        if parse_binding(normalized) is not None:
            self.binding_vars[target_key].set(normalized)

        self._end_capture()
        return "break"

    def _on_reset_single_binding(self, config_key: str) -> None:
        if self._capturing_key is not None:
            self._end_capture()
        self.binding_vars[config_key].set(self.binding_defaults[config_key])

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------
    def _on_tab_changed(self, _event: tk.Event) -> None:
        if self._capturing_key is not None:
            self._end_capture()

    def _on_reset_defaults(self) -> None:
        if self._capturing_key is not None:
            self._end_capture()
        self._populate_fields(default_config())

    def _on_save(self) -> None:
        self._end_capture()
        cfg = self._collect_config()
        try:
            save_config(self.config_path, cfg)
        except Exception as exc:
            messagebox.showerror(
                "Kaydetme Hatası",
                f"Ayarlar kaydedilemedi:\n{exc}",
                parent=self.root,
            )
            return

        _post_tray_message(self.tray_hwnd, WM_APP_RELOAD_CONFIG, 0, 0)
        self.root.destroy()

    def _on_close(self) -> None:
        self._end_capture()
        self.root.destroy()


# ---------------------------------------------------------------------------
# Entrypoint
# ---------------------------------------------------------------------------
def _parse_args(argv: list[str]) -> tuple[str, int]:
    if len(argv) >= 2 and argv[1].strip():
        config_path = argv[1].strip()
    else:
        config_path = os.path.join(os.getcwd(), "config.json")

    tray_hwnd = 0
    if len(argv) >= 3 and argv[2].strip():
        try:
            tray_hwnd = int(argv[2].strip(), 0)
        except ValueError:
            tray_hwnd = 0
    return config_path, tray_hwnd


def main(argv: list[str] | None = None) -> int:
    _enable_dpi_awareness()

    mutex_handle = _acquire_single_instance_mutex()
    if mutex_handle is None:
        return 0

    args = sys.argv if argv is None else argv
    config_path, tray_hwnd = _parse_args(args)
    app: SettingsApp | None = None
    try:
        root = tk.Tk()
        app = SettingsApp(root, config_path, tray_hwnd)
        root.mainloop()
        return 0
    finally:
        if app is not None:
            app.ensure_capture_released()
        else:
            # Extra safety in case failure occurred before SettingsApp finished init
            _post_tray_message(tray_hwnd, WM_APP_SET_CAPTURE_MODE, 0, 0)
        _release_mutex(mutex_handle)


if __name__ == "__main__":
    raise SystemExit(main())

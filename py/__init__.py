"""Smart App Control-safe Windows WASAPI and tray music volume control package."""

from py.wasapi import MusicVolumeController, co_initialize, co_uninitialize

__all__ = [
    "MusicVolumeController",
    "co_initialize",
    "co_uninitialize",
]

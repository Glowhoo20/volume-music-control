"""Smart App Control-safe windowless launcher for VolumeMusicControl."""

import os
import sys


def _bootstrap() -> None:
    workspace_dir = os.path.dirname(os.path.abspath(__file__))
    if workspace_dir not in sys.path:
        sys.path.insert(0, workspace_dir)

    from py.tray_app import main

    main()


if __name__ == "__main__":
    _bootstrap()

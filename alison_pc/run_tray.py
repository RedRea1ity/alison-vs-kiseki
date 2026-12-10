"""Launcher script for the SCP-2565 Windows system tray utility."""

from __future__ import annotations

import sys

from alison_tray import run_tray_app

if __name__ == "__main__":
    raise SystemExit(run_tray_app(sys.argv[1:]))

"""PyInstaller build script producing a standalone Windows single-file executable."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
APP_NAME = "轨言轨语生成器"
ENTRYPOINT = ROOT / "run_tray.py"
ICON_ICO = ROOT / "assets" / "app.ico"
ICON_PNG = ROOT / "assets" / "app.png"

EXCLUDED_MODULES = (
    "tkinter",
    "pytest",
    "unittest",
    "PySide6.QtWebEngineCore",
    "PySide6.QtWebEngineWidgets",
    "PySide6.QtWebEngineQuick",
    "PySide6.QtQml",
    "PySide6.QtQuick",
    "PySide6.QtQuickWidgets",
    "PySide6.QtMultimedia",
    "PySide6.QtMultimediaWidgets",
    "PySide6.QtSql",
    "PySide6.QtNetwork",
    "PySide6.QtPdf",
    "PySide6.QtOpenGL",
    "PySide6.Qt3DCore",
    "PySide6.QtCharts",
    "PySide6.QtSvg",
    "PySide6.QtBluetooth",
    "PySide6.QtNfc",
    "PySide6.QtPositioning",
    "PySide6.QtSensors",
    "PySide6.QtSerialPort",
    "PySide6.QtWebSockets",
    "PySide6.QtDesigner",
    "PySide6.QtHelp",
    "PySide6.QtTest",
)


def main() -> int:
    if not ICON_ICO.exists() or not ICON_PNG.exists():
        raise FileNotFoundError(
            "Missing assets/app.ico or assets/app.png. Run `python scripts/build_icon.py` first."
        )

    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onefile",
        "--windowed",
        "--name",
        APP_NAME,
        "--icon",
        str(ICON_ICO),
        "--add-data",
        f"{ICON_PNG};assets",
        "--collect-data",
        "jieba",
    ]
    for mod in EXCLUDED_MODULES:
        cmd.extend(["--exclude-module", mod])
    cmd.append(str(ENTRYPOINT))

    print("Running:", " ".join(cmd))
    proc = subprocess.run(cmd, cwd=str(ROOT))
    if proc.returncode != 0:
        return proc.returncode

    exe_path = ROOT / "dist" / f"{APP_NAME}.exe"
    if exe_path.exists():
        size_mb = exe_path.stat().st_size / (1024 * 1024)
        print(f"Built successfully: {exe_path} ({size_mb:.1f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

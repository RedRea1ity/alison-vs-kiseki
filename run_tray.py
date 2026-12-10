"""Launcher script for the kiseki-lang (轨言轨语) Windows system tray utility."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from kiseki_tray import run_tray_app


def _run_self_test(output_path: str | None) -> int:
    from PySide6.QtWidgets import QApplication

    from kiseki_core import KisekiConfig, KisekiEngine, get_app_dir, get_resource_path
    from kiseki_tray.icons import create_tray_icon
    from kiseki_tray.window import ControlPanelWindow, ToastOverlay

    engine = KisekiEngine()
    backend = engine.warmup()
    res = engine.transform("让产品部和工程部下周把方案定下来。", seed=42)

    qt_app = QApplication.instance() or QApplication(sys.argv)
    icon = create_tray_icon("normal")
    panel = ControlPanelWindow(KisekiConfig(), engine)
    toast = ToastOverlay()
    asset_png = get_resource_path("assets/app.png")

    report = {
        "frozen": bool(getattr(sys, "frozen", False)),
        "backend": backend,
        "parties": res.parties,
        "transformed_len": len(res.transformed),
        "icon_ok": not icon.isNull(),
        "asset_exists": asset_png.exists(),
        "gui_ok": bool(panel._sandbox_output.toPlainText()) and toast is not None,
        "config_path": str(get_app_dir() / "config.json"),
    }
    panel.prepare_quit()
    panel.close()
    toast.close()
    qt_app.quit()

    payload = json.dumps(report, ensure_ascii=False, indent=2)
    if output_path:
        Path(output_path).write_text(payload + "\n", encoding="utf-8")
    else:
        print(payload)
    return 0


if __name__ == "__main__":
    args = sys.argv[1:]
    if "--self-test" in args:
        idx = args.index("--self-test")
        out_file = args[idx + 1] if idx + 1 < len(args) else None
        raise SystemExit(_run_self_test(out_file))
    raise SystemExit(run_tray_app(args))

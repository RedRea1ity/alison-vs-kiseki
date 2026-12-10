"""System tray application coordinating hotkeys, clipboard infection, and UI."""

from __future__ import annotations

import sys
import time
from typing import Optional

from PySide6.QtCore import QObject, QTimer, Slot
from PySide6.QtGui import QAction, QActionGroup
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from alison_core import (
    AlisonEngine,
    AppConfig,
    LEVEL_ORDER,
    LEVELS,
    is_mostly_target,
    load_config,
    save_config,
)
from .hotkeys import GlobalHotkeyManager
from .icons import create_tray_icon
from .window import ControlPanelWindow, ToastOverlay


class AlisonTrayApp(QObject):
    """Main controller for the SCP-2565 Windows tray utility."""

    def __init__(
        self,
        app: QApplication,
        *,
        config: AppConfig | None = None,
        engine: AlisonEngine | None = None,
        register_hotkeys: bool = True,
    ) -> None:
        super().__init__(app)
        self.app = app
        self.app.setQuitOnLastWindowClosed(False)

        self.config = config if config is not None else load_config()
        self.engine = engine if engine is not None else AlisonEngine()

        self._last_original_text: Optional[str] = None
        self._last_written_text: Optional[str] = None
        self._ignore_clipboard_until: float = 0.0
        self._first_hide_notified = False
        self._auto_watch_pending = False
        self._hotkey_init_ok = True
        self._hotkey_init_msg = ""

        self.toast = ToastOverlay()
        self.panel = ControlPanelWindow(self.config, self.engine)
        self.hotkey_manager = GlobalHotkeyManager(self)

        self.tray = QSystemTrayIcon(self)
        self._tray_menu = QMenu()
        self.tray.setContextMenu(self._tray_menu)
        self._update_tray_icon("normal")
        self._rebuild_tray_menu()

        self._flash_timer = QTimer(self)
        self._flash_timer.setSingleShot(True)
        self._flash_timer.timeout.connect(self._restore_tray_icon)

        # Wire signals
        self.hotkey_manager.triggered.connect(self._on_hotkey_triggered)
        self.panel.config_updated.connect(self._on_panel_config_updated)
        self.panel.hotkeys_apply_requested.connect(self._on_hotkeys_apply_requested)
        self.panel.infect_clipboard_requested.connect(self.infect_clipboard)
        self.panel.undo_clipboard_requested.connect(self.undo_clipboard)
        self.panel.hidden_to_tray.connect(self._on_panel_hidden)
        self.tray.activated.connect(self._on_tray_activated)

        clipboard = self.app.clipboard()
        if clipboard is not None:
            clipboard.dataChanged.connect(self._on_clipboard_changed)

        self.app.aboutToQuit.connect(self.cleanup)

        if register_hotkeys:
            self._hotkey_init_ok = self.apply_hotkeys(
                self.config.hotkey_infect,
                self.config.hotkey_cycle_level,
                self.config.hotkey_undo,
                notify_toast=False,
            )

        QTimer.singleShot(150, self._warmup_engine)

    def start(self, *, show_panel: bool = False, show_startup_toast: bool = True) -> None:
        """Show tray icon and optional startup UI."""
        self.tray.show()
        if show_panel:
            self.show_panel()
        if show_startup_toast and self.config.show_toast:
            if not self._hotkey_init_ok and self._hotkey_init_msg:
                self.toast.show_message(
                    "⚠ SCP-2565 已启动，但部分热键冲突",
                    f"{self._hotkey_init_msg}（请打开托盘控制面板更换热键）",
                    kind="error",
                    duration_ms=4200,
                )
            else:
                self.toast.show_message(
                    "SCP-2565 已就绪 · 后台托盘待命",
                    f"复制文本后按 {self.config.hotkey_infect} 即可污染（托盘可打开控制面板）",
                    kind="info",
                    duration_ms=3000,
                )

    @Slot()
    def _warmup_engine(self) -> None:
        self.engine.warmup()
        self.panel.update_engine_badge()

    def _base_icon_mode(self) -> str:
        return "watching" if self.config.auto_watch_clipboard else "normal"

    def _update_tray_icon(self, mode: str) -> None:
        icon = create_tray_icon(mode)
        self.tray.setIcon(icon)
        level_name = str(LEVELS[self.config.level]["short_name"])
        watch_tip = " [自动监控中]" if self.config.auto_watch_clipboard else ""
        self.tray.setToolTip(
            f"SCP-2565 艾莉森语义污染\n宿主: {self.config.target}\n等级: {level_name}{watch_tip}\n热键: {self.config.hotkey_infect}"
        )

    @Slot()
    def _restore_tray_icon(self) -> None:
        self._update_tray_icon(self._base_icon_mode())

    def _flash_tray_icon(self) -> None:
        self._update_tray_icon("flash")
        self._flash_timer.start(500)

    def _rebuild_tray_menu(self) -> None:
        self._tray_menu.clear()
        level_short = str(LEVELS[self.config.level]["short_name"])

        header = QAction(
            f"宿主: {self.config.target} [{level_short}]", self._tray_menu
        )
        header.setEnabled(False)
        self._tray_menu.addAction(header)
        self._tray_menu.addSeparator()

        act_infect = QAction(
            f"⚡ 立即污染剪贴板 ({self.config.hotkey_infect})", self._tray_menu
        )
        act_infect.triggered.connect(self.infect_clipboard)
        self._tray_menu.addAction(act_infect)

        act_undo = QAction(
            f"↩ 还原剪贴板原文 ({self.config.hotkey_undo})", self._tray_menu
        )
        act_undo.setEnabled(self._last_original_text is not None)
        act_undo.triggered.connect(self.undo_clipboard)
        self._tray_menu.addAction(act_undo)

        self._tray_menu.addSeparator()

        # Level submenu
        level_menu = self._tray_menu.addMenu("🎚 收容失效等级")
        level_group = QActionGroup(level_menu)
        level_group.setExclusive(True)
        for lvl_id in LEVEL_ORDER:
            meta = LEVELS[lvl_id]
            act = QAction(str(meta["name"]), level_menu, checkable=True)
            act.setChecked(self.config.level == lvl_id)
            act.triggered.connect(
                lambda _checked=False, lid=lvl_id: self.set_level(lid)
            )
            level_group.addAction(act)
            level_menu.addAction(act)

        # Recent target submenu
        target_menu = self._tray_menu.addMenu("🎭 切换宿主词")
        target_group = QActionGroup(target_menu)
        target_group.setExclusive(True)
        for tgt in self.config.recent_targets[:8]:
            act = QAction(tgt, target_menu, checkable=True)
            act.setChecked(self.config.target == tgt)
            act.triggered.connect(
                lambda _checked=False, t=tgt: self.set_target(t)
            )
            target_group.addAction(act)
            target_menu.addAction(act)

        act_watch = QAction("👁 自动监控剪贴板 (高危整蛊)", self._tray_menu, checkable=True)
        act_watch.setChecked(self.config.auto_watch_clipboard)
        act_watch.triggered.connect(self._toggle_auto_watch)
        self._tray_menu.addAction(act_watch)

        self._tray_menu.addSeparator()

        act_panel = QAction("🖥 打开控制面板", self._tray_menu)
        act_panel.triggered.connect(self.show_panel)
        self._tray_menu.addAction(act_panel)

        act_quit = QAction("❌ 退出程序", self._tray_menu)
        act_quit.triggered.connect(self.quit_app)
        self._tray_menu.addAction(act_quit)

    def show_panel(self) -> None:
        self.panel.sync_from_config()
        self.panel.show()
        self.panel.raise_()
        self.panel.activateWindow()

    def set_level(self, level_id: str) -> None:
        if level_id not in LEVELS:
            return
        self.config.level = level_id
        self.config.intensity = float(LEVELS[level_id]["default_intensity"])
        save_config(self.config)
        self.panel.sync_from_config()
        self._update_tray_icon(self._base_icon_mode())
        self._rebuild_tray_menu()
        if self.config.show_toast:
            meta = LEVELS[level_id]
            self.toast.show_message(
                f"🎚 已切换至 {meta['name']}",
                str(meta["description"]),
                kind="info",
            )

    def set_target(self, target_text: str) -> None:
        self.config.record_target(target_text)
        save_config(self.config)
        self.panel.sync_from_config()
        self._update_tray_icon(self._base_icon_mode())
        self._rebuild_tray_menu()

    @Slot(bool)
    def _toggle_auto_watch(self, checked: bool) -> None:
        self.config.auto_watch_clipboard = bool(checked)
        save_config(self.config)
        self.panel.sync_from_config()
        self._update_tray_icon(self._base_icon_mode())
        self._rebuild_tray_menu()
        if self.config.show_toast:
            if checked:
                self.toast.show_message(
                    "👁 已开启剪贴板自动污染",
                    "注意：接下来任何复制的文字都会在后台自动被替换！",
                    kind="error",
                )
            else:
                self.toast.show_message(
                    "🛡 已关闭剪贴板自动污染",
                    f"恢复为手动快捷键触发 ({self.config.hotkey_infect})",
                    kind="info",
                )

    @Slot()
    def _on_panel_config_updated(self) -> None:
        self._update_tray_icon(self._base_icon_mode())
        self._rebuild_tray_menu()

    @Slot()
    def _on_panel_hidden(self) -> None:
        if not self._first_hide_notified and self.config.show_toast:
            self._first_hide_notified = True
            self.toast.show_message(
                "SCP-2565 仍在后台托盘运行",
                f"按 {self.config.hotkey_infect} 随时污染剪贴板，双击托盘图标可重新打开面板",
                kind="info",
            )

    @Slot(QSystemTrayIcon.ActivationReason)
    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            self.show_panel()

    def apply_hotkeys(
        self,
        hk_infect: str,
        hk_cycle: str,
        hk_undo: str,
        *,
        notify_toast: bool = True,
    ) -> bool:
        """Register all three global hotkeys and report status in UI."""
        errors: list[str] = []
        mapping = [
            ("infect", hk_infect, "污染剪贴板"),
            ("cycle_level", hk_cycle, "切换等级"),
            ("undo", hk_undo, "还原剪贴板"),
        ]
        normalized: dict[str, str] = {}
        for action_name, shortcut, label in mapping:
            ok, msg = self.hotkey_manager.register(action_name, shortcut)
            if ok:
                normalized[action_name] = msg
            else:
                errors.append(f"{label}: {msg}")

        if "infect" in normalized:
            self.config.hotkey_infect = normalized["infect"]
        if "cycle_level" in normalized:
            self.config.hotkey_cycle_level = normalized["cycle_level"]
        if "undo" in normalized:
            self.config.hotkey_undo = normalized["undo"]
        save_config(self.config)
        self.panel.sync_from_config()
        self._rebuild_tray_menu()
        self._update_tray_icon(self._base_icon_mode())

        if errors:
            err_msg = " | ".join(errors)
            self._hotkey_init_ok = False
            self._hotkey_init_msg = err_msg
            self.panel.set_hotkey_status(False, err_msg)
            if notify_toast and self.config.show_toast:
                self.toast.show_message("⚠ 热键注册部分失败", err_msg, kind="error", duration_ms=3500)
            return False

        ok_msg = (
            f"热键已生效：污染 {self.config.hotkey_infect} · "
            f"换挡 {self.config.hotkey_cycle_level} · "
            f"还原 {self.config.hotkey_undo}"
        )
        self._hotkey_init_ok = True
        self._hotkey_init_msg = ok_msg
        self.panel.set_hotkey_status(True, ok_msg)
        if notify_toast and self.config.show_toast:
            self.toast.show_message("⌨ 全局热键已更新", ok_msg, kind="success")
        return True

    @Slot(str, str, str)
    def _on_hotkeys_apply_requested(
        self, hk_infect: str, hk_cycle: str, hk_undo: str
    ) -> None:
        self.apply_hotkeys(hk_infect, hk_cycle, hk_undo, notify_toast=True)

    @Slot(str)
    def _on_hotkey_triggered(self, action_name: str) -> None:
        if action_name == "infect":
            self.infect_clipboard()
        elif action_name == "cycle_level":
            self.cycle_level()
        elif action_name == "undo":
            self.undo_clipboard()

    @Slot()
    def cycle_level(self) -> None:
        idx = LEVEL_ORDER.index(self.config.level) if self.config.level in LEVEL_ORDER else 0
        next_level = LEVEL_ORDER[(idx + 1) % len(LEVEL_ORDER)]
        self.set_level(next_level)

    def _write_clipboard(self, text: str) -> None:
        clipboard = self.app.clipboard()
        if clipboard is None:
            return
        self._last_written_text = text
        self._ignore_clipboard_until = time.monotonic() + 0.65
        clipboard.setText(text)

    @Slot()
    def infect_clipboard(self) -> None:
        """Read clipboard text, infect it, write back, and display feedback."""
        clipboard = self.app.clipboard()
        if clipboard is None:
            return
        text = clipboard.text()
        if not text or not text.strip():
            if self.config.show_toast:
                self.toast.show_message(
                    "剪贴板里没有文字",
                    "先 Ctrl+C 复制朋友的轨言轨语，再按热键触发",
                    kind="info",
                )
            return

        if is_mostly_target(text, self.config.target):
            if self.config.show_toast:
                self.toast.show_message(
                    "这段文本已经被完全同化了",
                    text,
                    kind="info",
                )
            return

        res = self.engine.infect(
            text,
            target=self.config.target,
            level=self.config.level,
            intensity=self.config.intensity,
            progressive=self.config.progressive,
            sticky_infection=self.config.sticky_infection,
            preserve_chat_tokens=self.config.preserve_chat_tokens,
            avoid_excessive_repeat=self.config.avoid_excessive_repeat,
        )

        self._last_original_text = text
        self._write_clipboard(res.infected)
        self._rebuild_tray_menu()
        self._flash_tray_icon()

        if self.config.show_toast:
            short_lvl = str(LEVELS[self.config.level]["short_name"])
            self.toast.show_message(
                f"⚡ 剪贴板已感染 [{short_lvl} · 替换 {res.replaced_count} 词]",
                res.infected,
                kind="success",
            )

    @Slot()
    def undo_clipboard(self) -> None:
        """Restore the original clipboard text prior to the last infection."""
        if self._last_original_text is None:
            if self.config.show_toast:
                self.toast.show_message(
                    "没有可还原的剪贴板记录",
                    "先执行一次污染操作后才可还原",
                    kind="info",
                )
            return

        restored = self._last_original_text
        self._write_clipboard(restored)
        if self.config.show_toast:
            self.toast.show_message(
                "↩ 已还原剪贴板原文",
                restored,
                kind="info",
            )

    @Slot()
    def _on_clipboard_changed(self) -> None:
        if not self.config.auto_watch_clipboard:
            return
        if time.monotonic() < self._ignore_clipboard_until:
            return
        if self._auto_watch_pending:
            return
        clipboard = self.app.clipboard()
        if clipboard is None:
            return
        text = clipboard.text()
        if not text or not text.strip() or text == self._last_written_text:
            return
        self._auto_watch_pending = True
        QTimer.singleShot(80, self._auto_infect_if_needed)

    @Slot()
    def _auto_infect_if_needed(self) -> None:
        self._auto_watch_pending = False
        if not self.config.auto_watch_clipboard:
            return
        if time.monotonic() < self._ignore_clipboard_until:
            return
        clipboard = self.app.clipboard()
        if clipboard is None:
            return
        text = clipboard.text()
        if not text or not text.strip() or text == self._last_written_text:
            return
        if is_mostly_target(text, self.config.target):
            return
        self.infect_clipboard()

    @Slot()
    def cleanup(self) -> None:
        self.panel.prepare_quit()
        self.hotkey_manager.unregister_all()
        self.tray.hide()

    @Slot()
    def quit_app(self) -> None:
        self.panel.prepare_quit()
        self.panel.close()
        self.toast.close()
        self.cleanup()
        self.app.quit()


def run_tray_app(argv: list[str] | None = None) -> int:
    """Entrypoint for starting the tray application."""
    args = argv if argv is not None else sys.argv[1:]
    show_panel = "--panel" in args
    qt_app = QApplication(sys.argv)
    qt_app.setApplicationName("SCP-2565 艾莉森·埃尔卡特")
    controller = AlisonTrayApp(qt_app)
    controller.start(show_panel=show_panel, show_startup_toast=True)
    return qt_app.exec()

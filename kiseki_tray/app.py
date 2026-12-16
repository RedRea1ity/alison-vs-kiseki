"""System tray application coordinating hotkeys, clipboard 轨化, optional LLM, and UI."""

from __future__ import annotations

import ctypes
import sys
import time
import webbrowser
from typing import Optional

from PySide6.QtCore import QObject, QThread, QTimer, Signal, Slot
from PySide6.QtGui import QAction, QActionGroup
from PySide6.QtWidgets import QApplication, QMenu, QMessageBox, QSystemTrayIcon

from kiseki_core import (
    LEVEL_ORDER,
    LEVELS,
    SCENE_ORDER,
    SCENES,
    AutoProbeResult,
    ConnectionTestResult,
    GenerationTestResult,
    KisekiConfig,
    KisekiEngine,
    KisekiResult,
    ModelListResult,
    UpdateInfo,
    check_for_updates,
    fetch_models,
    find_working_model,
    is_already_kiseki,
    load_config,
    save_config,
    test_connection,
    test_generation,
    transform_auto,
)
from .hotkeys import GlobalHotkeyManager
from .icons import create_tray_icon
from .window import ControlPanelWindow, ToastOverlay


class _LlmTransformWorker(QThread):
    """Background worker executing optional LLM request without freezing Qt UI."""

    completed = Signal(object, bool)  # (KisekiResult, is_sandbox)

    def __init__(
        self,
        text: str,
        engine: KisekiEngine,
        config: KisekiConfig,
        *,
        is_sandbox: bool = False,
        force_mode: str | None = None,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._text = text
        self._engine = engine
        self._config = config
        self._is_sandbox = is_sandbox
        self._force_mode = force_mode

    def run(self) -> None:
        res = transform_auto(
            self._text,
            self._engine,
            self._config,
            force_mode=self._force_mode,
        )
        self.completed.emit(res, self._is_sandbox)


class _LlmDiagWorker(QThread):
    """Background worker for model discovery, connectivity test, and generation test."""

    completed = Signal(str, object)

    def __init__(
        self,
        kind: str,
        config: KisekiConfig,
        *,
        sample_text: str = "",
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._kind = kind
        self._config = config
        self._sample_text = sample_text

    def run(self) -> None:
        if self._kind == "models":
            res: object = fetch_models(
                base_url=self._config.llm_base_url,
                api_key=self._config.llm_api_key,
                provider=self._config.llm_provider,
                timeout=self._config.llm_timeout,
            )
        elif self._kind == "probe":
            res = find_working_model(
                base_url=self._config.llm_base_url,
                api_key=self._config.llm_api_key,
                provider=self._config.llm_provider,
                timeout=min(10.0, float(self._config.llm_timeout or 10.0)),
            )
        elif self._kind == "conn":
            res = test_connection(
                base_url=self._config.llm_base_url,
                api_key=self._config.llm_api_key,
                model=self._config.llm_model,
                provider=self._config.llm_provider,
                timeout=self._config.llm_timeout,
            )
        else:
            res = test_generation(
                self._sample_text,
                base_url=self._config.llm_base_url,
                api_key=self._config.llm_api_key,
                model=self._config.llm_model,
                provider=self._config.llm_provider,
                output_lang=self._config.llm_output_lang,
                level=self._config.level,
                scene=self._config.scene,
                allow_japanese=self._config.allow_japanese,
                enable_roll_call=self._config.enable_roll_call,
                preserve_chat_tokens=self._config.preserve_chat_tokens,
                timeout=self._config.llm_timeout,
            )
        self.completed.emit(self._kind, res)


class _UpdateCheckWorker(QThread):
    """Background worker querying GitHub Releases for kiseki-v* updates."""

    completed = Signal(object)

    def run(self) -> None:
        info = check_for_updates(asset_suffix=".exe")
        self.completed.emit(info)


class KisekiTrayApp(QObject):
    """Main controller for the kiseki-lang Windows tray utility."""

    def __init__(
        self,
        app: QApplication,
        *,
        config: KisekiConfig | None = None,
        engine: KisekiEngine | None = None,
        register_hotkeys: bool = True,
    ) -> None:
        super().__init__(app)
        self.app = app
        self.app.setQuitOnLastWindowClosed(False)

        self.config = config if config is not None else load_config()
        self.engine = engine if engine is not None else KisekiEngine()

        self._last_original_text: Optional[str] = None
        self._last_written_text: Optional[str] = None
        self._ignore_clipboard_until: float = 0.0
        self._first_hide_notified = False
        self._auto_watch_pending = False
        self._hotkey_init_ok = True
        self._hotkey_init_msg = ""
        self._active_workers: list[QThread] = []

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
        self.panel.transform_clipboard_requested.connect(self.transform_clipboard)
        self.panel.undo_clipboard_requested.connect(self.undo_clipboard)
        self.panel.llm_sandbox_requested.connect(self._on_llm_sandbox_requested)
        self.panel.llm_fetch_models_requested.connect(self._on_llm_fetch_models)
        self.panel.llm_probe_working_requested.connect(self._on_llm_probe_working)
        self.panel.llm_test_connection_requested.connect(self._on_llm_test_conn)
        self.panel.llm_test_generation_requested.connect(self._on_llm_test_gen)
        self.panel.check_update_requested.connect(self._on_check_update_requested)
        self.panel.hidden_to_tray.connect(self._on_panel_hidden)
        self.tray.activated.connect(self._on_tray_activated)

        clipboard = self.app.clipboard()
        if clipboard is not None:
            clipboard.dataChanged.connect(self._on_clipboard_changed)

        self.app.aboutToQuit.connect(self.cleanup)

        if register_hotkeys:
            self._hotkey_init_ok = self.apply_hotkeys(
                self.config.hotkey_transform,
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
                    "⚠ 轨言轨语终端已启动，但部分热键冲突",
                    f"{self._hotkey_init_msg}（请打开托盘控制面板更换热键）",
                    kind="error",
                    duration_ms=4200,
                )
            else:
                self.toast.show_message(
                    "轨言轨语导力终端已就绪 · 后台托盘待命",
                    f"复制文本后按 {self.config.hotkey_transform} 即可轨化（托盘可打开控制面板）",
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
        scene_name = SCENES.get(self.config.scene, {}).get("short_name", "自动")
        watch_tip = " [自动监控中]" if self.config.auto_watch_clipboard else ""
        self.tray.setToolTip(
            f"Kiseki-Lang 轨言轨语生成器\n等级: {level_name} · 场景: {scene_name}{watch_tip}\n热键: {self.config.hotkey_transform}"
        )

    @Slot()
    def _restore_tray_icon(self) -> None:
        self._update_tray_icon(self._base_icon_mode())

    def _flash_tray_icon(self) -> None:
        self._update_tray_icon("flash")
        self._flash_timer.start(550)

    def _rebuild_tray_menu(self) -> None:
        self._tray_menu.clear()
        level_short = str(LEVELS[self.config.level]["short_name"])
        scene_short = SCENES.get(self.config.scene, {}).get("short_name", "自动")

        header = QAction(
            f"状态: {level_short} · 场景:{scene_short}", self._tray_menu
        )
        header.setEnabled(False)
        self._tray_menu.addAction(header)
        self._tray_menu.addSeparator()

        act_transform = QAction(
            f"⚡ 立即轨化剪贴板 ({self.config.hotkey_transform})", self._tray_menu
        )
        act_transform.triggered.connect(self.transform_clipboard)
        self._tray_menu.addAction(act_transform)

        act_undo = QAction(
            f"↩ 还原剪贴板原文 ({self.config.hotkey_undo})", self._tray_menu
        )
        act_undo.setEnabled(self._last_original_text is not None)
        act_undo.triggered.connect(self.undo_clipboard)
        self._tray_menu.addAction(act_undo)

        self._tray_menu.addSeparator()

        level_menu = self._tray_menu.addMenu("🎚 轨化浓度等级")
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

        scene_menu = self._tray_menu.addMenu("🎭 场景配方")
        scene_group = QActionGroup(scene_menu)
        scene_group.setExclusive(True)
        for sc_id in SCENE_ORDER:
            meta = SCENES[sc_id]
            act = QAction(meta["name"], scene_menu, checkable=True)
            act.setChecked(self.config.scene == sc_id)
            act.triggered.connect(
                lambda _checked=False, sid=sc_id: self.set_scene(sid)
            )
            scene_group.addAction(act)
            scene_menu.addAction(act)

        mode_menu = self._tray_menu.addMenu("⚙ 生成模式")
        mode_group = QActionGroup(mode_menu)
        mode_group.setExclusive(True)
        for m_id, m_label in (
            ("local", "纯规则离线"),
            ("llm_with_fallback", "AI优先 · 无效自动降级规则"),
            ("llm_only", "纯 AI · 失败不降级"),
        ):
            act = QAction(m_label, mode_menu, checkable=True)
            act.setChecked(self.config.engine_mode == m_id)
            act.triggered.connect(
                lambda _checked=False, mid=m_id: self.set_engine_mode(mid)
            )
            mode_group.addAction(act)
            mode_menu.addAction(act)

        lang_menu = self._tray_menu.addMenu("🌐 AI 输出语言")
        lang_group = QActionGroup(lang_menu)
        lang_group.setExclusive(True)
        for lang_id, lang_label in (
            ("zh", "🇨🇳 中文轨语（防日文漂移）"),
            ("ja", "🇯🇵 日文轨语（纯日文）"),
        ):
            act = QAction(lang_label, lang_menu, checkable=True)
            act.setChecked(self.config.llm_output_lang == lang_id)
            act.triggered.connect(
                lambda _checked=False, lid=lang_id: self.set_output_lang(lid)
            )
            lang_group.addAction(act)
            lang_menu.addAction(act)

        act_watch = QAction("👁 自动监控剪贴板 (高危整蛊)", self._tray_menu, checkable=True)
        act_watch.setChecked(self.config.auto_watch_clipboard)
        act_watch.triggered.connect(self._toggle_auto_watch)
        self._tray_menu.addAction(act_watch)

        self._tray_menu.addSeparator()

        act_panel = QAction("🖥 打开导力控制面板", self._tray_menu)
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

    def set_scene(self, scene_id: str) -> None:
        if scene_id not in SCENES:
            return
        self.config.scene = scene_id
        save_config(self.config)
        self.panel.sync_from_config()
        self._update_tray_icon(self._base_icon_mode())
        self._rebuild_tray_menu()

    def set_engine_mode(self, mode_id: str) -> None:
        if mode_id not in ("local", "llm_with_fallback", "llm_only"):
            return
        self.config.engine_mode = mode_id
        save_config(self.config)
        self.panel.sync_from_config()
        self._update_tray_icon(self._base_icon_mode())
        self._rebuild_tray_menu()

    def set_output_lang(self, lang: str) -> None:
        if lang not in ("zh", "ja"):
            return
        self.config.llm_output_lang = lang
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
                    "👁 已开启剪贴板自动轨化",
                    "注意：接下来任何复制的人话都会在后台自动变成轨言轨语！",
                    kind="error",
                )
            else:
                self.toast.show_message(
                    "🛡 已关闭剪贴板自动轨化",
                    f"恢复为手动快捷键触发 ({self.config.hotkey_transform})",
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
                "轨言轨语终端仍在后台托盘运行",
                f"按 {self.config.hotkey_transform} 随时轨化剪贴板，双击托盘图标可重新打开面板",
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
        hk_transform: str,
        hk_cycle: str,
        hk_undo: str,
        *,
        notify_toast: bool = True,
    ) -> bool:
        """Register all three global hotkeys and report status in UI."""
        errors: list[str] = []
        mapping = [
            ("transform", hk_transform, "轨化剪贴板"),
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

        if "transform" in normalized:
            self.config.hotkey_transform = normalized["transform"]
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
            f"热键已生效：轨化 {self.config.hotkey_transform} · "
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
        self, hk_transform: str, hk_cycle: str, hk_undo: str
    ) -> None:
        self.apply_hotkeys(hk_transform, hk_cycle, hk_undo, notify_toast=True)

    @Slot(str)
    def _on_hotkey_triggered(self, action_name: str) -> None:
        if action_name == "transform":
            self.transform_clipboard()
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

    def _apply_clipboard_result(self, original: str, res: KisekiResult) -> None:
        if res.mode == "llm_error":
            self._restore_tray_icon()
            if self.config.show_toast:
                self.toast.show_message(
                    "❌ 纯 AI 模式生成失败（未降级）",
                    res.error or "请检查 AI 接口配置与网络",
                    kind="error",
                    duration_ms=4200,
                )
            return

        self._last_original_text = original
        self._write_clipboard(res.transformed)
        self._rebuild_tray_menu()
        self._flash_tray_icon()

        if self.config.show_toast:
            short_lvl = str(LEVELS[self.config.level]["short_name"])
            scene_short = SCENES.get(res.scene, {}).get("short_name", res.scene)
            if res.mode == "llm":
                tag = f"✨ AI轨化完成 [{short_lvl} · {scene_short}]"
            elif res.mode == "llm_fallback_local":
                tag = f"⚡ AI异常已降级规则 [{short_lvl} · {scene_short}]"
            else:
                tag = f"⚡ 剪贴板已轨化 [{short_lvl} · {scene_short}]"
            self.toast.show_message(tag, res.transformed, kind="success")

    @Slot()
    def transform_clipboard(self) -> None:
        """Read clipboard text, transform into 轨言轨语, write back, and show toast."""
        clipboard = self.app.clipboard()
        if clipboard is None:
            return
        text = clipboard.text()
        if not text or not text.strip():
            if self.config.show_toast:
                self.toast.show_message(
                    "剪贴板里没有文字",
                    "先 Ctrl+C 复制一句普通话，再按热键轨化",
                    kind="info",
                )
            return

        if is_already_kiseki(text):
            if self.config.show_toast:
                self.toast.show_message(
                    "这段话已经是纯正轨言轨语了",
                    text,
                    kind="info",
                )
            return

        if self.config.engine_mode in ("llm_with_fallback", "llm_only"):
            self._update_tray_icon("working")
            if self.config.show_toast:
                hint = (
                    "纯 AI 模式请求中（不降级）"
                    if self.config.engine_mode == "llm_only"
                    else "正在请求 AI 轨化（无效将自动降级规则）"
                )
                self.toast.show_message(
                    "✨ 正在吟唱导力术式...",
                    hint,
                    kind="working",
                    duration_ms=4000,
                )
            self._start_worker(text, is_sandbox=False, force_mode=self.config.engine_mode)
            return

        res = self.engine.transform(
            text,
            level=self.config.level,
            scene=self.config.scene,
            enable_roll_call=self.config.enable_roll_call,
            allow_japanese=self.config.allow_japanese,
            preserve_chat_tokens=self.config.preserve_chat_tokens,
        )
        self._apply_clipboard_result(text, res)

    def _start_worker(self, text: str, *, is_sandbox: bool, force_mode: str | None) -> None:
        worker = _LlmTransformWorker(
            text,
            self.engine,
            self.config,
            is_sandbox=is_sandbox,
            force_mode=force_mode,
            parent=self,
        )
        self._active_workers.append(worker)
        worker.completed.connect(
            lambda res, sb, w=worker: self._on_worker_completed(w, res, sb)
        )
        worker.finished.connect(lambda w=worker: self._cleanup_worker(w))
        worker.start()

    def _on_worker_completed(
        self, _worker: _LlmTransformWorker, res: KisekiResult, is_sandbox: bool
    ) -> None:
        if is_sandbox:
            if res.mode == "llm":
                meta = f"[AI 轨化成功 · {SCENES.get(res.scene, {}).get('short_name', res.scene)}]"
                self.panel.set_sandbox_ai_result(res.transformed, meta)
            elif res.mode == "llm_error":
                meta = f"[❌ 纯 AI 失败: {res.error}]"
                self.panel.set_sandbox_ai_result(f"AI 生成失败（未降级）：\n{res.error}", meta)
            else:
                meta = f"[AI 不可用({res.error}) -> 已降级规则]"
                self.panel.set_sandbox_ai_result(res.transformed, meta)
            return
        self._apply_clipboard_result(res.original, res)

    def _cleanup_worker(self, worker: QThread) -> None:
        if worker in self._active_workers:
            self._active_workers.remove(worker)
        worker.deleteLater()

    @Slot(str)
    def _on_llm_sandbox_requested(self, text: str) -> None:
        mode = "llm_only" if self.config.engine_mode == "llm_only" else "llm_with_fallback"
        self._start_worker(text, is_sandbox=True, force_mode=mode)

    def _start_diag_worker(self, kind: str, sample_text: str = "") -> None:
        worker = _LlmDiagWorker(kind, self.config, sample_text=sample_text, parent=self)
        self._active_workers.append(worker)
        worker.completed.connect(self._on_diag_completed)
        worker.finished.connect(lambda w=worker: self._cleanup_worker(w))
        worker.start()

    @Slot()
    def _on_llm_fetch_models(self) -> None:
        self._start_diag_worker("models")

    @Slot()
    def _on_llm_probe_working(self) -> None:
        self._start_diag_worker("probe")

    @Slot()
    def _on_llm_test_conn(self) -> None:
        self._start_diag_worker("conn")

    @Slot(str)
    def _on_llm_test_gen(self, sample_text: str) -> None:
        self._start_diag_worker("gen", sample_text=sample_text)

    def _on_diag_completed(self, kind: str, result: object) -> None:
        self.panel.set_llm_busy(False)
        if kind == "models" and isinstance(result, ModelListResult):
            if result.ok:
                self.panel.populate_models(result.models)
                extra = f"，已过滤 {result.filtered_non_chat} 个绘图/视频模型" if result.filtered_non_chat else ""
                note = f"；{result.source_note}" if result.source_note else ""
                self.panel.set_llm_status(
                    "ok",
                    f"✅ 查询成功：获取到 {len(result.models)} 个可用对话模型（{result.latency_ms}ms{extra}）{note}",
                )
            else:
                self.panel.set_llm_status("error", f"❌ 查询模型失败：{result.error}")
            return

        if kind == "probe" and isinstance(result, AutoProbeResult):
            if result.ok:
                if result.models:
                    self.panel.populate_models(result.models)
                self.config.llm_model = result.model
                save_config(self.config)
                self.panel.sync_from_config()
                self.panel.set_llm_status("ok", f"✅ {result.message}")
            else:
                self.panel.set_llm_status("error", f"❌ 自动探测失败：{result.error}")
            return

        if kind == "conn" and isinstance(result, ConnectionTestResult):
            if result.ok:
                if result.models:
                    self.panel.populate_models(result.models)
                self.panel.set_llm_status("ok", f"✅ {result.message}")
            else:
                self.panel.set_llm_status("error", f"❌ 连通性测试失败：{result.error}")
            return

        if kind == "gen" and isinstance(result, GenerationTestResult):
            if result.ok:
                route_tag = f" · {result.route_used}" if result.route_used else ""
                self.panel.set_llm_status(
                    "ok",
                    f"✅ 生成测试通过（{result.latency_ms}ms{route_tag} · {result.model}），结果已写入下方沙盒。",
                )
                self.panel.set_sandbox_ai_result(
                    result.output,
                    f"[🧪 AI 生成测试通过 · {result.latency_ms}ms{route_tag} · {result.model}]",
                )
            else:
                self.panel.set_llm_status(
                    "error",
                    f"❌ 生成测试失败（{result.latency_ms}ms）：{result.error}",
                )

    @Slot()
    def _on_check_update_requested(self) -> None:
        worker = _UpdateCheckWorker(self)
        self._active_workers.append(worker)
        worker.completed.connect(self._on_update_checked)
        worker.finished.connect(lambda w=worker: self._cleanup_worker(w))
        worker.start()

    def _on_update_checked(self, info: UpdateInfo) -> None:
        self.panel.reset_update_button()
        if not info.ok:
            ans = QMessageBox.warning(
                self.panel,
                "检查更新失败",
                f"无法连接 GitHub Releases：\n{info.error}\n\n是否用浏览器手动打开 Releases 页面？",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if ans == QMessageBox.StandardButton.Yes:
                webbrowser.open(info.html_url)
            return

        if info.has_update:
            ans = QMessageBox.information(
                self.panel,
                f"发现新版本 {info.latest_tag}",
                f"当前版本：v{info.current_version}\n最新版本：{info.latest_tag}\n\n{info.notes or '点击确定前往下载最新版。'}\n\n是否立即打开下载链接？",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if ans == QMessageBox.StandardButton.Yes:
                webbrowser.open(info.download_url)
        else:
            QMessageBox.information(
                self.panel,
                "已是最新版本",
                f"当前已是「轨言轨语主线」最新版本：{info.latest_tag} (v{info.current_version})",
            )

    @Slot()
    def undo_clipboard(self) -> None:
        """Restore the original clipboard text prior to the last transformation."""
        if self._last_original_text is None:
            if self.config.show_toast:
                self.toast.show_message(
                    "没有可还原的剪贴板记录",
                    "先执行一次轨化操作后才可还原",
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
        QTimer.singleShot(80, self._auto_transform_if_needed)

    @Slot()
    def _auto_transform_if_needed(self) -> None:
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
        if is_already_kiseki(text):
            return
        self.transform_clipboard()

    @Slot()
    def cleanup(self) -> None:
        self.panel.prepare_quit()
        for worker in list(self._active_workers):
            if worker.isRunning():
                worker.wait(1500)
        self.hotkey_manager.unregister_all()
        self.tray.hide()

    @Slot()
    def quit_app(self) -> None:
        self.panel.prepare_quit()
        self.panel.close()
        self.toast.close()
        self.cleanup()
        self.app.quit()


def _set_windows_app_id() -> None:
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("KisekiLang.TrayApp.1")
    except Exception:
        pass


def run_tray_app(argv: list[str] | None = None) -> int:
    """Entrypoint for starting the tray application."""
    args = argv if argv is not None else sys.argv[1:]
    if "--tray" in args or "--silent" in args:
        show_panel = False
    else:
        show_panel = "--panel" in args or bool(getattr(sys, "frozen", False))

    _set_windows_app_id()
    qt_app = QApplication(sys.argv)
    qt_app.setApplicationName("Kiseki-Lang 轨言轨语生成器")
    qt_app.setWindowIcon(create_tray_icon("normal"))
    controller = KisekiTrayApp(qt_app)
    controller.start(show_panel=show_panel, show_startup_toast=True)
    return qt_app.exec()

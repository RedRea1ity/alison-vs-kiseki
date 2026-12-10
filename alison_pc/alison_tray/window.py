"""PySide6 UI components: non-intrusive ToastOverlay and SCP ControlPanelWindow."""

from __future__ import annotations

import random

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QCloseEvent, QGuiApplication
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from alison_core import AlisonEngine, AppConfig, LEVEL_ORDER, LEVELS, save_config
from .icons import create_tray_icon

_DEFAULT_SANDBOX_TEXT = (
    "兄弟你昨晚在群里发的那段话差点把我CPU干烧了，"
    "你是不是真该去医院看看脑子了 [捂脸]"
)

_PANEL_QSS = """
QWidget#ControlPanelRoot {
    background-color: #0D1117;
    color: #E6EDF3;
    font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif;
    font-size: 13px;
}
QFrame.Card {
    background-color: #161B22;
    border: 1px solid #30363D;
    border-radius: 8px;
}
QLabel.SectionTitle {
    color: #7EE787;
    font-weight: bold;
    font-size: 13px;
}
QLabel.Muted {
    color: #8B949E;
    font-size: 12px;
}
QLabel#HeaderTitle {
    color: #E6EDF3;
    font-size: 16px;
    font-weight: bold;
    font-family: "Consolas", "Microsoft YaHei UI", monospace;
}
QLabel#EngineBadge {
    background-color: #132E1C;
    color: #56D364;
    border: 1px solid #2EA043;
    border-radius: 10px;
    padding: 2px 10px;
    font-size: 11px;
    font-family: "Consolas", monospace;
}
QLineEdit, QPlainTextEdit {
    background-color: #0D1117;
    color: #E6EDF3;
    border: 1px solid #30363D;
    border-radius: 6px;
    padding: 6px 8px;
    selection-background-color: #1F6FEB;
}
QLineEdit:focus, QPlainTextEdit:focus {
    border-color: #58A6FF;
}
QPushButton {
    background-color: #21262D;
    color: #E6EDF3;
    border: 1px solid #30363D;
    border-radius: 6px;
    padding: 5px 12px;
}
QPushButton:hover {
    background-color: #30363D;
    border-color: #8B949E;
}
QPushButton#PrimaryBtn {
    background-color: #238636;
    border-color: #2EA043;
    color: #FFFFFF;
    font-weight: bold;
}
QPushButton#PrimaryBtn:hover {
    background-color: #2EA043;
}
QPushButton.ChipBtn {
    background-color: #0D1117;
    border: 1px solid #30363D;
    border-radius: 12px;
    padding: 3px 10px;
    font-size: 12px;
    color: #C9D1D9;
}
QPushButton.ChipBtn:hover {
    border-color: #58A6FF;
    color: #58A6FF;
}
QPushButton.ChipBtn[active="true"] {
    background-color: #132E1C;
    border-color: #39D353;
    color: #7EE787;
}
QRadioButton, QCheckBox {
    spacing: 6px;
    color: #E6EDF3;
}
QCheckBox#DangerCheck {
    color: #FFA198;
}
QSlider::groove:horizontal {
    height: 6px;
    background: #30363D;
    border-radius: 3px;
}
QSlider::handle:horizontal {
    background: #39D353;
    border: 1px solid #56D364;
    width: 14px;
    height: 14px;
    margin: -4px 0;
    border-radius: 7px;
}
QSlider::sub-page:horizontal {
    background: #2EA043;
    border-radius: 3px;
}
"""


class ToastOverlay(QWidget):
    """Non-focus-stealing bottom-right SCP status popup."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFixedWidth(360)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        self._card = QFrame(self)
        self._card.setObjectName("ToastCard")
        card_layout = QVBoxLayout(self._card)
        card_layout.setContentsMargins(14, 10, 14, 10)
        card_layout.setSpacing(4)

        self._title_label = QLabel(self._card)
        self._title_label.setWordWrap(True)
        self._title_label.setStyleSheet(
            "color: #7EE787; font-weight: bold; font-size: 13px;"
        )

        self._body_label = QLabel(self._card)
        self._body_label.setWordWrap(True)
        self._body_label.setStyleSheet("color: #C9D1D9; font-size: 12px;")

        card_layout.addWidget(self._title_label)
        card_layout.addWidget(self._body_label)
        outer.addWidget(self._card)

        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self.hide)

    def show_message(
        self,
        title: str,
        body: str = "",
        *,
        kind: str = "success",
        duration_ms: int = 2400,
    ) -> None:
        """Display toast at bottom-right without stealing active window focus."""
        if kind == "error":
            accent = "#F85149"
            title_color = "#FF7B72"
        elif kind == "info":
            accent = "#58A6FF"
            title_color = "#79C0FF"
        else:
            accent = "#39D353"
            title_color = "#7EE787"

        self._card.setStyleSheet(
            f"""
            QFrame#ToastCard {{
                background-color: rgba(13, 17, 23, 242);
                border: 1px solid #30363D;
                border-left: 4px solid {accent};
                border-radius: 8px;
            }}
            """
        )
        self._title_label.setStyleSheet(
            f"color: {title_color}; font-weight: bold; font-size: 13px;"
        )
        self._title_label.setText(title)

        cleaned_body = " ".join((body or "").split())
        if len(cleaned_body) > 72:
            cleaned_body = cleaned_body[:70] + "..."
        self._body_label.setText(cleaned_body)
        self._body_label.setVisible(bool(cleaned_body))

        self.adjustSize()
        screen = QGuiApplication.primaryScreen()
        if screen is not None:
            geom = screen.availableGeometry()
            x = geom.right() - self.width() - 18
            y = geom.bottom() - self.height() - 18
            self.move(x, y)

        self.show()
        self.raise_()
        self._hide_timer.start(max(600, duration_ms))


class ControlPanelWindow(QWidget):
    """SCP-2565 control panel and live sandbox opened from the system tray."""

    config_updated = Signal()
    hotkeys_apply_requested = Signal(str, str, str)
    infect_clipboard_requested = Signal()
    undo_clipboard_requested = Signal()
    hidden_to_tray = Signal()

    def __init__(
        self,
        config: AppConfig,
        engine: AlisonEngine,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.config = config
        self.engine = engine
        self._syncing = False
        self._sandbox_seed = 2565
        self._allow_close = False

        self.setObjectName("ControlPanelRoot")
        self.setWindowTitle("SCP-2565 // 艾莉森·埃尔卡特 语义污染终端")
        self.setWindowIcon(create_tray_icon("normal"))
        self.resize(620, 740)
        self.setMinimumSize(540, 620)
        self.setStyleSheet(_PANEL_QSS)

        self._build_ui()
        self.sync_from_config()
        self.refresh_sandbox()

    def _build_ui(self) -> None:
        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(14, 12, 14, 12)
        root_layout.setSpacing(10)

        # Top header
        header = QHBoxLayout()
        title = QLabel("SCP-2565 // 艾莉森·埃尔卡特语义污染终端", self)
        title.setObjectName("HeaderTitle")
        self._engine_badge = QLabel(f"分词引擎: {self.engine.backend_name}", self)
        self._engine_badge.setObjectName("EngineBadge")
        header.addWidget(title)
        header.addStretch(1)
        header.addWidget(self._engine_badge)
        root_layout.addLayout(header)

        # Scroll area for main cards
        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setStyleSheet("QScrollArea { background: transparent; }")

        body = QWidget()
        body.setStyleSheet("background: transparent;")
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(0, 0, 4, 0)
        body_layout.setSpacing(10)

        # 1. Target host card
        target_card = QFrame(body)
        target_card.setProperty("class", "Card")
        target_layout = QVBoxLayout(target_card)
        target_layout.setContentsMargins(12, 10, 12, 10)
        target_layout.setSpacing(8)

        t_title = QLabel("宿主词设定（将被强行同化成什么）", target_card)
        t_title.setProperty("class", "SectionTitle")
        target_layout.addWidget(t_title)

        t_row = QHBoxLayout()
        self._target_input = QLineEdit(target_card)
        self._target_input.setPlaceholderText("输入任意宿主词，比如朋友外号...")
        self._target_input.returnPressed.connect(self._on_apply_target)
        apply_target_btn = QPushButton("应用", target_card)
        apply_target_btn.setObjectName("PrimaryBtn")
        apply_target_btn.clicked.connect(self._on_apply_target)
        t_row.addWidget(self._target_input, 1)
        t_row.addWidget(apply_target_btn)
        target_layout.addLayout(t_row)

        self._chips_layout = QHBoxLayout()
        self._chips_layout.setSpacing(6)
        target_layout.addLayout(self._chips_layout)
        body_layout.addWidget(target_card)

        # 2. Infection parameters card
        param_card = QFrame(body)
        param_card.setProperty("class", "Card")
        param_layout = QVBoxLayout(param_card)
        param_layout.setContentsMargins(12, 10, 12, 10)
        param_layout.setSpacing(8)

        p_title = QLabel("收容失效等级与语义污染参数", param_card)
        p_title.setProperty("class", "SectionTitle")
        param_layout.addWidget(p_title)

        level_row = QHBoxLayout()
        self._level_group = QButtonGroup(self)
        self._level_radios: dict[str, QRadioButton] = {}
        for lvl_id in LEVEL_ORDER:
            meta = LEVELS[lvl_id]
            radio = QRadioButton(str(meta["name"]), param_card)
            radio.setToolTip(str(meta["description"]))
            self._level_group.addButton(radio)
            self._level_radios[lvl_id] = radio
            radio.toggled.connect(
                lambda checked, lid=lvl_id: self._on_level_toggled(lid, checked)
            )
            level_row.addWidget(radio)
        level_row.addStretch(1)
        param_layout.addLayout(level_row)

        slider_row = QHBoxLayout()
        slider_lbl = QLabel("感染浓度:", param_card)
        self._intensity_slider = QSlider(Qt.Orientation.Horizontal, param_card)
        self._intensity_slider.setRange(0, 100)
        self._intensity_slider.valueChanged.connect(self._on_intensity_changed)
        self._intensity_val_lbl = QLabel("72%", param_card)
        self._intensity_val_lbl.setMinimumWidth(42)
        self._intensity_val_lbl.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        slider_row.addWidget(slider_lbl)
        slider_row.addWidget(self._intensity_slider, 1)
        slider_row.addWidget(self._intensity_val_lbl)
        param_layout.addLayout(slider_row)

        checks_grid = QGridLayout()
        checks_grid.setSpacing(6)
        self._chk_progressive = QCheckBox("渐进感染（句子越往后感染越重）", param_card)
        self._chk_sticky = QCheckBox("概念一致性同化（同词必传染）", param_card)
        self._chk_preserve = QCheckBox("保留 [表情] / URL / @提及", param_card)
        self._chk_toast = QCheckBox("触发时显示右下角提示", param_card)
        self._chk_auto_watch = QCheckBox(
            "自动监控剪贴板（高危整蛊：复制即自动替换）", param_card
        )
        self._chk_auto_watch.setObjectName("DangerCheck")

        for chk in (
            self._chk_progressive,
            self._chk_sticky,
            self._chk_preserve,
            self._chk_toast,
            self._chk_auto_watch,
        ):
            chk.toggled.connect(self._on_checkbox_changed)

        checks_grid.addWidget(self._chk_progressive, 0, 0)
        checks_grid.addWidget(self._chk_sticky, 0, 1)
        checks_grid.addWidget(self._chk_preserve, 1, 0)
        checks_grid.addWidget(self._chk_toast, 1, 1)
        checks_grid.addWidget(self._chk_auto_watch, 2, 0, 1, 2)
        param_layout.addLayout(checks_grid)
        body_layout.addWidget(param_card)

        # 3. Hotkeys card
        hk_card = QFrame(body)
        hk_card.setProperty("class", "Card")
        hk_layout = QVBoxLayout(hk_card)
        hk_layout.setContentsMargins(12, 10, 12, 10)
        hk_layout.setSpacing(8)

        hk_title = QLabel("全局热键（在 QQ / 微信 / Discord 直接触发）", hk_card)
        hk_title.setProperty("class", "SectionTitle")
        hk_layout.addWidget(hk_title)

        hk_grid = QGridLayout()
        hk_grid.setSpacing(6)
        self._hk_infect_edit = QLineEdit(hk_card)
        self._hk_cycle_edit = QLineEdit(hk_card)
        self._hk_undo_edit = QLineEdit(hk_card)

        hk_grid.addWidget(QLabel("污染剪贴板:", hk_card), 0, 0)
        hk_grid.addWidget(self._hk_infect_edit, 0, 1)
        hk_grid.addWidget(QLabel("切换等级:", hk_card), 0, 2)
        hk_grid.addWidget(self._hk_cycle_edit, 0, 3)
        hk_grid.addWidget(QLabel("还原剪贴板:", hk_card), 1, 0)
        hk_grid.addWidget(self._hk_undo_edit, 1, 1)

        save_hk_btn = QPushButton("保存并重新注册热键", hk_card)
        save_hk_btn.clicked.connect(self._on_apply_hotkeys)
        hk_grid.addWidget(save_hk_btn, 1, 2, 1, 2)
        hk_layout.addLayout(hk_grid)

        self._hk_status_lbl = QLabel(
            "对线流程：复制朋友轨言轨语 (Ctrl+C) → 按污染热键 → 粘贴 (Ctrl+V)", hk_card
        )
        self._hk_status_lbl.setProperty("class", "Muted")
        self._hk_status_lbl.setWordWrap(True)
        hk_layout.addWidget(self._hk_status_lbl)
        body_layout.addWidget(hk_card)

        # 4. Sandbox card
        sb_card = QFrame(body)
        sb_card.setProperty("class", "Card")
        sb_layout = QVBoxLayout(sb_card)
        sb_layout.setContentsMargins(12, 10, 12, 10)
        sb_layout.setSpacing(8)

        sb_title = QLabel("实时试毒沙盒", sb_card)
        sb_title.setProperty("class", "SectionTitle")
        sb_layout.addWidget(sb_title)

        self._sandbox_input = QPlainTextEdit(_DEFAULT_SANDBOX_TEXT, sb_card)
        self._sandbox_input.setFixedHeight(76)
        self._sandbox_input.textChanged.connect(self.refresh_sandbox)

        self._sandbox_output = QPlainTextEdit(sb_card)
        self._sandbox_output.setReadOnly(True)
        self._sandbox_output.setFixedHeight(92)

        sb_btns = QHBoxLayout()
        reroll_btn = QPushButton("🎲 重新掷骰", sb_card)
        reroll_btn.clicked.connect(self._on_reroll_sandbox)
        copy_btn = QPushButton("📋 复制结果", sb_card)
        copy_btn.clicked.connect(self._on_copy_sandbox)
        clip_btn = QPushButton("⚡ 污染当前剪贴板", sb_card)
        clip_btn.setObjectName("PrimaryBtn")
        clip_btn.clicked.connect(self.infect_clipboard_requested.emit)
        undo_btn = QPushButton("↩ 还原剪贴板", sb_card)
        undo_btn.clicked.connect(self.undo_clipboard_requested.emit)

        sb_btns.addWidget(reroll_btn)
        sb_btns.addWidget(copy_btn)
        sb_btns.addStretch(1)
        sb_btns.addWidget(undo_btn)
        sb_btns.addWidget(clip_btn)

        sb_layout.addWidget(self._sandbox_input)
        sb_layout.addWidget(self._sandbox_output)
        sb_layout.addLayout(sb_btns)
        body_layout.addWidget(sb_card)

        body_layout.addStretch(1)
        scroll.setWidget(body)
        root_layout.addWidget(scroll, 1)

    def _rebuild_target_chips(self) -> None:
        while self._chips_layout.count():
            item = self._chips_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

        for item in self.config.recent_targets[:6]:
            btn = QPushButton(item, self)
            btn.setProperty("class", "ChipBtn")
            btn.setProperty("active", "true" if item == self.config.target else "false")
            btn.clicked.connect(lambda _=False, t=item: self._select_target(t))
            self._chips_layout.addWidget(btn)
        self._chips_layout.addStretch(1)

    def update_engine_badge(self) -> None:
        self._engine_badge.setText(f"分词引擎: {self.engine.backend_name}")

    def sync_from_config(self) -> None:
        """Synchronize all UI widgets from self.config without triggering saves."""
        self._syncing = True
        try:
            self._target_input.setText(self.config.target)
            self._rebuild_target_chips()

            radio = self._level_radios.get(self.config.level)
            if radio is not None:
                radio.setChecked(True)

            pct = int(round(self.config.intensity * 100))
            self._intensity_slider.setValue(pct)
            self._intensity_val_lbl.setText(f"{pct}%")

            self._chk_progressive.setChecked(self.config.progressive)
            self._chk_sticky.setChecked(self.config.sticky_infection)
            self._chk_preserve.setChecked(self.config.preserve_chat_tokens)
            self._chk_toast.setChecked(self.config.show_toast)
            self._chk_auto_watch.setChecked(self.config.auto_watch_clipboard)

            self._hk_infect_edit.setText(self.config.hotkey_infect)
            self._hk_cycle_edit.setText(self.config.hotkey_cycle_level)
            self._hk_undo_edit.setText(self.config.hotkey_undo)
            self.update_engine_badge()
        finally:
            self._syncing = False
        self.refresh_sandbox()

    def set_hotkey_status(self, ok: bool, message: str) -> None:
        color = "#56D364" if ok else "#FF7B72"
        self._hk_status_lbl.setStyleSheet(f"color: {color}; font-size: 12px;")
        self._hk_status_lbl.setText(message)

    def _commit_config(self) -> None:
        save_config(self.config)
        self.config_updated.emit()
        self.refresh_sandbox()

    def _select_target(self, target_text: str) -> None:
        self.config.record_target(target_text)
        self.sync_from_config()
        self._commit_config()

    def _on_apply_target(self) -> None:
        self._select_target(self._target_input.text())

    def _on_level_toggled(self, level_id: str, checked: bool) -> None:
        if self._syncing or not checked:
            return
        self.config.level = level_id
        default_int = float(LEVELS[level_id]["default_intensity"])
        self.config.intensity = default_int
        self._syncing = True
        try:
            pct = int(round(default_int * 100))
            self._intensity_slider.setValue(pct)
            self._intensity_val_lbl.setText(f"{pct}%")
        finally:
            self._syncing = False
        self._commit_config()

    def _on_intensity_changed(self, value: int) -> None:
        self._intensity_val_lbl.setText(f"{value}%")
        if self._syncing:
            return
        self.config.intensity = value / 100.0
        self._commit_config()

    def _on_checkbox_changed(self) -> None:
        if self._syncing:
            return
        self.config.progressive = self._chk_progressive.isChecked()
        self.config.sticky_infection = self._chk_sticky.isChecked()
        self.config.preserve_chat_tokens = self._chk_preserve.isChecked()
        self.config.show_toast = self._chk_toast.isChecked()
        self.config.auto_watch_clipboard = self._chk_auto_watch.isChecked()
        self._commit_config()

    def _on_apply_hotkeys(self) -> None:
        self.hotkeys_apply_requested.emit(
            self._hk_infect_edit.text().strip(),
            self._hk_cycle_edit.text().strip(),
            self._hk_undo_edit.text().strip(),
        )

    def _on_reroll_sandbox(self) -> None:
        self._sandbox_seed = random.randint(1, 999999)
        self.refresh_sandbox()

    def _on_copy_sandbox(self) -> None:
        clipboard = QGuiApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(self._sandbox_output.toPlainText())

    def refresh_sandbox(self) -> None:
        text = self._sandbox_input.toPlainText()
        if not text.strip():
            self._sandbox_output.setPlainText("")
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
            seed=self._sandbox_seed,
        )
        self._sandbox_output.setPlainText(res.infected)

    def prepare_quit(self) -> None:
        """Allow the window to close permanently when the app is exiting."""
        self._allow_close = True

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        """Hide to tray instead of quitting when user closes the window."""
        if self._allow_close:
            event.accept()
            return
        event.ignore()
        self.hide()
        self.hidden_to_tray.emit()

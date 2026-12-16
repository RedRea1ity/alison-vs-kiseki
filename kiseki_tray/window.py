"""PySide6 UI components: non-focus-stealing ToastOverlay and Orbal ControlPanelWindow."""

from __future__ import annotations

import random

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QCloseEvent, QGuiApplication
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from kiseki_core import (
    CURRENT_VERSION,
    LEVEL_ORDER,
    LEVELS,
    PROVIDER_PRESETS,
    SANDBOX_PRESETS,
    SCENE_ORDER,
    SCENES,
    KisekiConfig,
    KisekiEngine,
    is_non_chat_model,
    save_config,
)
from .icons import create_tray_icon

_DEFAULT_SANDBOX_TEXT = SANDBOX_PRESETS[1][1]  # "让产品部和工程部下周把方案定下来。"

_PANEL_QSS = """
QWidget#ControlPanelRoot {
    background-color: #0B0F17;
    color: #E6EDF3;
    font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif;
    font-size: 13px;
}
QFrame.Card {
    background-color: #131924;
    border: 1px solid #2B3445;
    border-radius: 8px;
}
QLabel.SectionTitle {
    color: #E3B341;
    font-weight: bold;
    font-size: 13px;
}
QLabel.Muted {
    color: #8B949E;
    font-size: 12px;
}
QLabel#HeaderTitle {
    color: #F5E6C4;
    font-size: 16px;
    font-weight: bold;
    font-family: "Consolas", "Microsoft YaHei UI", monospace;
}
QLabel#EngineBadge {
    background-color: #1A2232;
    color: #E3B341;
    border: 1px solid #9E7722;
    border-radius: 10px;
    padding: 2px 10px;
    font-size: 11px;
    font-family: "Consolas", "Microsoft YaHei UI", monospace;
}
QLineEdit, QPlainTextEdit, QComboBox {
    background-color: #0B0F17;
    color: #E6EDF3;
    border: 1px solid #2B3445;
    border-radius: 6px;
    padding: 5px 8px;
    selection-background-color: #1F6FEB;
}
QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus {
    border-color: #E3B341;
}
QComboBox QAbstractItemView {
    background-color: #131924;
    color: #E6EDF3;
    border: 1px solid #2B3445;
    selection-background-color: #261E0B;
    selection-color: #F2CC60;
}
QPushButton {
    background-color: #1E2636;
    color: #E6EDF3;
    border: 1px solid #303A4D;
    border-radius: 6px;
    padding: 5px 12px;
}
QPushButton:hover {
    background-color: #2A3448;
    border-color: #8B949E;
}
QPushButton#PrimaryBtn {
    background-color: #9E6B12;
    border-color: #E3B341;
    color: #FFFFFF;
    font-weight: bold;
}
QPushButton#PrimaryBtn:hover {
    background-color: #B87D18;
}
QPushButton#AccentBtn {
    background-color: #16324F;
    border-color: #58A6FF;
    color: #D2E8FF;
    font-weight: bold;
}
QPushButton#AccentBtn:hover {
    background-color: #1E446B;
}
QPushButton.ChipBtn {
    background-color: #0B0F17;
    border: 1px solid #2B3445;
    border-radius: 12px;
    padding: 3px 10px;
    font-size: 12px;
    color: #C9D1D9;
}
QPushButton.ChipBtn:hover {
    border-color: #58A6FF;
    color: #79C0FF;
}
QPushButton.ChipBtn[active="true"] {
    background-color: #261E0B;
    border-color: #E3B341;
    color: #F2CC60;
    font-weight: bold;
}
QRadioButton, QCheckBox {
    spacing: 6px;
    color: #E6EDF3;
}
QCheckBox#DangerCheck {
    color: #FFA198;
}
"""


class ToastOverlay(QWidget):
    """Non-focus-stealing bottom-right Orbal status popup."""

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
        self.setFixedWidth(380)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        self._card = QFrame(self)
        self._card.setObjectName("ToastCard")
        card_layout = QVBoxLayout(self._card)
        card_layout.setContentsMargins(14, 10, 14, 10)
        card_layout.setSpacing(4)

        self._title_label = QLabel(self._card)
        self._title_label.setWordWrap(True)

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
        duration_ms: int = 2600,
    ) -> None:
        """Display toast at bottom-right without stealing active window focus."""
        if kind == "error":
            accent = "#F85149"
            title_color = "#FF7B72"
        elif kind == "info":
            accent = "#58A6FF"
            title_color = "#79C0FF"
        elif kind == "working":
            accent = "#79C0FF"
            title_color = "#A5D6FF"
        else:
            accent = "#E3B341"
            title_color = "#F2CC60"

        self._card.setStyleSheet(
            f"""
            QFrame#ToastCard {{
                background-color: rgba(11, 15, 23, 244);
                border: 1px solid #2B3445;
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
        if len(cleaned_body) > 84:
            cleaned_body = cleaned_body[:82] + "..."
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
    """Kiseki-lang control panel and live sandbox opened from the system tray."""

    config_updated = Signal()
    hotkeys_apply_requested = Signal(str, str, str)
    transform_clipboard_requested = Signal()
    undo_clipboard_requested = Signal()
    llm_sandbox_requested = Signal(str)
    llm_fetch_models_requested = Signal()
    llm_probe_working_requested = Signal()
    llm_test_connection_requested = Signal()
    llm_test_generation_requested = Signal(str)
    check_update_requested = Signal()
    hidden_to_tray = Signal()

    def __init__(
        self,
        config: KisekiConfig,
        engine: KisekiEngine,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.config = config
        self.engine = engine
        self._syncing = False
        self._sandbox_seed = 1205
        self._allow_close = False

        self.setObjectName("ControlPanelRoot")
        self.setWindowTitle("KISEKI-LANG // 轨言轨语导力终端")
        self.setWindowIcon(create_tray_icon("normal"))
        self.resize(650, 790)
        self.setMinimumSize(560, 640)
        self.setStyleSheet(_PANEL_QSS)

        self._build_ui()
        self.sync_from_config()
        self.refresh_sandbox()

    def _build_ui(self) -> None:
        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(14, 12, 14, 12)
        root_layout.setSpacing(10)

        # Header
        header = QHBoxLayout()
        title = QLabel(f"KISEKI-LANG // 轨言轨语导力终端 v{CURRENT_VERSION}", self)
        title.setObjectName("HeaderTitle")
        self._engine_badge = QLabel("", self)
        self._engine_badge.setObjectName("EngineBadge")
        self._update_btn = QPushButton("🔄 检查更新", self)
        self._update_btn.setProperty("class", "ChipBtn")
        self._update_btn.clicked.connect(self._on_check_update_clicked)
        header.addWidget(title)
        header.addStretch(1)
        header.addWidget(self._engine_badge)
        header.addWidget(self._update_btn)
        root_layout.addLayout(header)

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setStyleSheet("QScrollArea { background: transparent; }")

        body = QWidget()
        body.setStyleSheet("background: transparent;")
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(0, 0, 4, 0)
        body_layout.setSpacing(10)

        # 1. Level & scene card
        param_card = QFrame(body)
        param_card.setProperty("class", "Card")
        param_layout = QVBoxLayout(param_card)
        param_layout.setContentsMargins(12, 10, 12, 10)
        param_layout.setSpacing(8)

        p_title = QLabel("轨化浓度与场景配方", param_card)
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

        scene_lbl = QLabel("场景配方（决定定番寒暄 / 车轱辘否定 / 谜语收尾的组合）:", param_card)
        scene_lbl.setProperty("class", "Muted")
        param_layout.addWidget(scene_lbl)

        self._scene_chips_layout = QHBoxLayout()
        self._scene_chips_layout.setSpacing(6)
        self._scene_buttons: dict[str, QPushButton] = {}
        for sc_id in SCENE_ORDER:
            meta = SCENES[sc_id]
            btn = QPushButton(meta["short_name"], param_card)
            btn.setProperty("class", "ChipBtn")
            btn.setToolTip(f"{meta['name']}：{meta['description']}")
            btn.clicked.connect(lambda _=False, sid=sc_id: self._select_scene(sid))
            self._scene_buttons[sc_id] = btn
            self._scene_chips_layout.addWidget(btn)
        self._scene_chips_layout.addStretch(1)
        param_layout.addLayout(self._scene_chips_layout)

        checks_grid = QGridLayout()
        checks_grid.setSpacing(6)
        self._chk_roll_call = QCheckBox("多方报菜名（仅报原句出现的多方）", param_card)
        self._chk_jp = QCheckBox("允许日语感叹词（まさか…… / いや、）", param_card)
        self._chk_preserve = QCheckBox("保留 [表情] / URL / @提及", param_card)
        self._chk_toast = QCheckBox("触发时显示右下角提示", param_card)
        self._chk_auto_watch = QCheckBox(
            "自动监控剪贴板（高危整蛊：复制即自动轨化）", param_card
        )
        self._chk_auto_watch.setObjectName("DangerCheck")

        for chk in (
            self._chk_roll_call,
            self._chk_jp,
            self._chk_preserve,
            self._chk_toast,
            self._chk_auto_watch,
        ):
            chk.toggled.connect(self._on_checkbox_changed)

        checks_grid.addWidget(self._chk_roll_call, 0, 0)
        checks_grid.addWidget(self._chk_jp, 0, 1)
        checks_grid.addWidget(self._chk_preserve, 1, 0)
        checks_grid.addWidget(self._chk_toast, 1, 1)
        checks_grid.addWidget(self._chk_auto_watch, 2, 0, 1, 2)
        param_layout.addLayout(checks_grid)
        body_layout.addWidget(param_card)

        # 2. Hotkeys card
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
        self._hk_transform_edit = QLineEdit(hk_card)
        self._hk_cycle_edit = QLineEdit(hk_card)
        self._hk_undo_edit = QLineEdit(hk_card)

        hk_grid.addWidget(QLabel("轨化剪贴板:", hk_card), 0, 0)
        hk_grid.addWidget(self._hk_transform_edit, 0, 1)
        hk_grid.addWidget(QLabel("切换等级:", hk_card), 0, 2)
        hk_grid.addWidget(self._hk_cycle_edit, 0, 3)
        hk_grid.addWidget(QLabel("还原剪贴板:", hk_card), 1, 0)
        hk_grid.addWidget(self._hk_undo_edit, 1, 1)

        save_hk_btn = QPushButton("保存并重新注册热键", hk_card)
        save_hk_btn.clicked.connect(self._on_apply_hotkeys)
        hk_grid.addWidget(save_hk_btn, 1, 2, 1, 2)
        hk_layout.addLayout(hk_grid)

        self._hk_status_lbl = QLabel(
            "对线流程：复制人话 (Ctrl+C) → 按轨化热键 → 粘贴 (Ctrl+V) 甩回群里", hk_card
        )
        self._hk_status_lbl.setProperty("class", "Muted")
        self._hk_status_lbl.setWordWrap(True)
        hk_layout.addWidget(self._hk_status_lbl)
        body_layout.addWidget(hk_card)

        # 3. Multi-provider AI card
        llm_card = QFrame(body)
        llm_card.setProperty("class", "Card")
        llm_layout = QVBoxLayout(llm_card)
        llm_layout.setContentsMargins(12, 10, 12, 10)
        llm_layout.setSpacing(8)

        llm_title = QLabel("AI 引擎与多厂商接口（自动路由中转 / OpenAI / Claude / Gemini / Ollama）", llm_card)
        llm_title.setProperty("class", "SectionTitle")
        llm_layout.addWidget(llm_title)

        mode_row = QHBoxLayout()
        self._mode_group = QButtonGroup(self)
        self._radio_local = QRadioButton("纯规则离线", llm_card)
        self._radio_llm_fallback = QRadioButton("AI 优先（无效自动降级规则）", llm_card)
        self._radio_llm_only = QRadioButton("纯 AI（失败报错不降级）", llm_card)
        for rb in (self._radio_local, self._radio_llm_fallback, self._radio_llm_only):
            self._mode_group.addButton(rb)
            rb.toggled.connect(self._on_mode_toggled)
            mode_row.addWidget(rb)
        mode_row.addStretch(1)
        llm_layout.addLayout(mode_row)

        lang_row = QHBoxLayout()
        lang_lbl = QLabel("AI 输出语言:", llm_card)
        lang_lbl.setProperty("class", "Muted")
        lang_row.addWidget(lang_lbl)
        self._lang_group = QButtonGroup(self)
        self._radio_lang_zh = QRadioButton("🇨🇳 中文轨语（防日文漂移）", llm_card)
        self._radio_lang_ja = QRadioButton("🇯🇵 日文轨语（纯日文）", llm_card)
        for rb in (self._radio_lang_zh, self._radio_lang_ja):
            self._lang_group.addButton(rb)
            rb.toggled.connect(self._on_lang_toggled)
            lang_row.addWidget(rb)
        lang_row.addStretch(1)
        llm_layout.addLayout(lang_row)

        llm_grid = QGridLayout()
        llm_grid.setSpacing(6)

        self._preset_combo = QComboBox(llm_card)
        self._preset_combo.addItem("自定义 / 中转站", None)
        for preset in PROVIDER_PRESETS:
            self._preset_combo.addItem(preset["name"], preset)
        self._preset_combo.currentIndexChanged.connect(self._on_preset_selected)

        self._protocol_combo = QComboBox(llm_card)
        self._protocol_combo.addItem("自动路由 (推荐 · 兼容中转站)", "auto")
        self._protocol_combo.addItem("OpenAI 兼容 (/chat/completions)", "openai_compat")
        self._protocol_combo.addItem("Anthropic Claude (/messages)", "anthropic")
        self._protocol_combo.addItem("Google Gemini (:generateContent)", "gemini")
        self._protocol_combo.currentIndexChanged.connect(self._on_protocol_changed)

        self._llm_url_edit = QLineEdit(llm_card)
        self._llm_url_edit.setPlaceholderText("https://api.openai.com/v1")

        self._llm_model_combo = QComboBox(llm_card)
        self._llm_model_combo.setEditable(True)
        self._llm_model_combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        if self._llm_model_combo.lineEdit() is not None:
            self._llm_model_combo.lineEdit().setPlaceholderText("输入或点击右侧查询模型")

        self._fetch_models_btn = QPushButton("🔍 查询模型", llm_card)
        self._fetch_models_btn.clicked.connect(self._on_fetch_models)

        self._llm_key_edit = QLineEdit(llm_card)
        self._llm_key_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self._llm_key_edit.setPlaceholderText("API Key（本地 Ollama 可留空，或读环境变量）")

        self._toggle_key_btn = QPushButton("显示", llm_card)
        self._toggle_key_btn.setCheckable(True)
        self._toggle_key_btn.toggled.connect(self._on_toggle_key_visibility)

        llm_grid.addWidget(QLabel("厂商预设:", llm_card), 0, 0)
        llm_grid.addWidget(self._preset_combo, 0, 1)
        llm_grid.addWidget(QLabel("接口协议:", llm_card), 0, 2)
        llm_grid.addWidget(self._protocol_combo, 0, 3)

        llm_grid.addWidget(QLabel("Base URL:", llm_card), 1, 0)
        llm_grid.addWidget(self._llm_url_edit, 1, 1, 1, 3)

        llm_grid.addWidget(QLabel("模型 Model:", llm_card), 2, 0)
        model_box = QHBoxLayout()
        model_box.setSpacing(4)
        model_box.addWidget(self._llm_model_combo, 1)
        model_box.addWidget(self._fetch_models_btn)
        llm_grid.addLayout(model_box, 2, 1, 1, 3)

        llm_grid.addWidget(QLabel("API Key:", llm_card), 3, 0)
        key_box = QHBoxLayout()
        key_box.setSpacing(4)
        key_box.addWidget(self._llm_key_edit, 1)
        key_box.addWidget(self._toggle_key_btn)
        llm_grid.addLayout(key_box, 3, 1, 1, 3)
        llm_layout.addLayout(llm_grid)

        llm_btns = QHBoxLayout()
        llm_btns.setSpacing(6)
        self._test_conn_btn = QPushButton("🔌 连通性测试", llm_card)
        self._test_conn_btn.clicked.connect(self._on_test_conn)
        self._probe_working_btn = QPushButton("🎯 自动挑可用模型", llm_card)
        self._probe_working_btn.clicked.connect(self._on_probe_working)
        self._test_gen_btn = QPushButton("🧪 生成测试", llm_card)
        self._test_gen_btn.setObjectName("AccentBtn")
        self._test_gen_btn.clicked.connect(self._on_test_gen)
        save_llm_btn = QPushButton("💾 保存 AI 配置", llm_card)
        save_llm_btn.clicked.connect(self._on_save_llm)
        llm_btns.addWidget(self._test_conn_btn)
        llm_btns.addWidget(self._probe_working_btn)
        llm_btns.addWidget(self._test_gen_btn)
        llm_btns.addStretch(1)
        llm_btns.addWidget(save_llm_btn)
        llm_layout.addLayout(llm_btns)

        self._llm_status_lbl = QLabel(
            "提示：中转站（如潮汐宇宙 TideVerse / New-API / OpenRouter）推荐选「自动路由」，可直接粘贴官网地址或 /v1，自动过滤绘图/视频模型。",
            llm_card,
        )
        self._llm_status_lbl.setProperty("class", "Muted")
        self._llm_status_lbl.setWordWrap(True)
        llm_layout.addWidget(self._llm_status_lbl)
        body_layout.addWidget(llm_card)

        # 4. Sandbox card
        sb_card = QFrame(body)
        sb_card.setProperty("class", "Card")
        sb_layout = QVBoxLayout(sb_card)
        sb_layout.setContentsMargins(12, 10, 12, 10)
        sb_layout.setSpacing(8)

        sb_header = QHBoxLayout()
        sb_title = QLabel("实时轨化试毒沙盒", sb_card)
        sb_title.setProperty("class", "SectionTitle")
        self._sb_meta_lbl = QLabel("", sb_card)
        self._sb_meta_lbl.setProperty("class", "Muted")
        sb_header.addWidget(sb_title)
        sb_header.addStretch(1)
        sb_header.addWidget(self._sb_meta_lbl)
        sb_layout.addLayout(sb_header)

        presets_row = QHBoxLayout()
        presets_row.setSpacing(6)
        for label, sample in SANDBOX_PRESETS:
            p_btn = QPushButton(label, sb_card)
            p_btn.setProperty("class", "ChipBtn")
            p_btn.clicked.connect(lambda _=False, txt=sample: self._apply_preset(txt))
            presets_row.addWidget(p_btn)
        presets_row.addStretch(1)
        sb_layout.addLayout(presets_row)

        self._sandbox_input = QPlainTextEdit(_DEFAULT_SANDBOX_TEXT, sb_card)
        self._sandbox_input.setFixedHeight(74)
        self._sandbox_input.textChanged.connect(self.refresh_sandbox)

        self._sandbox_output = QPlainTextEdit(sb_card)
        self._sandbox_output.setReadOnly(True)
        self._sandbox_output.setFixedHeight(112)

        sb_btns = QHBoxLayout()
        reroll_btn = QPushButton("🎲 换一手牌", sb_card)
        reroll_btn.clicked.connect(self._on_reroll_sandbox)
        copy_btn = QPushButton("📋 复制结果", sb_card)
        copy_btn.clicked.connect(self._on_copy_sandbox)
        self._ai_sandbox_btn = QPushButton("✨ AI 试毒", sb_card)
        self._ai_sandbox_btn.setObjectName("AccentBtn")
        self._ai_sandbox_btn.clicked.connect(self._on_ai_sandbox)
        undo_btn = QPushButton("↩ 还原剪贴板", sb_card)
        undo_btn.clicked.connect(self.undo_clipboard_requested.emit)
        clip_btn = QPushButton("⚡ 轨化当前剪贴板", sb_card)
        clip_btn.setObjectName("PrimaryBtn")
        clip_btn.clicked.connect(self.transform_clipboard_requested.emit)

        sb_btns.addWidget(reroll_btn)
        sb_btns.addWidget(copy_btn)
        sb_btns.addWidget(self._ai_sandbox_btn)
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

    def update_engine_badge(self) -> None:
        lang_tag = "日文" if self.config.llm_output_lang == "ja" else "中文"
        if self.config.engine_mode == "llm_only":
            mode_tag = f"纯 AI·{lang_tag}"
        elif self.config.engine_mode == "llm_with_fallback":
            mode_tag = f"AI优先·{lang_tag}"
        else:
            mode_tag = "纯规则离线"
        self._engine_badge.setText(f"分词: {self.engine.backend_name} · {mode_tag}")

    def _refresh_scene_chips(self) -> None:
        for sc_id, btn in self._scene_buttons.items():
            btn.setProperty("active", "true" if sc_id == self.config.scene else "false")
            btn.style().unpolish(btn)
            btn.style().polish(btn)

    def sync_from_config(self) -> None:
        """Synchronize all widgets from self.config without triggering saves."""
        self._syncing = True
        try:
            radio = self._level_radios.get(self.config.level)
            if radio is not None:
                radio.setChecked(True)

            self._refresh_scene_chips()

            self._chk_roll_call.setChecked(self.config.enable_roll_call)
            self._chk_jp.setChecked(self.config.allow_japanese)
            self._chk_preserve.setChecked(self.config.preserve_chat_tokens)
            self._chk_toast.setChecked(self.config.show_toast)
            self._chk_auto_watch.setChecked(self.config.auto_watch_clipboard)

            self._hk_transform_edit.setText(self.config.hotkey_transform)
            self._hk_cycle_edit.setText(self.config.hotkey_cycle_level)
            self._hk_undo_edit.setText(self.config.hotkey_undo)

            if self.config.engine_mode == "llm_only":
                self._radio_llm_only.setChecked(True)
            elif self.config.engine_mode == "llm_with_fallback":
                self._radio_llm_fallback.setChecked(True)
            else:
                self._radio_local.setChecked(True)

            if self.config.llm_output_lang == "ja":
                self._radio_lang_ja.setChecked(True)
            else:
                self._radio_lang_zh.setChecked(True)

            proto_idx = self._protocol_combo.findData(self.config.llm_provider)
            if proto_idx >= 0:
                self._protocol_combo.setCurrentIndex(proto_idx)

            self._llm_url_edit.setText(self.config.llm_base_url)
            self._llm_model_combo.setEditText(self.config.llm_model)
            self._llm_key_edit.setText(self.config.llm_api_key)
            self.update_engine_badge()
        finally:
            self._syncing = False
        self.refresh_sandbox()

    def set_hotkey_status(self, ok: bool, message: str) -> None:
        color = "#E3B341" if ok else "#FF7B72"
        self._hk_status_lbl.setStyleSheet(f"color: {color}; font-size: 12px;")
        self._hk_status_lbl.setText(message)

    def set_sandbox_ai_result(self, text: str, meta: str) -> None:
        self._sandbox_output.setPlainText(text)
        self._sb_meta_lbl.setText(meta)

    def _on_check_update_clicked(self) -> None:
        self._update_btn.setEnabled(False)
        self._update_btn.setText("⏳ 检查中...")
        self.check_update_requested.emit()

    def reset_update_button(self, label: str = "🔄 检查更新") -> None:
        self._update_btn.setEnabled(True)
        self._update_btn.setText(label)

    def _commit_config(self) -> None:
        save_config(self.config)
        self.update_engine_badge()
        self.config_updated.emit()
        self.refresh_sandbox()

    def _on_level_toggled(self, level_id: str, checked: bool) -> None:
        if self._syncing or not checked:
            return
        self.config.level = level_id
        self._commit_config()

    def _select_scene(self, scene_id: str) -> None:
        if self._syncing:
            return
        self.config.scene = scene_id
        self._refresh_scene_chips()
        self._commit_config()

    def _on_checkbox_changed(self) -> None:
        if self._syncing:
            return
        self.config.enable_roll_call = self._chk_roll_call.isChecked()
        self.config.allow_japanese = self._chk_jp.isChecked()
        self.config.preserve_chat_tokens = self._chk_preserve.isChecked()
        self.config.show_toast = self._chk_toast.isChecked()
        self.config.auto_watch_clipboard = self._chk_auto_watch.isChecked()
        self._commit_config()

    def set_llm_status(self, kind: str, message: str) -> None:
        color = "#7EE787" if kind == "ok" else ("#FF7B72" if kind == "error" else "#79C0FF")
        self._llm_status_lbl.setStyleSheet(f"color: {color}; font-size: 12px;")
        self._llm_status_lbl.setText(message)

    def populate_models(self, models: list[str]) -> None:
        current = self._llm_model_combo.currentText().strip()
        self._llm_model_combo.clear()
        for m in models:
            self._llm_model_combo.addItem(m)
        if models and (not current or is_non_chat_model(current) or current not in models):
            preferred = next(
                (
                    m
                    for m in (
                        "gemini-2.5-flash",
                        "deepseek-chat",
                        "deepseek-v4.1-flash",
                        "gpt-4o-mini",
                        "claude-haiku-4-5",
                    )
                    if m in models
                ),
                models[0],
            )
            idx = self._llm_model_combo.findText(preferred)
            if idx >= 0:
                self._llm_model_combo.setCurrentIndex(idx)
            else:
                self._llm_model_combo.setEditText(preferred)
            self.config.llm_model = preferred
            save_config(self.config)
        elif current:
            idx = self._llm_model_combo.findText(current)
            if idx >= 0:
                self._llm_model_combo.setCurrentIndex(idx)
            else:
                self._llm_model_combo.setEditText(current)

    def set_llm_busy(self, busy: bool) -> None:
        self._fetch_models_btn.setEnabled(not busy)
        self._probe_working_btn.setEnabled(not busy)
        self._test_conn_btn.setEnabled(not busy)
        self._test_gen_btn.setEnabled(not busy)

    def _on_mode_toggled(self) -> None:
        if self._syncing:
            return
        if self._radio_llm_only.isChecked():
            self.config.engine_mode = "llm_only"
        elif self._radio_llm_fallback.isChecked():
            self.config.engine_mode = "llm_with_fallback"
        else:
            self.config.engine_mode = "local"
        self._commit_config()

    def _on_lang_toggled(self) -> None:
        if self._syncing:
            return
        self.config.llm_output_lang = "ja" if self._radio_lang_ja.isChecked() else "zh"
        self._commit_config()

    def _on_preset_selected(self, index: int) -> None:
        if self._syncing:
            return
        preset = self._preset_combo.itemData(index)
        if not isinstance(preset, dict):
            return
        self._syncing = True
        try:
            proto_idx = self._protocol_combo.findData(preset["protocol"])
            if proto_idx >= 0:
                self._protocol_combo.setCurrentIndex(proto_idx)
            self._llm_url_edit.setText(preset["base_url"])
            self._llm_model_combo.setEditText(preset["default_model"])
        finally:
            self._syncing = False
        self._sync_llm_inputs_to_config()
        self.set_llm_status("info", f"已切换厂商预设：{preset['name']}（请填入 API Key 后测试）")

    def _on_protocol_changed(self, _index: int) -> None:
        if self._syncing:
            return
        self._sync_llm_inputs_to_config()

    def _sync_llm_inputs_to_config(self) -> None:
        self.config.llm_provider = str(self._protocol_combo.currentData() or "auto")
        self.config.llm_output_lang = "ja" if self._radio_lang_ja.isChecked() else "zh"
        self.config.llm_base_url = self._llm_url_edit.text().strip()
        self.config.llm_model = self._llm_model_combo.currentText().strip()
        self.config.llm_api_key = self._llm_key_edit.text().strip()
        save_config(self.config)
        self.update_engine_badge()
        self.config_updated.emit()

    def _on_toggle_key_visibility(self, checked: bool) -> None:
        self._llm_key_edit.setEchoMode(
            QLineEdit.EchoMode.Normal if checked else QLineEdit.EchoMode.Password
        )
        self._toggle_key_btn.setText("隐藏" if checked else "显示")

    def _on_save_llm(self) -> None:
        self._sync_llm_inputs_to_config()
        self.set_llm_status("ok", "AI 接口配置已保存。")

    def _on_fetch_models(self) -> None:
        self._sync_llm_inputs_to_config()
        self.set_llm_busy(True)
        self.set_llm_status("info", "⏳ 正在联网查询可用模型列表...")
        self.llm_fetch_models_requested.emit()

    def _on_probe_working(self) -> None:
        self._sync_llm_inputs_to_config()
        self.set_llm_busy(True)
        self.set_llm_status("info", "⏳ 正在自动探测可用对话模型...")
        self.llm_probe_working_requested.emit()

    def _on_test_conn(self) -> None:
        self._sync_llm_inputs_to_config()
        self.set_llm_busy(True)
        self.set_llm_status("info", "⏳ 正在测试接口连通性与认证...")
        self.llm_test_connection_requested.emit()

    def _on_test_gen(self) -> None:
        self._sync_llm_inputs_to_config()
        sample = self._sandbox_input.toPlainText().strip() or _DEFAULT_SANDBOX_TEXT
        self.set_llm_busy(True)
        self.set_llm_status("info", "⏳ 正在发送轨言轨语实测生成请求...")
        self.llm_test_generation_requested.emit(sample)

    def _on_apply_hotkeys(self) -> None:
        self.hotkeys_apply_requested.emit(
            self._hk_transform_edit.text().strip(),
            self._hk_cycle_edit.text().strip(),
            self._hk_undo_edit.text().strip(),
        )

    def _apply_preset(self, text: str) -> None:
        self._sandbox_input.setPlainText(text)

    def _on_reroll_sandbox(self) -> None:
        self._sandbox_seed = random.randint(1, 999999)
        self.refresh_sandbox()

    def _on_copy_sandbox(self) -> None:
        clipboard = QGuiApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(self._sandbox_output.toPlainText())

    def _on_ai_sandbox(self) -> None:
        text = self._sandbox_input.toPlainText().strip()
        if text:
            self._sb_meta_lbl.setText("正在请求 AI 轨化...")
            self.llm_sandbox_requested.emit(text)

    def refresh_sandbox(self) -> None:
        text = self._sandbox_input.toPlainText()
        if not text.strip():
            self._sandbox_output.setPlainText("")
            self._sb_meta_lbl.setText("")
            return
        res = self.engine.transform(
            text,
            level=self.config.level,
            scene=self.config.scene,
            enable_roll_call=self.config.enable_roll_call,
            allow_japanese=self.config.allow_japanese,
            preserve_chat_tokens=self.config.preserve_chat_tokens,
            seed=self._sandbox_seed,
        )
        self._sandbox_output.setPlainText(res.transformed)
        scene_short = SCENES.get(res.scene, {}).get("short_name", res.scene)
        els = " / ".join(res.elements_used) if res.elements_used else "遮蔽"
        parties_info = f" · 报菜名:{len(res.parties)}方" if res.parties else ""
        self._sb_meta_lbl.setText(f"[{scene_short} · {els}{parties_info}]")

    def prepare_quit(self) -> None:
        """Allow the window to close permanently when exiting."""
        self._allow_close = True

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        """Hide to tray instead of quitting when user closes the window."""
        if self._allow_close:
            event.accept()
            return
        event.ignore()
        self.hide()
        self.hidden_to_tray.emit()

# SCP-2565 // 艾莉森·埃尔卡特 语义替代对线神器

基于 SCP-2565（自动提喻语义学指示）的中文 / 中英混合词汇替代工具。专为**在聊天平台（QQ / 微信 / Discord 等）把朋友的轨言轨语秒速污染成“艾莉森·埃尔卡特体”甩回去**而设计。

---

## 1. 快速启动托盘版

- **方式 A（推荐）**：直接双击项目根目录下的 `启动艾莉森托盘.bat`（后台静默启动，不留黑框）。
- **方式 B**：在终端运行：
  ```powershell
  python run_tray.py
  # 如需启动时直接弹出控制面板：
  python run_tray.py --panel
  ```

启动后，右下角系统托盘会出现 **`AE`** 收容图标，单击或双击即可打开 SCP 终端控制面板。

---

## 2. 聊天对线 3 步指南

1. 在 QQ / 微信 / Discord 里选中朋友发的抽象发言，按 **`Ctrl+C`** 复制；
2. 直接按全局热键 **`Alt+Shift+E`**（右下角会弹出不抢焦点的暗黑预览提示，剪贴板已原地替换完成）；
3. 直接按 **`Ctrl+V`** 回车发送！

> 觉得手滑替错了？按 **`Alt+Shift+Z`** 立即把剪贴板还原为刚复制的原话。

---

## 3. 默认全局热键一览

可在控制面板中随时自定义并重新注册：

| 功能 | 默认热键 | 说明 |
| --- | --- | --- |
| 污染剪贴板 | `Alt+Shift+E` | 读取剪贴板 → 语义替换 → 写回剪贴板 |
| 切换收容等级 | `Alt+Shift+C` | 在 `1级·轻微异常` / `2级·标准收容` / `3级·AE级全面失效` 间循环 |
| 还原剪贴板 | `Alt+Shift+Z` | 恢复上一次污染前的原始剪贴板内容 |

---

## 4. 三档收容失效等级

- **1级·轻微异常 (`mild`)**：主要替换人名、地名、机构名、普通名词与代词，保留动词和形容词，适合温和阴阳怪气。
- **2级·标准收容 (`standard`，默认)**：高概率替换名词、代词、形容词、数词及部分实义动词，保留助词/语气词骨架与 `[表情]` / URL / `@提及`。
- **3级·AE级全面失效 (`ae_class`)**：除了基本结构助词、连词、标点和聊天表情外全员同化。

> 控制面板里还支持**自定义宿主词**（比如直接填入朋友外号）以及“**高危整蛊模式：自动监控剪贴板**”（开启后每次 `Ctrl+C` 都会自动同化）。

---

## 5. CLI 命令行用法（保留接口）

```powershell
# 直接转换文本
python alison_cli.py "兄弟你昨晚在群里发的那段话差点把我CPU干烧了 [捂脸]"

# 指定宿主词与 AE 级失效
python alison_cli.py -t "艾莉森埃卡尔特" -l ae_class "你怎么又在发癫"

# 固定随机种子 / 覆盖浓度
python alison_cli.py -l standard -r 0.8 --seed 42 -f chat.txt

# 管道输入
echo 今天天气不错 | python alison_cli.py

# 原地污染当前 Windows 剪贴板
python alison_cli.py --clip
```

---

## 6. 浏览器扩展预留对接说明

核心语义替换逻辑已完全解耦在 `alison_core/` 中（无任何 GUI 依赖）：

- **`alison_core/presets.py`**：定义了 `LEVELS`（`mild` / `standard` / `ae_class` 及其 `default_intensity`、`max_consecutive`）、中文骨架词表 `SKELETON_WORDS`、`AE_STRICT_KEEP_WORDS` 与 `ENGLISH_STOPWORDS`。
- **`alison_core/config.py`**：定义了共享配置结构 `AppConfig`（`target`、`level`、`intensity`、`progressive`、`sticky_infection`、`preserve_chat_tokens`、`avoid_excessive_repeat`），与 `config.json` 一一对应。
- **`alison_core/engine.py`**：实现了受保护片段切分（URL / `@提及` / `[表情]` / Emoji / 已有宿主词）、词性加权、渐进感染、概念一致性同化、短句保底替换及防连续堆叠规则。

后续制作 Chrome / Edge 扩展时，既可以直接将 `presets.py` 与 `engine.py` 的规则移植为 TypeScript/JS 内容脚本，也可以通过本地轻量 HTTP / Native Messaging 服务直接调用 `alison_core.AlisonEngine`。

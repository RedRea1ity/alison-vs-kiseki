# Alison vs Kiseki // 艾莉森·埃尔卡特 × 轨言轨语 双主线对线神器

> **PC（Windows 托盘 + 全局热键 + CLI）+ Android（选中文字菜单 + 下拉快捷磁贴 + 系统分享 + 暗黑终端）双端双主线项目。**

本项目采用**双主线（Dual-Track）**维护与发布，两条主线拥有独立的 Release 标签与内置检查更新通道：

| 主线 | 分支 | Release 标签规范 | 核心玩法 |
| --- | --- | --- | --- |
| **艾莉森·埃尔卡特主线** | `alison` | `alison-vX.Y.Z` | SCP-2565 自动提喻语义替代（一键把朋友的话同化成宿主词，PC 默认热键 `Alt+Shift+E`） |
| **轨言轨语主线** | `kiseki` | `kiseki-vX.Y.Z` | 基于 [Vincent-the-gamer/skills (`kiseki-lang`, Apache-2.0)](https://github.com/Vincent-the-gamer/skills) 的轨迹谜语人改写（遮蔽 / 报菜名 / 定番台词 / 车轱辘否定 / 谜语收尾，PC 默认热键 `Alt+Shift+K`） |

`main` 分支汇总双主线的全部源码（Windows + Android + 共享离线中文分词引擎）。

---

## 下载成品（免 Python 环境，开箱即用）

请前往本仓库的 **[Releases 页面](https://github.com/RedRea1ity/alison-vs-kiseki/releases)** 按主线下载：

- **艾莉森主线 (`alison-v*`)**：下载 `alison-eckhart-v*.apk`（Android 7.0+）
- **轨言轨语主线 (`kiseki-v*`)**：下载 `kiseki-lang-v*.apk`（Android 7.0+）与 `kiseki-lang-windows-v*.exe`（Windows 64 位单文件免安装）

自 **v1.1.1（1.1-hotfix）** 起，Android 双端与 PC 轨言轨语控制面板均内置 **`🔄 检查更新`** 按钮，各自只追踪对应主线的最新 Release，支持一键跳转下载覆盖安装。

---

## 一、手机端 4 种对线玩法（Android 7.0+）

两款 APK 体积均仅约 230–260 KB，内置 25,000+ 词条离线中文分词与词性引擎：

1. **下拉通知栏快捷磁贴（QQ / 微信最顺手）**：在系统控制中心添加 **「艾莉森污染」** 或 **「轨化剪贴板」** 磁贴，复制聊天内容后下拉点一下即原地改写剪贴板。
2. **选中文字浮动菜单 (`PROCESS_TEXT`)**：长按选中聊天内容或输入框文字 → 点 **「艾莉森同化」** / **「轨言轨语」**（输入框中可原地替换，只读消息自动写入剪贴板）。
3. **系统分享菜单 (`ACTION_SEND`)**：选中消息点「分享」→ 选对应应用，自动改写并复制。
4. **独立暗黑控制面板**：实时试毒沙盒、一键转换/还原剪贴板、v1.1.1 内置检查更新按钮（轨言轨语版支持可选 OpenAI 兼容接口，失败自动回退本地）。

---

## 二、Windows PC 端快速上手

### 轨言轨语终端（根目录）
- **免安装 EXE**：直接双击 Release 里的 `kiseki-lang-windows-v*.exe`（首次启动弹出面板，关闭后驻留右下角托盘）。
- **源码运行**：
  ```powershell
  pip install -r requirements.txt
  python run_tray.py --panel
  # 或双击 启动轨言轨语托盘.bat
  ```
- **默认热键**（与艾莉森完全错开，支持双开同台）：
  - `Alt+Shift+K` 轨化剪贴板 · `Alt+Shift+L` 切换轨度等级 · `Alt+Shift+R` 还原剪贴板
- **CLI 用法**：
  ```powershell
  python kiseki_cli.py --meta "让产品部和工程部下周把方案定下来。"
  python kiseki_cli.py --clip
  ```

### 艾莉森·埃尔卡特终端（`alison_pc/`）
- **源码运行**：
  ```powershell
  cd alison_pc
  python run_tray.py --panel
  ```
- **默认热键**：`Alt+Shift+E` 污染剪贴板 · `Alt+Shift+C` 切换收容等级 · `Alt+Shift+Z` 还原剪贴板

---

## 三、本地自行编译打包

```powershell
# 运行 Python 单元测试
pytest -v

# 打包 Windows 单文件 EXE（需 PyInstaller + Pillow）
python scripts/build_icon.py
python build_exe.py

# 编译并签名两款 Android APK（需 JDK 17 + Android SDK Build-Tools）
python android/build_apks.py
```

---

## 致谢与许可

- 轨言轨语规则与场景配方致谢 [Vincent-the-gamer/skills](https://github.com/Vincent-the-gamer/skills) 中的 `kiseki-lang`（Apache License 2.0）。
- SCP-2565 概念设定源自 SCP 基金会社区条目 *SCP-2565: Alison Eckhart*（CC BY-SA 3.0）。

# [收容失效档案] ALISON vs KISEKI // 艾莉森·埃尔卡特 × 轨言轨语 双主线对线终端

> **项目编号**：SCP-2565-CN-KISEKI  
> **项目等级**：~~Euclid~~ **Keter**（原因：两位异常对象已从 PC 端蔓延至 Android 端，并在群聊台面下爆发全面语义内战）  
> **特殊收容措施**：**没有那个必要。**既然台面上的诸位都已经把 `Ctrl+C` 和 `Ctrl+V` 按出了火星子，与其试图收容艾莉森·埃尔卡特，不如直接把这份艾莉森·埃尔卡特和那套“术式”一并公开——毕竟，**看来演员们都到齐了呢。**

---

## 0. 事件概要（请按精神抗性谨慎阅读）

起初，这只是一次普通的群聊对线。  
直到某位不愿透露姓名的**那个人**，在台面下同时启动了两组截然相反的认知危害模因：

- **一边是基金会收容档案里的自动提喻语义学异常**——它会不动声色地把你朋友发来的每一句正常人话，逐步同化成艾莉森·埃尔卡特的艾莉森·埃尔卡特，甚至连你朋友昨晚在艾莉森·埃尔卡特里发的那段艾莉森·埃尔卡特都难逃艾莉森·埃尔卡特；
- **另一边是源自某开源仓库的“轨言轨语”谜语人术式**——关于“把话说清楚”这件事，不，准确说，是关于把已经清楚的事说成还没看清的样子，把已经知道的人说成还不能直呼其名的那个人。

**Windows 托盘、Android 快捷磁贴、QQ、微信、Discord**——台面上写得出名字的战场，也就这些了。  
至于为什么两个不相关的异常会凑到同一个 GitHub 仓库里互相伤害？……呵，**真相，就在台面下。**

---

## 1. 双主线架构（Dual-Track 收容与发布）

本仓库采用**双主线并行维护**，两条主线各自拥有独立的分支、GitHub Release 标签前缀与 App 内置更新通道（互不串台，但允许在群里双开同台互殴）：

| 主线 | 分支 | Release 标签 | 异常性质 / 症状描述 |
| --- | --- | --- | --- |
| **艾莉森·埃尔卡特主线** | `alison` | `alison-vX.Y.Z` | 基于 SCP-2565 的中文 / 中英混合词性同化引擎。从 1 级温和试探到 3 级 AE 级全面艾莉森·埃尔卡特，保留骨架助词、`[表情]`、URL 与 `@提及`，把朋友的艾莉森·埃尔卡特精准替换成任意自定义艾莉森·埃尔卡特（支持直接填入朋友外号）。 |
| **轨言轨语主线** | `kiseki` | `kiseki-vX.Y.Z` | 基于 `kiseki-lang` 规则引擎（离线 25,000+ 词库 + 可选 OpenAI 兼容大模型回退）。自动识别寒暄 / 对峙 / 闲聊 / 正事 / 敷衍 5 大场景，遮蔽实体、多方自动报菜名、一手牌轮着出绝不复读。 |

> `main` 分支归档双主线完整源码（Windows PC 端 + Android 端 + 共享离线中文分词引擎）。

---

## 2. 成品下载（免 Python 环境，收容物即开即用）

> *“原来如此……连 Python 环境都没有，就想踏入这片战场吗？交给我吧。”*

请直接前往 **[GitHub Releases 页面](https://github.com/RedRea1ity/alison-vs-kiseki/releases)** 按需领取对应主线的成品：

- **艾莉森·埃尔卡特主线 (`alison-v*`)**
  - Android 手机端：`alison-eckhart-v*.apk`（约 257 KB，Android 7.0+，离线内置词库）
- **轨言轨语主线 (`kiseki-v*`)**
  - Android 手机端：`kiseki-lang-v*.apk`（约 233 KB，Android 7.0+，提妲像素图标，离线内置词库 + 可选 AI 接口）
  - Windows PC 端：`kiseki-lang-windows-v*.exe`（64 位单文件免安装，双击即用）

> **关于 v1.3.1（轨言轨语主线 · 自动路由中转站 & 智能挑模优化）**：  
> - **新增「自动路由 (`auto`)」默认协议 + 潮汐宇宙 (TideVerse) / New-API / One-API 预设**：专为带自动路由的聚合中转站设计，自动识别并清洗误粘贴的网页路径（如 `/pricing`、`/docs`、`/console`），并在 OpenAI `/v1/chat/completions`、Anthropic `/v1/messages`、Gemini `:generateContent` 与 `/v1/responses` 之间智能路由；遇到 `smartrouter 超出此 Key 价格上限`、`模型已下线` 或超时会立即熔断并给出精准中文排查提示，不再 3 倍超时空转。  
> - **新增「🎯 自动挑可用模型」**：自动按低价稳健优先级探测 `/v1/models` 中的候选模型，遇到当前 Key 价格上限/下线模型自动跳过，一步锁定可正常生成的对话模型；同时自动过滤图像/视频/嵌入模型，并在中转站 `/v1beta` 仅返回绘图模型时自动回退拉取 `/v1/models` 或 `/api/pricing`；Android 端新增模型快速搜索框。  
> - **三种生成模式随时切换**：`纯规则离线` / `AI 优先（无效自动降级规则）` / `纯 AI（失败直接报错不降级）`。  
> - **一键诊断与选模四件套**：支持**联网查询 API 可用模型列表**（`🔍 查询模型`）、**接口连通性与认证测试**（`🔌 连通测试`）、**自动探测可用模型**（`🎯 自动挑可用模型`）以及**实测生成与路由/延迟统计**（`🧪 生成测试`）。  
> - **双主线内置检查更新**：顶部 **`🔄 检查更新`** 各自独立追踪 `alison-v*` / `kiseki-v*` 主线 Release，一键跳转下载覆盖安装——*一切都按计划进行。*

---

## 3. 移动端 4 种对线手法（Android 7.0+）

> *研究员笔记：经 Site-██ 实测，在 QQ / 微信里使用以下第 1 或第 2 种方式，可在 1.5 秒内把朋友的艾莉森·埃尔卡特原封不动地糊回艾莉森·埃尔卡特脸上。*

1. **下拉通知栏快捷磁贴（最推荐）**：
   - 下拉手机控制中心 → 点编辑添加 **「艾莉森污染」** 或 **「轨化剪贴板」** 磁贴；
   - 复制朋友发的话 → 下拉点一下磁贴 → 自动弹出预览提示并写回剪贴板 → 粘贴发送！
2. **选中文字浮动菜单 (`PROCESS_TEXT`)**：
   - 在聊天输入框或消息里长按选中文字 → 点系统菜单里的 **「艾莉森同化」** / **「轨言轨语」**；
   - 在输入框里支持**原地直接替换**，只读消息则自动写入剪贴板。
3. **系统分享菜单 (`ACTION_SEND`)**：
   - 选中消息点「分享」→ 选对应应用，瞬间完成同化 / 轨化并复制。
4. **独立暗黑终端界面**：
   - 艾莉森端：SCP 暗绿收容面板，支持自定义宿主词、3 档收容等级、浓度滑块、渐进 / 同词必传染开关与试毒沙盒；
   - 轨言轨语端：导力暗金面板，支持 3 档轨度、6 种场景配方、报菜名 / 日语感叹词开关、5 个预设例句，以及可选 OpenAI 兼容接口（没填 Key 或超时自动无缝退回本地离线引擎）。

---

## 4. PC 端用法（Windows 托盘双开对线）

> *注意：两款工具的默认全局热键已刻意错开，可同时在右下角托盘双开运行，互不冲突。*

### 轨言轨语终端（仓库根目录）
- **免安装 EXE**：直接双击 Release 里的 `kiseki-lang-windows-v*.exe`（首次启动弹出面板，点关闭收进托盘；传 `--tray` 可静默启动）。
- **源码运行**：
  ```powershell
  pip install -r requirements.txt
  python run_tray.py --panel
  # 或直接双击 启动轨言轨语托盘.bat
  ```
- **全局热键**：`Alt+Shift+K` 轨化剪贴板 · `Alt+Shift+L` 切换轨度 · `Alt+Shift+R` 还原剪贴板
- **命令行（CLI）**：
  ```powershell
  python kiseki_cli.py --meta "让产品部和工程部下周把方案定下来。"
  python kiseki_cli.py --clip
  ```

### 艾莉森·埃尔卡特终端（`alison_pc/`）
- **源码运行**：
  ```powershell
  cd alison_pc
  pip install -r requirements.txt
  python run_tray.py --panel
  # 或直接双击 alison_pc/启动艾莉森托盘.bat
  ```
- **全局热键**：`Alt+Shift+E` 污染剪贴板 · `Alt+Shift+C` 切换收容等级 · `Alt+Shift+Z` 还原剪贴板

---

## 5. 本地自行编译与测试

```powershell
# 运行 Python 单元测试
pytest -v

# 打包轨言轨语 Windows 单文件 EXE（需 PyInstaller + Pillow）
python scripts/build_icon.py
python build_exe.py

# 编译并签名两款 Android APK（需 JDK 17 + Android SDK Build-Tools）
python android/build_apks.py
```

---

## 6. 开源致谢与引用声明（严肃正经版）

本项目能顺利诞生并成功让群聊陷入混乱，特别致谢以下开源项目与创作社区：

- **轨言轨语（`kiseki-lang`）规则与场景配方**：引用并改编自开源 Agent Skills 仓库 **[Vincent-the-gamer/skills](https://github.com/Vincent-the-gamer/skills)** 中的 [`skills/kiseki-lang`](https://github.com/Vincent-the-gamer/skills/tree/main/skills/kiseki-lang)（采用 **Apache License 2.0** 协议；Agent 技能安装命令：`npx skills@latest add Vincent-the-gamer/skills`）。
- **SCP-2565 概念设定**：源自 SCP 基金会社区条目 *SCP-2565: Alison Eckhart*（采用 **CC BY-SA 3.0** 协议）。
- **中文分词**：PC 端使用 [`jieba`](https://github.com/fxsjy/jieba)（MIT），Android 端基于其词表裁剪离线轻量词典实现纯 Java 分词。

---

> *【附录 2565-K】访谈记录摘录*  
> **研究员**：你到底想把这份艾莉森·埃尔卡特改成什么样？  
> **对象**：……原来如此。艾莉森·埃尔卡特也好，那件事也罢，台面上不过是两套工具；至于台面下你的艾莉森·埃尔卡特能不能顶住今晚的群聊——**现在还不是说的时候。**

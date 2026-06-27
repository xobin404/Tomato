# 🍅 TomatoClock · 番茄钟（Windows 11 专属版）

一款自用、深度为 Windows 11 优化的番茄钟桌面应用。**只支持 Win10/11**，不
考虑 Linux/macOS 兼容（因此大胆用 Win32 API 实现磨砂玻璃、置顶、点击穿透等
原生效果）。

> **核心特性**：
> - ⏱ 可自定义专注 / 短休 / 长休时长，自动长休
> - 🌧 4 段内置白噪音（雨 / 海 / 咖啡 / 篝火），可与计时同步
> - 📊 今日 / 本周专注时长统计 + 最近 7 天柱状图（SQLite 持久化）
> - 🎵 一键静默启动外部音乐软件（路径可配置）
> - 🪟 **Win11 磨砂玻璃悬浮窗**（Mica/Acrylic 自动降级，Always-on-Top、可拖动、双击穿透、右键关闭）
> - 📦 一键 `python build.py` 打包成 `dist\TomatoClock\TomatoClock.exe`，**无需 Python 环境直接运行**

---

## 1. 项目结构

```
tomato_clock/
├── main.py                    # 入口：初始化 DPI / DB / 音频
├── build.py                   # 一键 PyInstaller 打包脚本
├── requirements.txt           # 运行时依赖
├── README.md
│
├── app/
│   ├── __init__.py
│   ├── core/                  # 纯逻辑层（无 UI 依赖）
│   │   ├── paths.py           # 资源/数据目录（兼容 PyInstaller 冻结）
│   │   ├── settings.py        # JSON 配置读写
│   │   ├── database.py        # SQLite 持久化
│   │   ├── timer.py           # 番茄钟状态机引擎
│   │   └── sound.py           # 白噪音 + 提示音（pygame）
│   └── ui/                    # 界面层
│       ├── theme.py           # 颜色 / 字体
│       ├── main_window.py     # customtkinter 主窗口 + Tab
│       └── floating_window.py # Win11 磨砂玻璃悬浮窗（ctypes + dwmapi）
│
├── assets/
│   ├── icon.ico               # 多尺寸应用图标（16~256）
│   └── sounds/
│       ├── ambient/           # 白噪音 4 首（rain/ocean/cafe/fire.wav）
│       └── alerts/            # 提示音 chime.wav
│
├── data/                      # 用户数据（首次启动自动创建）
│   ├── settings.json          # 程序配置
│   └── tomato.db              # SQLite
│
└── scripts/                   # 工具脚本
    ├── generate_ambient.py    # 一键生成合成白噪音
    ├── generate_alert.py      # 一键生成合成提示音
    ├── generate_icon.py       # 一键生成图标
    └── fetch_sounds.py        # 生成下载清单 README
```

---

## 2. 快速开始（开发模式）

```powershell
# 1) 创建虚拟环境（推荐）
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 2) 安装依赖
pip install -r requirements.txt

# 3) （首次）生成内置合成白噪音 + 提示音（自动调用，缺哪个补哪个）
python scripts\generate_ambient.py
python scripts\generate_alert.py

# 4) 启动
python main.py
```

打开后默认进入主界面。点击 **开始** 即进入 25 分钟专注。

---

## 3. 白噪音：如何替换为真实音频

> 程序首次启动时会自动调用 `scripts/generate_ambient.py` 在
> `assets/sounds/ambient/` 下生成 4 段合成音（各 8 秒、循环播放）。
> 如果你嫌合成音“机器味”重，想换成真实环境音，按下面三步：

### 3.1 推荐下载源（CC0 / 免费商用）

| 类型   | 推荐站点                                                                                  |
| ------ | ----------------------------------------------------------------------------------------- |
| 雨声   | [Freesound](https://freesound.org/search/?q=rain+ambient) · [Pixabay](https://pixabay.com/sound-effects/search/rain/) |
| 海浪   | [Freesound](https://freesound.org/search/?q=ocean+waves) · [Pixabay](https://pixabay.com/sound-effects/search/ocean%20waves/) |
| 咖啡馆 | [Freesound](https://freesound.org/search/?q=cafe+ambience) · [Pixabay](https://pixabay.com/sound-effects/search/cafe%20ambience/) |
| 篝火   | [Freesound](https://freesound.org/search/?q=fireplace+crackling) · [Pixabay](https://pixabay.com/sound-effects/search/fire%20crackle/) |

> 嫌每次手动找麻烦？先跑 `python scripts\fetch_sounds.py`，
> 程序会在 `assets/sounds/ambient/README.md` 里生成一份现成下载清单。

### 3.2 文件命名规范（重要！）

把下载好的 `.wav` / `.ogg` 文件放到 `assets/sounds/ambient/` 目录下，**必须**
使用以下文件名（程序通过文件名识别）：

```
assets/sounds/ambient/
├── rain.wav    # 雨声
├── ocean.wav   # 海浪
├── cafe.wav    # 咖啡馆
└── fire.wav    # 篝火
```

> 优先级：真实音频 > 合成音频。**只要文件名匹配，程序会用真实音频，忽略合成音。**

### 3.3 推荐音频规格

| 项目       | 推荐                                |
| ---------- | ----------------------------------- |
| 格式       | `.wav`（兼容性最好，`.ogg` 也可）   |
| 时长       | ≥ 10 秒（程序用 `loops=-1` 循环）   |
| 采样率     | 22050 Hz 或 44100 Hz                |
| 位深       | 16-bit                              |
| 声道       | 单声道 / 立体声皆可                 |
| 大小       | 建议每首 < 5 MB                     |

> **太长会浪费内存**（pygame 会把整个文件读进内存）。如果源文件很大，
> 推荐用 ffmpeg 压一下：
> ```bash
> ffmpeg -i input.wav -ac 1 -ar 22050 -b:a 96k rain.wav
> ```

### 3.4 提示音

`assets/sounds/alerts/chime.wav` 同样可替换为任意短提示音（建议 < 2 秒）。

---

## 4. 使用说明

### 4.1 顶部状态
- 左：当前阶段（**专注中 / 短休 / 长休**）
- 右：累计完成番茄数 🍅

### 4.2 中部计时区
- 大号倒计时（`MM:SS`）
- 进度条颜色随阶段变化（专注=番茄红 / 短休=绿 / 长休=蓝）

### 4.3 控制按钮
| 按钮   | 功能                                                       |
| ------ | ---------------------------------------------------------- |
| 开始   | IDLE 状态启动；PAUSED 状态恢复                              |
| 暂停   | RUNNING → PAUSED（累加的专注时长会保留）                    |
| 重置   | 放弃当前阶段，记录到 DB（标 completed=0）                  |
| 跳过   | 立刻进入下一阶段（不计入完成）                             |

### 4.4 白噪音 Tab
- 4 个内置曲目按钮（哪个在播哪个高亮）
- **音量滑块**实时控制
- **🎵 打开音乐**按钮：通过 `os.startfile()` 静默启动用户配置的外部音乐软件

> **配置外部音乐路径**：在 *设置* tab 点 “保存设置” 后，路径会持久化到
> `data/settings.json` 的 `music_app_path` 字段。或者直接编辑该 JSON：
> ```json
> { "music_app_path": "C:\\Program Files\\Spotify\\Spotify.exe" }
> ```

### 4.5 统计 Tab
- 4 张卡片：今日/本周专注总时长、番茄数
- 最近 7 天柱状图（按日聚合）
- 点 **刷新** 重新计算

### 4.6 设置 Tab
- 专注 / 短休 / 长休 时长（±1 微调按钮）
- 长休间隔（每完成 N 个番茄 → 长休）
- 专注结束 / 休息结束 自动开始
- **悬浮窗开关**（推荐配合 Win11 22H2+ 使用以获得 Mica 效果）

---

## 5. 悬浮窗详解

> 这是本程序最有意思的部分，**专属于 Windows 11**。

### 5.1 开启方式
1. 顶部 *设置* Tab → 勾选 **开启悬浮窗**
2. 主窗口右上角会自动弹出一个小窗

### 5.2 视觉效果
程序按下列顺序尝试启用磨砂背景（谁先生效用谁）：

1. **Win11 22H2+**：`DWMWA_SYSTEMBACKDROP_TYPE = DWMSBT_TRANSIENTWINDOW`（**Acrylic**）
2. **Win11 21H2+**：`DWMWA_SYSTEMBACKDROP_TYPE = DWMSBT_MAINWINDOW`（**Mica**）
3. **Win10 1903+**：`SetWindowCompositionAttribute(ACCENT_ENABLE_ACRYLICBLURBEHIND)`（**Win10 Acrylic**）
4. **Win10 以下 / 失败**：纯色半透明深色背景

> 控制台会输出 `[floating] hwnd=0x...  backdrop=acrylic` 这种日志，
> 打开方式：`python main.py` 即可看到。

### 5.3 交互
| 操作                | 效果                                             |
| ------------------- | ------------------------------------------------ |
| **左键拖动**        | 移动小窗位置（无边框窗口专用）                   |
| **左键双击**        | 切换“点击穿透”——鼠标可以穿过小窗操作下层窗口     |
| **右键**            | 弹出菜单：回到番茄钟 / 关闭悬浮窗               |
| **番茄完成时**      | 整个小窗红色闪烁 600ms                          |

### 5.4 Always-on-Top
小窗同时设置了：
- Tk 层面：`self.attributes("-topmost", True)`
- Win32 层面：`HWND_TOPMOST` + `WS_EX_TOOLWINDOW`（不在任务栏显示）

即使切到桌面 / 全屏应用，悬浮窗依然可见。

---

## 6. 打包成 .exe（无需 Python 环境即可运行）

### 6.1 一次性准备
```powershell
pip install -r requirements.txt
pip install pyinstaller
```

### 6.2 打包
```powershell
# 默认 --onedir（推荐：启动快、调试方便）
python build.py

# 先清理再打包
python build.py --clean

# 想要单文件版（拷一个 exe 就能用，但启动慢 2~3 秒）
python build.py --onefile
```

### 6.3 输出位置
```
dist\
└── TomatoClock\
    ├── TomatoClock.exe         # ← 双击这个
    ├── _internal\...           # PyInstaller 解压的依赖
    └── assets\                 # 白噪音、提示音、图标
```

> **整个 `dist\TomatoClock\` 目录一起拷给用户**，双击 `TomatoClock.exe` 即用。
> 用户机器 **不需要** 装 Python。

### 6.4 打包技巧
- 默认是 `--windowed`（无黑色控制台窗口），如需调试可改 `build.py` 里的
  `"--windowed"` 为 `"--console"`，会弹出控制台看 print。
- 自定义图标：把你的 `myicon.ico` 放到 `assets/icon.ico`，重新打包即可。
- 数据不会丢：用户的 `data/` 目录在 exe 同级，第一次启动自动创建。
- 杀毒软件误报：PyInstaller 出的 exe 经常被 360 / 火绒误报，加白名单即可。

---

## 7. 数据 & 隐私

- 所有数据**仅存本地** `data/tomato.db`（SQLite）和 `data/settings.json`。
- **不会联网**，不收集任何遥测。
- 删除 `data/` 即可完全重置。

---

## 8. 常见问题

**Q1：开启悬浮窗后看不到磨砂效果？**
A：必须 Win11 22H2+ 才能用 Mica/Acrylic。Win10 只能退到模糊但仍可见。
    升级系统或在 *设置* → *个性化* → *颜色* 中打开“透明效果”。

**Q2：双击 exe 后一闪而过？**
A：控制台窗口模式下能看错误；或在命令行里 `dist\TomatoClock\TomatoClock.exe`
    直接跑。常见原因：缺 VC++ 运行库、缺 `assets/`（被打包到 `_internal` 下，
    重新 `python build.py` 即可）。

**Q3：白噪音没声音？**
A：
- 检查系统音量；
- *白噪音* tab 里的滑块是否 > 0；
- `assets/sounds/ambient/*.wav` 是否存在；
- 把 `app\sound.py` 里 `mixer.init` 改 `mixer.init(44100, -16, 2, 512)`
  （更小的 buffer 减少延迟）。

**Q4：外部音乐按钮点了没反应？**
A：先去 *设置* tab 点 “保存设置” 一次，之后就会记住路径；
    或者把 `music_app_path` 字段填到 `data/settings.json` 里。
    注意路径里要双反斜杠或用 `/`。

**Q5：想加新的白噪音类别？**
A：编辑 `app\core\sound.py` 里的 `AMBIENT_TRACKS` 字典，加一个条目，
    并把对应 wav 放到 `assets/sounds/ambient/`。

---

## 9. 依赖一览

```
customtkinter >= 5.2.2    # 现代圆角 UI
pygame       >= 2.5.0     # 音频播放（白噪音 + 提示音）
# winsound（系统自带）     # 兜底提示音
# ctypes  （系统自带）     # Win32 API：DWM 磨砂、置顶、点击穿透
# sqlite3  （系统自带）    # 数据持久化
```

打包时只需要 `pyinstaller` 即可。

---

## 10. License

自用项目，**仅供学习与个人使用**。
第三方音频请遵守各自来源的 CC0 / 署名协议。

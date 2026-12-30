# FGO 自动化强化脚本（Windows + MuMu 模拟器）

一套面向 **FGO 国服（B 服）** 的桌面端自动化脚本，通过 ADB 对 MuMu 模拟器进行**截图识别 + 模拟点击**，完成重复性的从者技能强化与概念礼装强化。不读写游戏内存、不修改游戏文件，本质上只是"用程序代替手指点击"。

> ⚠️ **使用前必读**
> - 本工具仅用于学习与技术交流。任何自动化点击都可能违反游戏用户协议并带来封号风险，请自行评估、自担风险。
> - 只支持 **1920×1080 分辨率** 的模拟器画面（当前基于 MuMu 12 标定），其它分辨率 / 其它模拟器需重新标定坐标。
> - 游戏版本更新可能改变 UI 布局，更新后请先用 `--dry-run` 验证，再决定是否重校坐标。
> - 脚本运行期间**不要手动操作模拟器**，也**不要同时开其它会点击同一模拟器的自动化工具**（如 BBchannel）；日志和实际状态一旦错位脚本无法感知。

---

## 目录

- [功能一览](#功能一览)
- [环境要求](#环境要求)
- [快速开始](#快速开始)
- [运行方式与命令行参数](#运行方式与命令行参数)
- [配置项与环境变量](#配置项与环境变量)
- [工作状态与文件说明](#工作状态与文件说明)
- [项目结构](#项目结构)
- [文档索引](#文档索引)
- [常见问题速查](#常见问题速查)
- [版本与实测记录](#版本与实测记录)
- [License](#license)

---

## 功能一览

| 脚本 | 用途 | 入口 | 风险等级 |
| --- | --- | --- | --- |
| `fgo_skill_max.py` | **从者追加技能 / 普通技能强化到 Lv.8**：默认只跑追加技能，只处理 ★1–★3 从者，按实际等级检查，追加槽未开放时按 1→5 用从者币开放（每槽 120） | `run.cmd` | 高（消耗技能素材、QP、从者币，不可撤销） |
| `fgo_ce_max.py` | **★3 概念礼装同名互喂（v3）**：按「持有数」降序找同名礼装组，把未锁定、未装备的同名副本全部当作素材喂给同名里等级最高的那张，喂到没素材 / 4 轮 / 持有数 ≤ 4 或 QP 不足停止 | `run_ce.cmd` | 中（会消耗未锁定的重复礼装） |

两个脚本互相独立，各自有日志与运行参数。**建议先跑 `fgo_ce_max.py`**（逻辑更保守）；`fgo_skill_max.py` 务必先 `--dry-run`。

---

## 环境要求

| 项目 | 要求 |
| --- | --- |
| 操作系统 | Windows 10 / 11 |
| Python | 3.10 及以上（64 位，官方安装包，确保 `python` 在 PATH） |
| 模拟器 | MuMu Player 12，Android 画面分辨率设为 **1920×1080**（横屏） |
| 游戏 | FGO 国服（B 服，包名 `com.bilibili.fatego`），已登录且处于可操作界面 |
| ADB | 模拟器自带的 `adb.exe`（MuMu 默认在 `MuMuPlayer\nx_main\adb.exe` 或 `shell\adb.exe`） |
| Python 依赖 | 见 `requirements.txt`：`opencv-python-headless`、`numpy`、`Pillow`、`rapidocr-onnxruntime` |

> 脚本自带 RapidOCR（ONNX 离线版），首次运行不需要联网，也不需要另外安装 Tesseract。

---

## 快速开始

### 1. 安装依赖

```powershell
cd "你的项目目录"
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -U pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

也可以直接双击 `setup.cmd`（自动创建 `.venv` 并安装 `requirements.txt`）。

### 2. 准备模拟器

1. MuMu 模拟器设置里把分辨率设为 **1920×1080**、DPI 默认，横屏。
2. 启动游戏并登录，确保画面可点击（处于终端 / 主界面等可操作状态，不要停在弹窗、加载中、公告）。
3. 确认 ADB 可用：

```powershell
adb devices
# 应能看到类似 127.0.0.1:16384    device  的一行
```

不知道 `adb.exe` 在哪时，可设置环境变量 `FGO_ADB` 指向它（见下文）。

### 3. 试运行（不产生任何游戏操作）

```powershell
# 概念礼装脚本：只统计第一个候选的同名持有数，不强化
.\run_ce.cmd --dry-run

# 技能脚本：只导航和读取，不点强化/解放/决定
.\run.cmd --dry-run --limit 5
```

看控制台输出与 `logs\` 下最新日志，确认识别到的名称、等级、持有数、QP、素材需求与实际画面一致，再正式运行。

### 4. 正式运行

```powershell
.\run_ce.cmd     # 概念礼装同名互喂，直到排序最前的 ★3 礼装持有数 ≤ 4
.\run.cmd        # 从者追加技能升到 Lv.8（默认只跑追加技能）
```

无参数运行时，`run.cmd` / `run_ce.cmd` 结束后会 `pause` 等待按键；带参数运行不暂停。

---

## 运行方式与命令行参数

### `run.cmd` → `fgo_skill_max.py`

| 参数 | 默认 | 说明 |
| --- | --- | --- |
| 无参数 | — | 默认只跑追加技能，处理全部从者 |
| `--dry-run` | 关 | 只导航、读取，不点「强化 / 解放 / 决定」 |
| `--limit N` | `0` | 每个阶段最多处理 N 名从者（0 = 全部） |
| `--append-only` | 默认行为 | 只跑追加技能 |
| `--normal-only` | 关 | 只跑普通技能 |
| `--with-normal` | 关 | 先普通技能，再追加技能（都跑） |

示例：

```powershell
.\run.cmd --dry-run --limit 5
.\run.cmd --limit 1
.\run.cmd --normal-only --limit 3
```

### `run_ce.cmd` → `fgo_ce_max.py`

| 参数 | 默认 | 说明 |
| --- | --- | --- |
| `--dry-run` | 关 | 只进入列表、找第一个候选并数同名持有数，打印后退出；不点击强化 |
| `--limit N` | `0` | 最多处理 N 种礼装后停止（0 = 不限） |
| `--max-pages N` | `60` | 找候选时扫描对象列表的最大页数 |

示例：

```powershell
.\run_ce.cmd --dry-run
.\run_ce.cmd --limit 1
```

> 也可以直接用 venv 里的 Python 运行，便于 IDE 调试：
> `.\.venv\Scripts\python.exe fgo_ce_max.py --dry-run`
> `.\.venv\Scripts\python.exe fgo_skill_max.py --dry-run --limit 3`

---

## 配置项与环境变量

| 配置 | 位置 | 默认 / 说明 |
| --- | --- | --- |
| `FGO_ADB` | 环境变量 | `adb.exe` 完整路径。两个脚本不设时都会依次查找 PATH 中的 `adb` 与常见 MuMu 安装路径（`C:\Program Files\Netease\MuMuPlayer-12.0\shell\adb.exe` 等）；模拟器装在自定义目录时**务必设置此变量** |
| `FGO_SERIAL` | 环境变量 | 指定 ADB 设备序列号；不设时自动探测（优先 `127.0.0.1:16384`，其次 `emulator-*`，避开真机） |
| `ANDROID_SERIAL` | 环境变量 | 同 `FGO_SERIAL`（`fgo_ce_max.py` 支持，优先级更低） |
| `TARGET_LEVEL` | `fgo_skill_max.py` 顶部 | 目标技能等级，默认 `8` |
| `COIN_COST` | `fgo_skill_max.py` 顶部 | 追加技能每槽开放所需从者币，默认 `120` |
| 分辨率 | 固定 | 两脚本均按 1920×1080 标定；`fgo_skill_max.py` 会在 preflight 强校验 |

示例（PowerShell 7）：

```powershell
$env:FGO_ADB = "D:\Program Files\MuMuPlayer\nx_main\adb.exe"
$env:FGO_SERIAL = "127.0.0.1:16384"
.\run_ce.cmd --dry-run
```

---

## 工作状态与文件说明

| 文件 / 目录 | 是否随仓库提供 | 说明 |
| --- | --- | --- |
| `fgo_skill_max.py`、`fgo_ce_max.py` | ✅ | 两个主脚本 |
| `run.cmd`、`run_ce.cmd`、`setup.cmd` | ✅ | Windows 启动入口 / 一键安装依赖 |
| `requirements.txt` | ✅ | Python 依赖 |
| `calib\lock_tpl_target.png`、`calib\lock_tpl_material.png`（及对应 `.png.b64` 文本副本） | ✅ | **运行必需**：锁定小锁图标模板，`fgo_ce_max.py` 用于判断礼装是否被锁定（删了只靠 OCR「锁定中」，可能把锁定卡误当素材）。`.png` 缺失时脚本自动改用同目录 `.png.b64` 解码 |
| `calib\labels.json` | ✅ | 卡面 OCR 标定样本，供理解与复校参考 |
| `tools\*.py` | ✅ | 开发 / 标定辅助脚本（截图 OCR 转储、概念礼装探测、素材匹配测试），不参与正常流程 |
| `docs\*.md` | ✅ | 详细文档（见下节） |
| `processed.example.json` | ✅ | `processed.json` 的空模板 |
| `LICENSE`、`CHANGELOG.md` | ✅ | MIT 许可证与修改记录 |
| `.venv\` | ❌（`.gitignore`） | 个人虚拟环境，自行创建 |
| `logs\` | ❌（`.gitignore`） | 运行时自动生成的日志与临时截图，可随时清空 |
| `processed.json` | ❌（`.gitignore`） | 运行历史 / 普通技能续跑标记，属于个人账号状态 |

---

## 项目结构

```
fgo-append-skill-automation/
├─ fgo_skill_max.py          # 从者追加/普通技能强化到 Lv.8（run.cmd）
├─ fgo_ce_max.py             # ★3 概念礼装同名互喂 v3（run_ce.cmd）
├─ run.cmd                   # 运行 fgo_skill_max.py（优先 .venv，回退系统 python）
├─ run_ce.cmd                # 运行 fgo_ce_max.py
├─ setup.cmd                 # 创建 .venv 并安装 requirements.txt
├─ requirements.txt
├─ processed.example.json    # processed.json 空模板
├─ LICENSE                   # MIT
├─ CHANGELOG.md
├─ README.md                 # 本文件
├─ calib/
│   ├─ lock_tpl_target.png   # 对象列表（7 列小卡）锁定图标模板
│   ├─ lock_tpl_material.png # 素材列表（6 列大卡）锁定图标模板
│   └─ labels.json           # 卡面 OCR 标定样本
├─ docs/
│   ├─ fgo_ce_max.md         # ★3 概念礼装脚本：规则、算法、参数、日志、实测
│   ├─ fgo_skill_max.md      # 从者技能脚本：规则、流程、参数、日志
│   ├─ calibration.md        # 1920×1080 坐标 / 模板几何 / 阈值 / 重新标定 / FAQ
│   ├─ DEVELOPMENT.md        # fgo_skill_max 代码结构、关键函数、二次开发与测试清单
│   ├─ TROUBLESHOOTING.md    # ADB、分辨率、导航、OCR、循环等故障排查
│   ├─ EXAMPLE_OUTPUT.md     # 日志字段、processed.json 结构与输出示例
│   └─ UPLOAD_TO_GITHUB.md   # 维护者上传 / 发布参考
├─ tools/
│   ├─ ocr_dump.py           # 对任意截图做 OCR，打印文本框与坐标
│   ├─ ce_probe.py           # 概念礼装对象列表：点击前几张卡并打印识别到的名称
│   ├─ ce_name_probe.py      # 按 x 坐标探测某张礼装的名称
│   └─ ce_mat_test.py        # 对象列表卡面 vs 素材列表卡面的 NCC 对比
└─ logs/                     # 运行时自动创建
```

---

## 文档索引

| 文档 | 内容 |
| --- | --- |
| [docs/fgo_ce_max.md](docs/fgo_ce_max.md) | 概念礼装脚本完整规则、整卡模板匹配 / 锁定装备识别 / 整页峰值计数算法、参数表、日志解读、版本优化记录、实测数据与已知限制 |
| [docs/fgo_skill_max.md](docs/fgo_skill_max.md) | 从者技能脚本的目标、参数、识别与导航要点、`processed.json` 说明、流程与日志关键字、注意事项 |
| [docs/calibration.md](docs/calibration.md) | 1920×1080 界面坐标表、模板几何与阈值实测依据、重新标定步骤、`tools/` 用法、故障排查 FAQ |
| [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) | `fgo_skill_max.py` 的代码结构、关键函数、坐标 / OCR 区域与二次开发说明 |
| [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) | 技能脚本相关故障排查（ADB、分辨率、Python、导航、OCR、素材不足、循环等） |
| [docs/EXAMPLE_OUTPUT.md](docs/EXAMPLE_OUTPUT.md) | 技能脚本日志字段、`processed.json` 结构与示例输出 |
| [docs/UPLOAD_TO_GITHUB.md](docs/UPLOAD_TO_GITHUB.md) | 本仓库上传 / 发布参考 |
| [CHANGELOG.md](CHANGELOG.md) | 版本修改记录 |

---

## 常见问题速查

| 现象 | 处理 |
| --- | --- |
| 报错找不到 `adb` / 一直 `adb failed` | 检查 `FGO_ADB` 路径；确认模拟器已启动、`adb devices` 能看到设备 |
| `adb devices` 为空 | 先运行 `adb connect 127.0.0.1:16384`；MuMu 重启后端口偶尔变化，用 `adb devices` 看实际序列号并设 `FGO_SERIAL` |
| 识别不到锁定图标 / 把未锁当已锁 | 分辨率不是 1920×1080，或游戏 UI 比例变了；见 `docs/calibration.md` 重校 `calib\lock_tpl_*.png` |
| 技能脚本提示分辨率不是 1920×1080 | 把 MuMu 画面设为 1920×1080 横屏后重开游戏 |
| 追加技能有从者被跳过 | 看日志 `[-]` 行：素材不足 / QP 不足 / 从者币不足（每槽 120）/ 已达上限，都会记录原因并跳过 |
| 为什么同名从者以前只查了一个 | 旧版用名称作已检查标记；现在用「职阶 + 名称 + 技能页 HP/ATK 签名」区分，多个库丘林可分别处理 |
| 跑一半手动动了模拟器 | 立即停止脚本（Ctrl+C），把游戏退回可操作界面（最好回终端），检查日志最后一步后重新运行；脚本每次会重新定位 / 重新读实际等级 |
| 想彻底重来 | 清空 `logs\`；删除 `processed.json` 会重置历史记录与普通技能续跑位置（不会重置游戏内已消耗的素材） |

更详细的排查见 [docs/calibration.md](docs/calibration.md) 与 [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md)。

---

## 版本与实测记录

### `fgo_ce_max.py` v3（2026-12-30）

- 同名判定改为**整张卡面模板匹配**，不再依赖 OCR 名称：对象列表取 7 列小卡的卡面上半部 `170×124`（`TGT_TPL_BOX=(-52,-5,170,124)`，避开底部「卸除」按钮覆盖层）作为模板；素材列表用同区域按 1.15 倍放大为 `196×142`（`MAT_TPL_BOX=(-58,-3,196,142)`）匹配。
- 素材卡带「突破极限」横幅时同卡得分掉到 0.65–0.69，锁定灰化 ≈0.53–0.56，异卡 ≤0.45，因此素材列表整页峰值阈值定为 **`MAT_PEAK_TH = 0.58`**；对象列表阈值 `TH_TARGET = 0.80`。
- 数数从"逐卡匹配 + OCR 坐标"改为**整页 `matchTemplate` 峰值检测**（约 16ms/页，NMS 70×100），不依赖 OCR 坐标因此不会因坐标抖动漏数；只对命中页做 OCR，按预期张数**提前结束**，单轮最多 `MAT_MAX_PAGES = 16` 页。
- 选素材时批量点选后核对「已选中 N/20」计数，不符则自动逐张校验补点；锁定 / 装备中（OCR「卸除」「装备中」）的副本不选。
- **实测（2026-12-30 一次完整运行）**：一次完整运行共处理 14 种 ★3 礼装、消耗 68 张同名素材，最终按「排序最前礼装持有数 ≤ 4」规则自动停止（具体卡名与持有数已脱敏略去）。

### `fgo_skill_max.py`（2026-12-29）

- 默认只处理 ★1–★3 从者的追加技能，目标 Lv.8；追加槽按 1→5 用从者币开放（120/槽）。
- 每轮按技能页实际等级检查；卡片识别合并「可以强化 / 所持 / 技能等级摘要」三种标签；同名从者用「职阶 + 名称 + HP/ATK 签名」区分；列表底部连续 3 行无新从者或滚不动即结束。
- `processed.json` 仅作历史记录（追加技能不作为跳过依据）；修复低星筛选误点、漏卡与列表底部重复扫描等问题，新增 `setup.cmd` 与 `run.cmd` 回退系统 `python`。详见 [CHANGELOG.md](CHANGELOG.md)。

---

## License

MIT；见 [LICENSE](LICENSE)。

## 致谢

- RapidOCR / onnxruntime
- OpenCV、Pillow、NumPy
- MuMu Player 12 ADB

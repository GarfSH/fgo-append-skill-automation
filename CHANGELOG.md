# Changelog

## 2026-12-30

### 新增

- **`fgo_ce_max.py`（v3）**：★3 概念礼装同名互喂脚本，入口 `run_ce.cmd`。
  - 同名判定改为整卡卡面模板匹配：对象列表 7 列小卡取 `TGT_TPL_BOX=(-52,-5,170,124)`（避开「卸除」按钮覆盖层），素材列表 6 列大卡按 1.15 倍放大 `MAT_TPL_BOX=(-58,-3,196,142)`。
  - 锁定判定：OCR「锁定中」+ `calib/lock_tpl_target.png` / `calib/lock_tpl_material.png` 小锁图标模板（`LOCK_SCORE_TH=0.6`）；装备中卡（「卸除」「装备中」）不作素材。
  - 数同名持有数：对象列表整页 `matchTemplate` 峰值检测（`TH_TARGET=0.80`），`scroll_delta` 跨页换算绝对坐标 + 容差去重，避免 OCR 坐标抖动导致的漏数。
  - 选素材：素材列表整页峰值匹配（`MAT_PEAK_TH=0.58`，兼容带「突破极限」横幅的同卡、排除锁定灰化 ≈0.53 与异卡 ≤0.45），仅命中页 OCR；批量点选后核对「已选中」计数、不符则逐张校验；按预期张数提前结束、单轮最多 `MAT_MAX_PAGES=16` 页。
  - 多轮互喂（每轮最多 20 张、最多 4 轮）、QP 不足停止、`--dry-run --limit --max-pages`。
  - 新增 `calib/lock_tpl_target.png`、`calib/lock_tpl_material.png`、`calib/labels.json` 与 `tools/ce_probe.py`、`tools/ce_name_probe.py`、`tools/ce_mat_test.py`。
- **文档**：`docs/fgo_ce_max.md`、`docs/fgo_skill_max.md`、`docs/calibration.md`；重写 `README.md` 为两脚本总览 + 安装 / 参数 / 文档索引 / 常见问题；`run_ce.cmd`。
- **体验**：`tools/ce_*.py` 去掉作者本机硬编码路径，改为读取 `FGO_ADB` / `FGO_SERIAL` 环境变量与相对项目路径。

### 清理

- 清理开发期无用缓存（`logs/` 调试截图与旧日志、`__pycache__`、`calib/` 调试截图、旧脚本备份），仓库只保留源码、运行脚本、锁定模板与文档。

### 实测

- 2026-12-30 一次完整运行：共处理 14 种 ★3 礼装、消耗 68 张素材，最终按「排序最前礼装持有数 ≤ 4」停止（具体卡名与持有数已脱敏略去）。

## 2026-12-29

### 新增 / 调整

- **低星范围**：追加技能只处理 ★1、★2、★3；★4、★5 不进入列表处理范围。
- **实际等级重检**：移除按 `processed.json` 名称直接跳过的逻辑；每轮都读取技能页 5 个追加槽的实际等级，素材/QP 足够才继续强化。
- **卡片识别合并**：`find_append_cards` 合并「可以强化」「所持」「技能等级摘要」三种来源，按位置去重；行分组容差放宽到 150，避免同一行被拆开。
- **同名从者区分**：本轮已检查标记改为「职阶 + 名称 + 技能页 HP/ATK 数字」；多个库丘林不再互相跳过。
- **底部退出**：连续 3 行没有新从者就结束；截图超时 30 秒并重试 3 次。
- **ADB / 序列号自动识别**：优先 `FGO_ADB`、`PATH` 中的 `adb`、常见 MuMu 安装路径；序列号优先 `127.0.0.1:`/`emulator-`，避开真机。

### 修复

- 修复低星筛选流程里额外点击「仅在列表中显示选择的项目」区域可能把列表切换成选中子集的问题。
- 修复列表卡片只取「可以强化」标签时，只有「所持」或技能摘要的卡片被整张跳过的问题。
- 修复同名库丘林被记录为「本轮已检查过，跳过」的问题。
- 修复列表底部重复扫描、最终截图超时的问题。
- 补充 `run.cmd` 在无 `.venv` 时回退到 `python` 的逻辑，并新增 `setup.cmd`。
- 新增 `docs/DEVELOPMENT.md`、`docs/TROUBLESHOOTING.md`、`docs/EXAMPLE_OUTPUT.md`，并补充 README 文档索引，方便其他人复用和二次开发。

## 2026-12-28

- 初始版本：通过 ADB 截图 + RapidOCR 操作 MuMu 12，只跑追加技能，目标 Lv.8；追加槽按 1→5 用 120 从者币开放，不够跳过。
- 支持 `--dry-run`、`--limit`、`--normal-only`、`--append-only`、`--with-normal`。
- 增加素材/QP OCR、特殊「追加技能强化对象确认」滑条处理、列表滚动与行偏移重扫。
- `processed.json` 作为历史记录；早期版本曾用于跳过已登记从者，2026-12-29 起不再作为追加技能跳过依据。

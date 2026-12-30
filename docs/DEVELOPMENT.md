# 开发与二次使用说明

本文写给想改脚本、换模拟器、适配新界面或排查 OCR 问题的人。主流程和普通使用见 [README](../README.md)。

## 1. 代码入口

主文件是 `fgo_skill_max.py`，没有第三方业务框架，全部逻辑都在一个文件里，便于复制和修改。

```text
main()
 ├─ 解析命令行参数
 ├─ load_processed()
 ├─ preflight()                 # 检查 ADB、设备、分辨率
 ├─ process_normal_list()       # 仅在 --normal-only / --with-normal 时运行
 └─ process_append_list()       # 默认入口
      ├─ enter_append_list()
      ├─ apply_low_rarity_filter()
      ├─ find_append_cards()
      ├─ group_append_rows()
      ├─ read_servant_identity()
      ├─ read_servant_signature()
      ├─ process_skill_screen()
      │    ├─ read_skill_screen()        # 读 5 个追加槽等级
      │    ├─ parse_requirements()       # 读素材/QP
      │    ├─ handle_unlock()            # 开槽
      │    ├─ handle_upgrade()           # 强化
      │    └─ handle_append_confirm()    # 特殊确认框滑条
      └─ return_to_list()
```

## 2. 关键常量

在 `fgo_skill_max.py` 顶部：

```python
TARGET_LEVEL = 8
COIN_COST = 120
SCREEN_W, SCREEN_H = 1920, 1080
```

- `TARGET_LEVEL`：追加技能目标等级。改成 8/9/10 后，达到该等级就会停止强化该槽。
- `COIN_COST`：每个追加槽开放所需从者币，当前为 120。
- `SCREEN_W, SCREEN_H`：脚本只适配 1920×1080；换分辨率要改坐标常量。

坐标常量也在文件上部，例如：

```python
APPEND_PANEL_X = [650, 960, 1200, 1470, 1740]
ENHANCE_BTN = (1710, 1005)
UNLOCK_OK = (1260, 847)
CONFIRM_OK = (1260, 885)
```

界面改版、模拟器缩放、DPI 变化时，这些坐标需要重新测量。

## 3. ADB 与截图

- `adb_bytes()` 统一执行 `adb -s SERIAL ...`，默认 30 秒超时、失败重试 3 次。
- `shot()` 调用 `adb exec-out screencap -p`，返回 PIL Image。
- `tap()`、`swipe()`、`keyevent()` 都在 `adb shell input` 上封装，并对瞬时 `INJECT_EVENTS` 重试。
- ADB 路径由 `_detect_adb()` 选择：`FGO_ADB` 环境变量 → 常见 MuMu 安装路径 → `PATH` 中的 `adb`。
- 序列号由 `_detect_serial()` 选择：`FGO_SERIAL` → `adb devices` 中优先 `127.0.0.1:` 或 `emulator-` 开头的设备，避开真机。

## 4. 界面识别

`classify(boxes)` 根据 OCR 文本判断当前页面，常见返回值：

- `main`：主界面
- `enhance_menu`：强化菜单
- `append_list` / `append_empty`：追加技能从者列表 / 空列表
- `append_skill`：追加技能页
- `append_confirm`：追加技能强化对象确认（特殊滑条框）
- `dialog`：普通确认框
- `result`：结果页
- `loading`：加载中

页面跳转都走 `wait_screen()` 循环重试，避免动画未结束时误判。

## 5. 追加列表与卡片识别

### 5.1 低星筛选

`apply_low_rarity_filter()` 打开「筛选」→「回到初始设定」→ 选 ★3、★2、★1 →「决定」。

脚本不额外点「仅在列表中显示选择的项目」，避免把列表切到只显示选中项的临时子集。

### 5.2 卡片定位

`find_append_cards(boxes)` 合并三种来源：

1. `可以强化` 标签
2. `所持` 标签
3. 技能等级摘要（5 段 `/` 分隔，如 `8/10/10/8/8`）

三种来源的坐标会被归一化，按 `x` 差值 < 110、`y` 差值 < 150 去重。这样即使某张卡只识别到「所持」而没识别到「可以强化」，也不会整张跳过。

`group_append_rows()` 把同一行的卡片聚成组，组内再按 x 从右到左处理。行分组容差为 150，能覆盖同一行不同标签的 y 偏移。

### 5.3 返回列表后的行漂移

点击一张卡进入技能页再返回后，列表会上下偏移。当前做法是每张卡返回后重新截图、重新找行，选择离 `row_y` 最近的行，再用 `last_x` 排除已经处理过的右/左位置。

## 6. 从者身份与同名从者

`read_servant_identity(img)` 读取技能页左下角：

- 职阶行（约 y=850–920）
- 名称行（约 y=920–958）

`read_servant_signature(img)` 读取左下角 HP/ATK 两个数字，例如 `7082-10098`。

本轮已检查 key 为：

```text
职阶|规范化名称|HP-ATK
```

这样多个「库丘林」即使 OCR 名称相同，也能靠职阶和 HP/ATK 区分，不会互相跳过。

## 7. 技能页处理

`process_skill_screen(append=True, dry_run, max_slots=5)`：

1. 读取 5 个追加槽等级，返回 `{0: 5, 1: 8, ...}`。
2. 对每个槽：
   - 槽未开放：读取从者币；≥ `COIN_COST` 时点「解放」，否则记录跳过。
   - 槽已开放且等级 < `TARGET_LEVEL`：读取素材/QP；足够才点「强化」，不足记录跳过。
   - 已到目标等级：跳过。
3. 强化后重新读取等级确认是否提升；未提升会重试/跳过。
4. 遇到「追加技能强化对象确认」时，`handle_append_confirm()` 需要先慢慢拖动滑条，再点确认。

## 8. 日志与调试

运行日志在 `logs/run_YYYYMMDD_HHMMSS.log`，控制台同时输出。日志字段：

```text
[HH:MM:SS] 进入追加技能从者列表，可见卡片数: 15
[HH:MM:SS] 追加列表第 1 行（y=...），卡片 6 张
[HH:MM:SS]     [debug] levels={0: 6, 1: 6} raw=等级6/10@673,437 | ...
[HH:MM:SS]     [-] 技能1 Lv.6 素材/QP不足: [(8, 258), (2, 0)] QP ...
[HH:MM:SS]     [+] 技能1 Lv.6 -> Lv.7
[HH:MM:SS]   [append servant #1] 示例从者 强化 1 次，跳过 4 次
```

调试 OCR：

```powershell
.\.venv\Scripts\python.exe tools\ocr_dump.py logs\run_xxx.png
.\.venv\Scripts\python.exe tools\ocr_dump.py logs\run_xxx.png 560 780 760 140 2
```

参数依次为截图路径、`x y w h` 裁剪区域、缩放倍数（可选）。

## 9. 改脚本的检查清单

- 先跑 `run.cmd --dry-run --limit 1`，确认导航、OCR、日志正常。
- 改坐标后，用 `ocr_dump.py` 对比裁剪区域是否覆盖目标文本。
- 改筛选/列表逻辑后，确认：同一行 6 张卡都能识别；底部最后一行不会漏；同名从者能分别处理。
- 改身份 key 后，确认同名同职阶但不同从者（如库丘林 Lancer 与 Lancer Prototype）不会互相跳过。
- 改强化/开槽逻辑后，确认素材/QP 不足时不会点确认，不会误消耗素材。
- 运行中不要手动操作模拟器；运行前关闭其他会点击同一模拟器的工具。

## 10. 兼容性与限制

- 只适配 Windows + MuMu 12 + FGO 国服 + 1920×1080。
- OCR 依赖 RapidOCR 模型；字体/动画/遮挡可能导致漏识别，脚本已有重试和摘要兜底，但不能保证 100%。
- 游戏版本更新可能改动按钮位置、确认框或列表布局，需要重新校准坐标与 OCR 区域。
- 只通过 ADB 截图/点击，不读写游戏内存或游戏文件。

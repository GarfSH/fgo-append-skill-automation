# `fgo_skill_max.py` — 从者追加技能 / 普通技能强化到 Lv.8

> ⚠️ **高风险脚本**：会消耗从者技能素材、QP，并在追加技能未开放时消耗 **从者币**（每槽 120），操作不可撤销。第一次使用**务必** `--dry-run --limit 5` 观察日志，确认读到的人物、等级、素材需求无误再正式运行。

入口：项目根目录 `run.cmd`（自动优先使用 `.venv\Scripts\python.exe`，没有 `.venv` 时回退到系统 `python`）。

---

## 1. 功能目标

| 阶段 | 做什么 | 默认是否执行 |
| --- | --- | --- |
| 追加技能强化 | 按「追加技能强化」列表顺序，把每名 ★1–★3 从者的追加技能 1–5 升到 **Lv.8**；技能槽未开放时按 1→5 顺序用从者币开放（每槽 `COIN_COST = 120`），从者币不足则跳过该槽 | ✅ 默认执行 |
| 普通技能强化 | 按「从者技能强化」列表，把普通技能 1–3 升到 **Lv.8** | ❌ 仅 `--normal-only` 或 `--with-normal` |

共同规则：

- **只处理 ★1 / ★2 / ★3 从者**；★4 / ★5 不进入处理范围（追加技能列表会套用低稀有度筛选）。
- **每次都按技能页实际等级检查**：素材 / QP 足够才点强化，不足则记录并跳过。即使上次已经登记过，再次运行也会重新读取实际等级（因此 `processed.json` 只是历史记录，不会让脚本变快或跳过谁）。
- 追加技能未开放 → 点开该槽看是否出现「解放」→ 读从者币持有数，≥ 120 才解放；不足跳过；解放时如出现「对象确认」滑块会自动滑动确认。
- 只通过 ADB 截图 / 点击操作模拟器，不读写游戏内存、不修改游戏文件。
- 启动 `preflight()` 会检查：ADB 是否存在 → 设备在线 → 截图分辨率必须为 **1920×1080**。

---

## 2. 命令行参数

| 参数 | 默认 | 说明 |
| --- | --- | --- |
| `--dry-run` | 关 | 只导航和读取，**不点**「强化 / 解放 / 决定」 |
| `--limit N` | `0` | 每个阶段最多处理 N 名从者（0 = 全部） |
| `--append-only` | 默认行为 | 只跑追加技能 |
| `--normal-only` | 关 | 只跑普通技能 |
| `--with-normal` | 关 | 先普通技能，再追加技能（都跑） |

> `main()` 的执行顺序：指定 `normal_only` 或 `with_normal` 时先跑普通技能列表；只要不是 `normal_only` 就继续跑追加技能列表。

日志文件：`logs\run_YYYYMMDD_HHMMSS.log`。

---

## 3. 运行前准备

1. MuMu 12 分辨率 **1920×1080**，游戏已登录、处于可操作界面（脚本会自行回主菜单 → 强化菜单 → 追加/普通技能列表）。
2. **关闭其它会操作同一模拟器的自动化程序**（例如 BBchannel），避免同时点击。
3. 不要在运行期间手动操作模拟器。
4. 先 dry-run：

```powershell
.\run.cmd --dry-run --limit 5
```

检查日志中的从者名、职阶、技能等级、素材/QP 需求是否与实际一致。

---

## 4. 识别与导航要点（2026-12-29 版）

| 机制 | 说明 |
| --- | --- |
| 界面状态机 `classify(boxes)` | 把 OCR 文本归为 `normal_list` / `append_list` / `normal_skill` / `append_skill` / `append_confirm` / `dialog` / `normal_empty` 等类型，再决定点击或返回；遇到未知界面则记录日志并尝试返回，不盲点 |
| 卡片识别 `find_append_cards` | 合并「可以强化」「所持」「技能等级摘要（如 8/10/10/8/8）」三种来源，按位置去重，避免 OCR 漏标签导致整卡被跳过；同一行按 y 容差 150 分组 |
| 从者身份 `read_servant_identity` + `read_servant_signature` | 用「职阶 + 规范化名称 + 技能页 HP/ATK 数字签名」区分同名从者（多个库丘林不会互相当成"已检查过"而跳过） |
| 本轮已检查 `attempted` | 仅在本轮内存中去重；**不读** `processed.json` 跳过 |
| 列表到底退出 | 追加列表向下滚动后画面差异 < 8.0 视为到底；或连续 3 行没有新从者时结束 |
| ADB 探测 | 优先 `FGO_ADB`，其次 PATH 的 `adb` 与常见 MuMu 安装路径；序列号优先 `127.0.0.1:` / `emulator-*`，避开真机 |
| 超时重试 | 截图 30 秒超时、重试 3 次 |

---

## 5. `processed.json`（历史记录，可选删除）

脚本把处理历史写在项目根目录 `processed.json`，每次处理完一个从者原子写入（先写 `.tmp` 再替换）。仓库里只提供空模板 `processed.example.json`：

```json
{
  "normal": {},
  "append": {},
  "last_marker": null
}
```

- `append`：key 为 `职阶|规范化名称|签名`，记录从者名、职阶、签名、时间；**仅作历史记录，不作为跳过依据**。
- `normal`：记录普通技能阶段的等级快照与时间；**普通技能阶段**仍用 `normal` 记录跳过已处理从者，并用 `last_marker`（列表里「卸除」标记的行列位置）续跑。
- 想完全重来：直接删除 `processed.json`（追加技能不受影响；普通技能阶段会从列表顶部重新开始）。
- 该文件是个人账号进度，已加入 `.gitignore`，不要提交到仓库。

---

## 6. 主要流程

### 6.1 追加技能（默认）

```
enter_append_list()
apply_low_rarity_filter()                # 只保留 ★1/★2/★3 从者
scroll_append_list_to_top()
for 可见行队列（自上而下）:
  行内卡片从右往左处理
    tap 卡 → classify 确认进入 append_skill 技能页
    read_servant_identity() 读职阶/名称；read_servant_signature() 读签名
    key 已在本轮 attempted → 跳过
    process_skill_screen(append=True, max_slots=5):
        读 5 个追加槽的实际等级
        对每个槽：
          未开放：点槽 → 右下出现「解放」→ 读从者币持有数；<120 跳过
                  足够 → 点「强化/解放」→（可能出对象确认滑块）→ 确认弹窗「决定」
                  → 等回技能页 → 重新读取等级
          已开放且 < Lv.8：读素材/QP 需求 → 不足跳过；充足则强化 → 确认 → 等结果 → 再读等级，循环到 Lv.8
    成功后写入 processed.json 的 append 记录
    返回追加列表（失败则重新 enter_append_list）
  连续 3 行没有新从者 → 结束；向下滚动无变化（diff < 8.0）→ 到底结束
```

### 6.2 普通技能（`--normal-only` / `--with-normal`）

```
enter_normal_list() → scroll_normal_list_to_top()
循环：
  locate_unload_marker() 找「卸除」标记（上次处理位置）
    找到 → 目标 = 标记下一张卡（next_card_after）
    找不到且 processed.json 为空 → 从左上第一张开始
    找不到但已有进度 → 停止（不默认点第一张，避免重复）
  scroll_normal_to_target(row, col) 滚到目标可见
  点卡片（失败重试 3 次，第 2 次 y+40），确认进入 normal_skill 页面
  读从者名（读不到直接停，不盲点）；连续两次同一从者 → 停止
  已在 processed["normal"] → 跳过
  否则 process_skill_screen(append=False, max_slots=3) 把 3 个普通技能升到 Lv.8
  写入 normal[key] 与 last_marker → 返回列表继续
```

---

## 7. 主要常量（`fgo_skill_max.py` 顶部）

| 常量 | 默认 | 说明 |
| --- | --- | --- |
| `TARGET_LEVEL` | `8` | 目标技能等级（普通与追加均升到 Lv.8） |
| `COIN_COST` | `120` | 追加技能每槽开放所需从者币 |
| `SCREEN_W`, `SCREEN_H` | `1920`, `1080` | 画面分辨率（preflight 强校验） |
| `ADB` | `_detect_adb()`：`FGO_ADB` → 常见 MuMu 路径 → PATH `adb` | `adb.exe` 路径 |
| `SERIAL` | `FGO_SERIAL` 或自动探测 | ADB 设备序列号 |
| `PROCESSED_PATH` | `processed.json` | 历史记录 / 普通技能续跑标记 |

主要界面坐标（1920×1080）也集中在文件顶部，例如 `SKILL_PANEL_X = [650, 1080, 1510]`、`APPEND_PANEL_X = [650, 960, 1200, 1470, 1740]`、`NORMAL_LIST_X = [250, 530, 810, 1095, 1375]`、`ENHANCE_BTN = (1710, 1005)`、`UNLOCK_OK = (1260, 847)` 等；OCR 区域 `LEVEL_REGION = (500, 430, 1400, 70)`、`MAT_REGION = (560, 780, 760, 140)`、`QP_REGION = (800, 940, 650, 120)`、`BOTTOM_RIGHT_REGION = (1500, 900, 420, 180)`。

---

## 8. 日志关键字

| 关键字 | 含义 |
| --- | --- |
| `=== FGO 技能强化脚本启动 ===` | 启动，后接模式 / limit |
| `[+] 追加N 已开放` | 用从者币解锁了追加技能槽 N |
| `[-] 追加N 未开放，从者币 X/120，跳过` | 从者币不足，跳过该槽 |
| `[-] 技能N Lv.L 素材/QP不足: ...` | 素材或 QP 不足，跳过升级 |
| `[-] 本轮已检查过，跳过: <从者名>` | 同一轮里同一从者（职阶+名称+签名）已处理过 |
| `[-] 已登记，跳过: <从者名>` | 普通技能阶段：`processed.json` 的 `normal` 中已有记录 |
| `[servant #k]` / `[append servant #k]` | 已处理的从者计数与强化/跳过次数 |
| `[!] ...` | 意外情况（如解放后读不到等级、返回列表失败），该从者不登记完成 |

---

## 9. 注意事项与限制

- **安全优先**：读不到从者名、连续两次同一从者、确认框未出现等场景会停止或跳过，不会硬点。
- 追加技能列表行循环上限 120 行；列表特别长时请留意日志是否到底结束。
- 普通技能阶段依靠「卸除」标记 + `processed.json` 续跑；若手动改了从者列表顺序/筛选，续跑定位会不准，建议删除 `processed.json` 从头开始。
- 不处理 ★4 / ★5 从者；达到 Lv.8 即停。
- 技能强化不可撤销，请确认素材/QP/从者币充足再正式运行；`--dry-run` 不消耗任何东西。
- 更深入的开发说明（函数结构、坐标/OCR 区域、测试清单）见仓库已有文档 [DEVELOPMENT.md](DEVELOPMENT.md)；故障排查见 [TROUBLESHOOTING.md](TROUBLESHOOTING.md)，日志/输出示例见 [EXAMPLE_OUTPUT.md](EXAMPLE_OUTPUT.md)。

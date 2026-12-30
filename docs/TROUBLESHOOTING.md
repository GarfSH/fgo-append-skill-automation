# 故障排查

按“先环境、再导航、再 OCR、最后逻辑”的顺序排查。大多数问题看 `logs/run_*.log` 就能定位。

## 1. ADB / 设备

### 找不到 adb

现象：启动报 `ADB 不存在` 或 `FileNotFoundError`。

处理：

1. 确认 MuMu 12 已安装并至少启动过一次。
2. 找到 MuMu 的 `adb.exe`，例如：
   - `C:\Program Files\Netease\MuMuPlayer-12.0\shell\adb.exe`
   - `C:\Program Files\Netease\MuMu Player 12\shell\adb.exe`
   - 安装目录下的 `nx_main\adb.exe`
3. 设置环境变量后重开终端：

   ```text
   set FGO_ADB=C:\path\to\adb.exe
   ```

4. 运行 `adb.exe devices`，确认能看到 MuMu 设备。

### `device not found` / 只看到真机

现象：日志报 `ADB 不存在`、`找不到设备`，或 `adb devices` 里只有手机序列号。

处理：

1. 确认 MuMu 已启动，并打开 ADB 调试（MuMu 设置里通常有“ADB 调试”开关）。
2. 用 MuMu 的 adb 连接它的端口，常见端口是 16384：

   ```text
   adb connect 127.0.0.1:16384
   adb devices
   ```

   端口以 MuMu 实际设置为准；有的版本是 7555、5555 等。

3. 如果同时连着真机，设置：

   ```text
   set FGO_SERIAL=127.0.0.1:16384
   ```

4. 脚本默认优先选 `127.0.0.1:` 或 `emulator-` 开头的设备，一般不会误选手机。

### 设备在线但截图失败

- 先确认 `adb -s 设备 exec-out screencap -p > test.png` 能正常出图。
- 模拟器刚启动或游戏正在加载时可能超时；等主界面稳定后再跑。
- 脚本自身有 30 秒超时、3 次重试；仍连续失败时重启 MuMu 和 adb：

  ```text
  adb kill-server
  adb start-server
  ```

## 2. 分辨率 / DPI

脚本固定按 1920×1080 量坐标。出现“分辨率不是 1920x1080”或点击总是偏时：

1. 把 MuMu 分辨率设为 1920×1080 横屏。
2. 关闭模拟器缩放/DPI 自定义；不要用窗口拉伸改变内部渲染分辨率。
3. 重启游戏后再跑。

如果确实要换分辨率，需要按 [DEVELOPMENT.md](DEVELOPMENT.md) 的坐标列表重新测量 OCR 区域和按钮位置。

## 3. Python 与依赖

### `python` 不存在

- 安装 Python 3.10+（64 位），安装时勾选“Add Python to PATH”。
- 重开终端后再运行 `setup.cmd`。

### 依赖安装失败

```powershell
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

- `opencv-python-headless` 与 `opencv-python` 同时安装可能冲突；只保留 headless。
- RapidOCR 首次安装会带上 ONNX 模型；如果公司网络代理导致下载失败，先在能访问 PyPI 的网络下安装。
- 编码问题：`run.cmd` 已设置 `chcp 65001` 和 `PYTHONIOENCODING=utf-8`。

## 4. 导航卡住

先看日志最后停在哪个 `classify` 结果，再用当前截图跑 `ocr_dump.py`。

### 停在主菜单/强化菜单

- 确认游戏语言和界面没有大改版。
- 关闭其他会点击同一模拟器的程序。
- 用 `--dry-run --limit 1` 只做导航，看日志停在哪一步。
- 如果只是动画没结束，重跑一次；脚本有 `wait_screen` 重试。

### 停在追加列表，卡片数为 0

- 确认筛选里确实选中了 ★1/★2/★3。
- 确认列表没有进入“选择对象”模式；返回再进入列表。
- 某些界面改版后「可以强化」/「所持」标签文字变化，需要同步改 `find_append_cards`。
- 用 `ocr_dump.py` 看当前截图里是否有「可以强化」「所持」或 5 段等级摘要。

### 停在技能页

- 确认点击的是从者卡片而不是空白/按钮。
- 检查是否有弹窗（素材不足、确认框、结果页）挡着；脚本会尝试关闭/确认，但界面改版需要更新 `classify` 和点击坐标。

## 5. OCR / 卡片识别

### 某些从者总是被跳过

1. 看日志有没有 `[debug] levels={...}`；没有的话说明卡片没进入技能页或没识别到身份。
2. 用 `ocr_dump.py` 裁出当前列表的卡片区域，确认三种标签至少有一种可见。
3. 脚本已合并「可以强化」「所持」「等级摘要」；仍有漏卡时检查标签文字是否被 OCR 成别的写法。
4. 如果同一行只识别到部分卡片，可适当放大 `find_append_cards` 的 x/y 去重容差，或增加新的 OCR 来源。
5. 行分组容差是 150；如果换分辨率/布局，需要重新测量行高。

### 同名从者互相跳过

脚本现在用「职阶 + 名称 + HP/ATK」作为唯一标识。仍有同名碰撞时：

- 用 `ocr_dump.py` 确认 HP/ATK 数字是否读到；读不到会退回「职阶 + 名称」。
- 可以在 `read_servant_signature` 中增加其他稳定字段（例如技能页技能描述文本）作为签名。
- 检查 `processed.json` 中的 key 是否包含签名；历史记录不参与追加技能跳过，但调试时有用。

### 素材数字识别错

- 脚本对素材面板做多倍率 OCR，并在识别失败时回退到全画面数字配对。
- 如果总是读错，检查模拟器字体/语言；用 `ocr_dump.py` 裁剪素材面板观察。
- 数字读不出时脚本会跳过而不是盲点确认，这属于保护行为；修正 OCR 后再跑。

## 6. 素材 / QP / 从者币不足

日志出现：

```text
[-] 技能1 Lv.6 素材/QP不足: [(8, 258), (2, 0)] QP .../1250000
[-] 追加3 未开放，从者币 10/120，跳过
```

含义：

- `[(8, 258), (2, 0)]` 是 `(需要, 持有)`；第二项 0/2 表示素材不够。
- `从者币 10/120` 表示每槽需要 120，当前 10，不够开放。

这是预期行为：脚本不会在资源不足时盲点。补足后重跑即可；`processed.json` 不会阻止重检。

## 7. 特殊确认框/滑条

追加技能强化时可能出现「追加技能强化对象确认」，需要拖动滑条再确认。脚本在 `handle_append_confirm()` 里做了多次尝试：

- 先等确认框稳定；
- 慢速拖动滑条；
- 再点确认。

如果界面改版导致确认框一直不消失：

1. 用当前截图确认弹窗文字和按钮位置。
2. 调整 `handle_append_confirm()` 中的滑动起点/终点/时长。
3. 确认 `classify` 能识别 `append_confirm`。

## 8. 底部循环 / 超时

旧版本在列表底部会反复检查同一批卡片。现在：

- 连续 3 行没有新从者就结束；
- 截图 30 秒超时、3 次重试。

如果仍出现循环，检查：

- 是否每次都在同一批从者上打转；
- `find_append_cards` 是否把同一张卡重复识别成多个位置；
- `attempted` 的 key 是否稳定（HP/ATK 是否抖动）。

## 9. 日志与反馈

- 日志：`logs/run_YYYYMMDD_HHMMSS.log`
- 截图：`logs/*.png`（脚本调试时生成）
- 运行记录：`processed.json`（可删除，仅历史）
- 反馈问题时建议提供：日志最后 100 行、当前截图 OCR 输出、MuMu 版本/分辨率、是否改动过坐标。
- 日志和截图可能包含个人游戏界面/记录，公开前先自行清理。

## 10. 运行前后检查清单

- [ ] MuMu 12 已启动，FGO 已在主界面
- [ ] `adb devices` 能看到 MuMu 设备
- [ ] 分辨率 1920×1080
- [ ] `run.cmd --dry-run --limit 1` 能正常导航
- [ ] 没有其他自动化程序在操作同一模拟器
- [ ] 运行期间不手动点击模拟器
- [ ] 素材/QP/从者币不足时接受脚本跳过，不强行点确认

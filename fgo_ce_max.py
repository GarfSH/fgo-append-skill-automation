#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
FGO 国服（B 服）概念礼装自动强化脚本（v3 重构版）。

规则（按用户确认）：
  - 只处理 3 星（★★★）概念礼装；
  - 对象列表按「持有数顺序」+ 降序排列，并要求「智能筛选」「选择排序」两个排序开关关闭
    （开着会打乱列表顺序，脚本会自动关掉）；
  - 同名礼装 = 同一张概念礼装（用整张卡面模板匹配识别，不依赖名字 OCR）；
  - 对持有总数 > 4 的同名组：取等级最高且未锁定的那张作强化对象，
    其余同名未锁定副本全部作为素材喂给它（不设目标等级；单次最多选 20 张，多轮喂到没有可喂素材为止）；
  - 持有数在对象列表里数（素材列表不含强化对象本身，且锁定卡在素材列表里被灰化遮罩，不能靠立绘识别）；
  - 锁定礼装既不作强化对象，也不作素材；装备中的礼装不能作素材（会被跳过）；
  - 经验值礼装（等级上限 1/1）跳过；
  - 按排序取最前面的一组，若其持有数 <= 4 则停止；
  - QP 不足时停止；
  - 仅通过 ADB 截图 / 点击操作 MuMu 模拟器，不读写游戏内存与游戏文件。

用法：
  python fgo_ce_max.py [--dry-run] [--limit N] [--max-pages N]
"""

from __future__ import annotations

import argparse
import base64
import io
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np
from PIL import Image
from rapidocr_onnxruntime import RapidOCR

sys.stdout.reconfigure(encoding="utf-8")

def _detect_adb() -> str:
    """优先 FGO_ADB 环境变量；否则在 PATH 与常见 MuMu 安装路径中查找 adb。"""
    env = os.environ.get("FGO_ADB")
    if env:
        return env
    candidates = [
        shutil.which("adb"),
        r"C:\Program Files\Netease\MuMuPlayer-12.0\shell\adb.exe",
        r"C:\Program Files\Netease\MuMu Player 12\shell\adb.exe",
        r"C:\Program Files\MuMu\MuMuPlayer\nx_main\adb.exe",
        r"C:\Program Files\MuMuPlayer-12.0\shell\adb.exe",
        r"D:\Program Files\Netease\MuMuPlayer-12.0\shell\adb.exe",
        r"D:\Program Files\MuMu\MuMuPlayer\nx_main\adb.exe",
    ]
    for candidate in candidates:
        if candidate and os.path.exists(candidate):
            return candidate
    return "adb"


ADB = _detect_adb()


def _detect_serial() -> str:
    """MuMu 重启后序列号可能变化；优先通道为 127.0.0.1:16384，无则自动 connect。"""
    for env in ("FGO_SERIAL", "ANDROID_SERIAL"):
        if os.environ.get(env):
            return os.environ[env]
    default = "127.0.0.1:16384"
    try:
        out = subprocess.check_output([ADB, "devices"], stderr=subprocess.DEVNULL, timeout=10)
        lines = out.decode("utf-8", "replace").splitlines()[1:]
        devices = [l.split()[0] for l in lines if len(l.split()) >= 2 and l.split()[1] == "device"]
        if default in devices:
            return default
        if any(d.startswith("emulator-") for d in devices):
            return next(d for d in devices if d.startswith("emulator-"))
        try:
            subprocess.run([ADB, "connect", default], capture_output=True, timeout=10)
            out2 = subprocess.check_output([ADB, "devices"], stderr=subprocess.DEVNULL, timeout=10)
            lines2 = out2.decode("utf-8", "replace").splitlines()[1:]
            devices2 = [l.split()[0] for l in lines2 if len(l.split()) >= 2 and l.split()[1] == "device"]
            if default in devices2:
                return default
            if devices2:
                return devices2[-1]
        except Exception:
            pass
        if devices:
            return devices[-1]
    except Exception:
        pass
    return default


SERIAL = _detect_serial()
BASE_DIR = Path(__file__).resolve().parent
LOG_DIR = BASE_DIR / "logs"
LOG_DIR.mkdir(exist_ok=True)
CALIB_DIR = BASE_DIR / "calib"

# ---- 规则参数 ----
MIN_COPIES = 5          # 持有数 > 4 才处理
MAX_SELECT = 20         # 游戏单次最多选择素材数
MAX_ROUNDS = 4          # 同一目标最多连续喂几轮（每轮最多 20 张）
MAX_PAGES = 60          # 单次列表扫描页数上限
TH_TARGET = 0.80        # 对象列表内同名匹配阈值（同卡≈1.00，异卡≤0.45）
TH_MATERIAL = 0.75      # 素材列表同名匹配阈值（同卡未锁 ≈0.90，锁定灰化 ≈0.56，异卡 ≤0.45）

# ---- 卡面模板几何（相对 OCR「等级」文字框左上角的偏移；两套列表布局实测标定） ----
# 对象列表（7 列小卡）：卡片内部上半（避开底部「卸除」按钮覆盖层）(tx-52, ty-5) 起 170x124
TGT_TPL_BOX = (-52, -5, 170, 124)
# 素材列表（6 列大卡）：同一区域放大 1.15 倍，(tx-58, ty-3) 起 196x142
MAT_TPL_BOX = (-58, -3, 196, 142)
TGT_SEARCH_MARGIN = 20   # 对象列表 OCR x 坐标有 -10~-17px 抖动（如「等级1/20」），需局部搜索
MAT_SEARCH_MARGIN = 20

# ---- 界面坐标（1920x1080） ----
SORT_LABEL = (1660, 180)          # 打开排序弹窗
SORT_DIALOG_HOLD = (960, 485)     # 排序弹窗里的「持有数顺序」按钮
SORT_DIALOG_OK = (1290, 955)      # 排序弹窗「决定」
SORT_TOGGLES = [(878, 707), (1538, 707)]   # 排序弹窗里的「智能筛选」「选择排序」开关（应为 关）
SORT_DIRECTION = (1865, 160)      # 列表右上角 降序▼/升序▲ 区域（点击切换方向）
FILTER_LABEL = (1420, 172)        # 打开筛选弹窗
FILTER_RESET = (205, 932)         # 筛选「回到初始设定」
FILTER_STAR3 = (931, 333)         # 筛选 ★3
FILTER_OK = (1533, 928)           # 筛选「决定」
AUTO_CONF = (1590, 225)           # 自动配置ON/OFF 标签
AUTO_CONF_TOGGLE = (1175, 766)    # 推荐素材选择里的自动配置开关
AUTO_CONF_CLOSE = (1181, 928)
ENHANCE_MAT_AREA = (900, 320)     # 强化界面素材格区域（点击打开素材列表）
MAT_DECIDE = (1677, 977)          # 素材列表「决定」
ENHANCE_BTN = (1647, 972)         # 强化界面「强化」
PICK_BTN = (230, 790)             # 强化主界面「点击选择」

_ocr = RapidOCR()
_log_fp = None


def log(msg: str) -> None:
    line = f"[{datetime.now().strftime('%H:%M:%S')}] {msg}"
    print(line, flush=True)
    if _log_fp:
        _log_fp.write(line + "\n")
        _log_fp.flush()


# ---------------------------------------------------------------------------
# ADB / OCR 基础
# ---------------------------------------------------------------------------
def adb_bytes(*args: str, timeout: int = 30) -> bytes:
    cmd = [ADB, "-s", SERIAL, *args]
    last = None
    for attempt in range(3):
        try:
            p = subprocess.run(cmd, capture_output=True, timeout=timeout)
            if p.returncode != 0:
                last = RuntimeError(f"adb failed: {' '.join(args)}: {p.stderr.decode('utf-8', 'ignore')}")
            else:
                return p.stdout
        except subprocess.TimeoutExpired:
            last = RuntimeError(f"adb timeout: {' '.join(args)}")
        if attempt < 2:
            time.sleep(1.0)
    raise last or RuntimeError("adb failed")


def shot() -> Image.Image:
    """截图并校验 PNG；adb 偶发返回空/截断数据时重试，并自动重连 MuMu loopback。"""
    last = None
    for attempt in range(6):
        try:
            data = adb_bytes("exec-out", "screencap", "-p")
            if data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) > 60_000:
                img = Image.open(io.BytesIO(data))
                img.load()
                return img.convert("RGB")
            last = RuntimeError(f"screenshot 数据异常：{len(data)} bytes")
        except Exception as e:
            last = e
        if attempt == 2:
            try:
                subprocess.run([ADB, "connect", "127.0.0.1:16384"], capture_output=True, timeout=8)
            except Exception:
                pass
        time.sleep(0.8)
    raise last or RuntimeError("screenshot failed")


def adb_input(*args: str, retries: int = 5) -> None:
    last = None
    for i in range(retries):
        try:
            adb_bytes("shell", "input", *args)
            return
        except RuntimeError as e:
            last = e
            if "INJECT_EVENTS" in str(e) and i < retries - 1:
                time.sleep(1.0)
                continue
            raise
    if last:
        raise last


def tap(x: int, y: int, wait: float = 0.6) -> None:
    adb_input("tap", str(int(x)), str(int(y)))
    time.sleep(wait)


def swipe(x1: int, y1: int, x2: int, y2: int, dur: int = 500, wait: float = 1.0) -> None:
    adb_input("swipe", str(int(x1)), str(int(y1)), str(int(x2)), str(int(y2)), str(int(dur)))
    time.sleep(wait)


def keyevent(code: int, wait: float = 0.6) -> None:
    adb_input("keyevent", str(code))
    time.sleep(wait)


def ocr_boxes(img: Image.Image, scale: float = 1.0):
    """OCR 整张图并返回框列表（原图坐标）。直接把 BGR ndarray 交给 RapidOCR，不落盘。"""
    im = img
    if scale != 1.0:
        im = img.resize((int(img.width * scale), int(img.height * scale)), Image.LANCZOS)
    arr = np.ascontiguousarray(np.asarray(im)[:, :, ::-1])
    res, _ = _ocr(arr)
    out = []
    if res:
        for box, text, score in res:
            xs = [p[0] / scale for p in box]
            ys = [p[1] / scale for p in box]
            x0, y0 = int(min(xs)), int(min(ys))
            out.append({
                "text": str(text).strip(),
                "x": x0, "y": y0,
                "w": int(max(xs) - x0), "h": int(max(ys) - y0),
                "cx": int((min(xs) + max(xs)) / 2),
                "cy": int((min(ys) + max(ys)) / 2),
                "score": float(score),
            })
    return out


def texts(boxes) -> str:
    return " ".join(b["text"] for b in boxes)


def find_box(boxes, sub):
    for b in boxes:
        if sub in b["text"]:
            return b
    return None


def tap_box(b, wait=0.6):
    tap(b["cx"], b["cy"], wait)


def norm(s: str) -> str:
    return re.sub(r"[\s\u3000]+", "", s or "")


# ---------------------------------------------------------------------------
# 锁定/装备中 识别（OCR + 锁形图标模板双保险）
# ---------------------------------------------------------------------------
LOCK_SCORE_TH = 0.60
LOCK_SEARCH = {                      # 相对 tile 文本左上角的锁形图标搜索窗 (dx0, dx1, dy0, dy1)
    "target": (-110, -40, 30, 115),      # 7 列小卡（对象列表）
    "material": (-110, -40, 45, 125),    # 6 列大卡（素材列表）
}
_LOCK_TPL_CACHE = {}


def _lock_template(layout: str):
    if layout not in _LOCK_TPL_CACHE:
        tpl = None
        p = CALIB_DIR / f"lock_tpl_{layout}.png"
        try:
            if p.exists():
                tpl = cv2.imdecode(np.fromfile(str(p), dtype=np.uint8), cv2.IMREAD_GRAYSCALE)
            else:
                # 兼容只分发文本的仓库：同目录下 lock_tpl_<layout>.png.b64（Base64 文本）
                b64 = CALIB_DIR / f"lock_tpl_{layout}.png.b64"
                if b64.exists():
                    raw = base64.b64decode(b64.read_text(encoding="ascii"))
                    tpl = cv2.imdecode(np.frombuffer(raw, dtype=np.uint8), cv2.IMREAD_GRAYSCALE)
        except Exception:
            tpl = None
        _LOCK_TPL_CACHE[layout] = tpl
    return _LOCK_TPL_CACHE[layout]


def has_lock_icon(gray, tile, layout: str) -> bool:
    tpl = _lock_template(layout)
    if tpl is None:
        return False
    dx0, dx1, dy0, dy1 = LOCK_SEARCH[layout]
    x0 = max(0, tile["x"] + dx0); x1 = min(gray.shape[1], tile["x"] + dx1)
    y0 = max(0, tile["y"] + dy0); y1 = min(gray.shape[0], tile["y"] + dy1)
    roi = gray[y0:y1, x0:x1]
    if roi.shape[0] < tpl.shape[0] or roi.shape[1] < tpl.shape[1]:
        return False
    try:
        res = cv2.matchTemplate(roi, tpl, cv2.TM_CCOEFF_NORMED)
    except Exception:
        return False
    return float(res.max()) >= LOCK_SCORE_TH


def parse_list_tiles(boxes, img, is_material=False):
    """从 OCR 结果 + 锁形图标解析卡片 tile：x,y,level,cap,locked,equipped。"""
    tiles = []
    lock_boxes = [b for b in boxes if "锁定中" in b["text"]]
    for b in boxes:
        m = re.search(r"等级\s*(\d+)\s*/\s*(\d+)", norm(b["text"]))
        if not m:
            continue
        tx, ty = b["x"], b["y"]
        locked = False
        for lb in lock_boxes:
            if (tx - 100) <= lb["cx"] <= (tx + 260) and (ty - 4) <= lb["cy"] <= (ty + 170):
                locked = True
                break
        equipped = False
        for eb in boxes:
            s = norm(eb["text"])
            if "装备中" in s or "卸除" in s:
                if (tx - 90) <= eb["cx"] <= (tx + 170) and (ty + 40) <= eb["cy"] <= (ty + 230):
                    equipped = True
                    break
        tiles.append({
            "x": tx, "y": ty, "level": int(m.group(1)), "cap": int(m.group(2)),
            "locked": locked, "equipped": equipped,
        })
    tiles.sort(key=lambda t: (round(t["y"] / 30), t["x"]))
    if tiles:
        try:
            gray = cv2.cvtColor(np.asarray(img), cv2.COLOR_RGB2GRAY)
            layout = "material" if is_material else "target"
            for t in tiles:
                if not t["locked"] and has_lock_icon(gray, t, layout):
                    t["locked"] = True
        except Exception:
            pass
    return tiles


# ---------------------------------------------------------------------------
# 卡面模板匹配（同名判定）
# ---------------------------------------------------------------------------
def extract_template(img, tile):
    """截取对象列表小卡内部（170x149 灰度块）作为同名模板。"""
    arr = np.asarray(img)
    tx, ty = tile["x"], tile["y"]
    dx, dy, w, h = TGT_TPL_BOX
    return cv2.cvtColor(arr[ty + dy:ty + dy + h, tx + dx:tx + dx + w], cv2.COLOR_RGB2GRAY)


def prep_mat_template(tpl):
    """把小卡模板缩放到素材列表大卡的尺寸（196x171）。"""
    _, _, w, h = MAT_TPL_BOX
    return cv2.resize(tpl, (w, h), interpolation=cv2.INTER_CUBIC)


def _roi_match(gray, tpl, x, y, margin=8) -> float:
    """在 (x,y) 附近 ±margin 的小窗口内做模板匹配，返回最高 NCC。"""
    th, tw = tpl.shape[:2]
    x0 = max(0, x - margin); y0 = max(0, y - margin)
    x1 = min(gray.shape[1], x + tw + margin); y1 = min(gray.shape[0], y + th + margin)
    if x1 - x0 < tw or y1 - y0 < th:
        return 0.0
    roi = gray[y0:y1, x0:x1]
    res = cv2.matchTemplate(roi, tpl, cv2.TM_CCOEFF_NORMED)
    return float(res.max())


def target_match(gray, tile, tpl) -> float:
    """对象列表内：某 tile 与模板(小卡尺寸)的相似度。"""
    dx, dy, _, _ = TGT_TPL_BOX
    return _roi_match(gray, tpl, tile["x"] + dx, tile["y"] + dy, margin=TGT_SEARCH_MARGIN)


def material_match(gray, tile, tpl_m) -> float:
    """素材列表内：某 tile 与模板(大卡尺寸)的相似度。未锁定同卡≈0.90；锁定灰化≈0.56；异卡≤0.45。"""
    dx, dy, _, _ = MAT_TPL_BOX
    return _roi_match(gray, tpl_m, tile["x"] + dx, tile["y"] + dy, margin=MAT_SEARCH_MARGIN)


def tpl_similarity(a, b) -> float:
    """两个小卡模板是否同卡（缩到 32x28 后算 NCC；同卡≈1.0）。"""
    if a is None or b is None:
        return 0.0
    aa = cv2.resize(a, (32, 28)).astype(np.float32)
    bb = cv2.resize(b, (32, 28)).astype(np.float32)
    aa -= aa.mean(); bb -= bb.mean()
    d = float(np.sqrt((aa ** 2).sum() * (bb ** 2).sum()))
    if d < 1e-6:
        return 0.0
    return float((aa * bb).sum() / d)


# ---------------------------------------------------------------------------
# 界面状态读取
# ---------------------------------------------------------------------------
def _value_right(boxes, label_box):
    """在同一行右侧找数值框。"""
    if label_box is None:
        return None
    cands = [b for b in boxes
             if b["x"] > label_box["x"] + label_box["w"] - 5
             and abs(b["cy"] - label_box["cy"]) <= 35
             and re.search(r"[\d,，]", b["text"])]
    if not cands:
        return None
    cands.sort(key=lambda b: b["x"])
    s = cands[0]["text"].replace(",", "").replace("，", "")
    m = re.search(r"\d+", s)
    return int(m.group()) if m else None


def read_enhance_screen():
    """读取强化界面：目标名称、等级、自动配置状态、QP 持有/所需。"""
    img = shot()
    boxes = ocr_boxes(img)
    t = texts(boxes)
    info = {"raw": t, "name": "", "level": None, "cap": None, "auto": None,
            "qp_held": None, "qp_cost": None,
            "is_enhance": ("自动配置" in t and "强化用素材" in t and "点击选择" not in t
                           and "请先选择想要强化的概念礼装" not in t)}
    for b in boxes:
        if 820 <= b["cy"] <= 1000 and b["x"] < 620 and len(norm(b["text"])) >= 2:
            s = norm(b["text"])
            if any(k in s for k in ("概念礼装", "攻击", "生命", "点击", "强化", "等级")):
                continue
            if "+" in s or "％" in s or "%" in s:
                continue
            info["name"] = s
            break
    if info["is_enhance"]:
        m = re.search(r"(\d+)\s*/\s*(\d+)", t)
        if m:
            info["level"], info["cap"] = int(m.group(1)), int(m.group(2))
    if "自动配置ON" in t:
        info["auto"] = True
    elif "自动配置OFF" in t:
        info["auto"] = False
    info["qp_held"] = _value_right(boxes, find_box(boxes, "持有量子"))
    info["qp_cost"] = _value_right(boxes, find_box(boxes, "强化所需量子"))
    return info, boxes, img


def read_mat_counter(boxes):
    """读素材列表头部「已选中：N/20」。"""
    t = texts(boxes)
    m = re.search(r"已选中[：:]?\s*(\d+)\s*/\s*(\d+)", t)
    if m:
        return int(m.group(1)), int(m.group(2))
    b = find_box(boxes, "已选中")
    if b:
        for x in boxes:
            mm = re.match(r"(\d+)\s*/\s*(\d+)", norm(x["text"]))
            if mm and abs(x["y"] - b["y"]) < 80:
                return int(mm.group(1)), int(mm.group(2))
    return None, None


def is_target_list(boxes) -> bool:
    t = texts(boxes)
    if "请选择作为强化素材" in t:
        return False
    return "持有概念礼装" in t and ("顺序" in t or "筛选" in t or "降序" in t or "升序" in t)


# ---------------------------------------------------------------------------
# 页面导航
# ---------------------------------------------------------------------------
def _page_diff(a: Image.Image, b: Image.Image) -> float:
    return float(np.abs(np.asarray(a.resize((96, 54)), dtype=float) -
                        np.asarray(b.resize((96, 54)), dtype=float)).mean())


def scroll_list_to_top():
    """列表滚到顶；返回顶部的截图（可直接复用给 OCR）。"""
    after = shot()
    for _ in range(30):
        before = after
        swipe(900, 400, 900, 900, 200, 0.30)
        after = shot()
        if _page_diff(before, after) < 1.5:
            break
    return after


def scroll_delta(before: Image.Image, after: Image.Image):
    """估计两次截图间列表上滚像素数；失败返回 None。"""
    a = cv2.cvtColor(np.asarray(before), cv2.COLOR_RGB2GRAY).astype(np.float32)
    b = cv2.cvtColor(np.asarray(after), cv2.COLOR_RGB2GRAY).astype(np.float32)
    tpl = a[350:650, 200:1500]
    res = cv2.matchTemplate(b, tpl, cv2.TM_CCOEFF_NORMED)
    _, mx, _, ml = cv2.minMaxLoc(res)
    if mx < 0.75:
        return None
    return 350 - ml[1]


def _find_ce_entry(boxes):
    return find_box(boxes, "概念礼装强化") or find_box(boxes, "概念礼装")


def enter_target_list():
    """从任意界面进入「概念礼装强化对象列表」，返回列表页 OCR boxes。"""
    for _ in range(18):
        boxes = ocr_boxes(shot())
        t = texts(boxes)
        if "请选择作为强化素材" in t:
            b = find_box(boxes, "关闭")
            if b:
                tap_box(b, 1.6)
                continue
            keyevent(4, 1.4)
            continue
        if is_target_list(boxes):
            return boxes
        if "自动配置" in t and ("重新选择" in t or "想要强化的概念礼装" in t):
            b = find_box(boxes, "重新选择")
            if b:
                tap_box(b, 1.7)
                continue
            tap(*PICK_BTN, wait=1.7)
            continue
        if "点击选择" in t or "请先选择想要强化的概念礼装" in t:
            tap(*PICK_BTN, wait=1.7)
            continue
        if "终端" in t and "菜单" in t and "编队" not in t:
            b = find_box(boxes, "菜单")
            if b:
                tap_box(b, 1.4)
                continue
        if "编队" in t and ("召唤" in t or "个人空间" in t):
            cand = [b for b in boxes if norm(b["text"]) == "强化"]
            b = cand[0] if cand else find_box(boxes, "强化")
            if b:
                tap_box(b, 1.5)
                continue
        if "从者强化" in t or "灵基再临" in t or "概念礼装强化" in t:
            b = _find_ce_entry(boxes)
            if b:
                tap_box(b, 2.0)
                continue
            swipe(1500, 800, 1500, 300, 400, 0.8)
            b = _find_ce_entry(ocr_boxes(shot()))
            if b:
                tap_box(b, 2.0)
                continue
        keyevent(4, 1.1)
    raise RuntimeError("无法进入概念礼装强化对象列表")


# ---------------------------------------------------------------------------
# 筛选 / 排序 设置
# ---------------------------------------------------------------------------
def probe_star_states(img: Image.Image):
    a = np.asarray(img)
    out = {}
    for star, (x0, x1) in {5: (280, 460), 4: (560, 740), 3: (840, 1020), 2: (1120, 1300), 1: (1400, 1580)}.items():
        try:
            box_px = a[290:390, x0:x1]
            mean = box_px.mean(axis=(0, 1))
            sat = float((box_px.max(axis=2) - box_px.min(axis=2)).mean())
            out[star] = (mean, sat)
        except Exception:
            out[star] = (np.zeros(3), 0.0)
    return out


def is_highlighted(stat):
    mean, sat = stat
    return sat < 40 and float(mean.mean()) > 140


def set_star3_filter():
    """筛选 → 回到初始设定 → 只选 ★3 → 决定（带高亮校验）。"""
    tap(*FILTER_LABEL, wait=1.4)
    boxes = ocr_boxes(shot())
    if "筛选设定" not in texts(boxes):
        tap(*FILTER_LABEL, wait=1.2)
        boxes = ocr_boxes(shot())
        if "筛选设定" not in texts(boxes):
            raise RuntimeError("未能打开筛选设定弹窗")
    tap(*FILTER_RESET, wait=0.7)
    b = find_box(boxes, "★3")
    tap(b["cx"] if b else FILTER_STAR3[0], b["cy"] if b else FILTER_STAR3[1], wait=0.6)
    img = shot()
    st = probe_star_states(img)
    if not is_highlighted(st[3]):
        tap(FILTER_STAR3[0], FILTER_STAR3[1], wait=0.6)
        img = shot()
        st = probe_star_states(img)
    if not is_highlighted(st[3]):
        raise RuntimeError("无法确认 ★3 筛选已选中")
    tap(*FILTER_OK, wait=1.5)
    time.sleep(0.5)
    if "筛选设定" in texts(ocr_boxes(shot())):
        raise RuntimeError("筛选弹窗未关闭")


def _toggle_on(img: Image.Image, xy) -> bool:
    """排序弹窗里开关是否处于「开」（开=亮蓝圆钮，关=灰黑圆钮）。"""
    a = np.asarray(img).astype(np.int32)
    cx, cy = xy
    reg = a[max(0, cy - 25):cy + 25, max(0, cx - 25):cx + 25]
    return float((reg[:, :, 2] - reg[:, :, 0]).mean()) > 40


def ensure_sort_and_toggles():
    """排序设为 持有数顺序 + 降序，并关闭「智能筛选」「选择排序」两个排序开关。"""
    last_err = ""
    for _ in range(4):
        tap(*SORT_LABEL, wait=1.3)
        db = ocr_boxes(shot())
        dt = texts(db)
        if not any(k in dt for k in ("等级顺序", "持有数顺序", "稀有度顺序")):
            c = find_box(db, "取消")
            if c:
                tap_box(c, 0.8)
            else:
                keyevent(4, 0.8)
            time.sleep(0.4)
            last_err = "排序弹窗未打开"
            continue
        tap(*SORT_DIALOG_HOLD, wait=0.6)        # 选「持有数顺序」
        img = shot()
        for _i in range(2):
            any_on = False
            for xy in SORT_TOGGLES:
                if _toggle_on(img, xy):
                    tap(xy[0], xy[1], wait=0.5)
                    any_on = True
            if not any_on:
                break
            img = shot()
        if any(_toggle_on(img, xy) for xy in SORT_TOGGLES):
            log("  [警告] 排序开关「智能筛选/选择排序」未能全部关闭")
        tap(*SORT_DIALOG_OK, wait=1.4)
        t2 = texts(ocr_boxes(shot()))
        if "持有数顺序" in t2 and "降序" in t2:
            return
        if "持有数顺序" in t2 and "升序" in t2:
            tap(*SORT_DIRECTION, wait=1.0)
            if "降序" in texts(ocr_boxes(shot())):
                return
            last_err = "方向切换失败"
        else:
            last_err = "排序设置未生效"
    raise RuntimeError(f"无法设置排序：持有数顺序+降序（{last_err}）")


def ensure_sorted_owned_desc(boxes=None) -> bool:
    """只做检查（不点弹窗）：当前列表是否 持有数顺序+降序。"""
    if boxes is None:
        boxes = ocr_boxes(shot())
    t = texts(boxes)
    return ("持有数顺序" in t) and ("降序" in t)


def setup_and_enter():
    """进入对象列表 → 确保排序正确(开关关) → 确保 ★3 筛选。"""
    enter_target_list()
    ensure_sort_and_toggles()
    set_star3_filter()


# ---------------------------------------------------------------------------
# 对象列表：找候选 + 数同名持有数
# ---------------------------------------------------------------------------
def find_first_candidate(skip_tpls):
    """从对象列表顶部开始，找第一张可处理（未锁定、非经验值礼装、未在 skip 里）的卡。
    返回 (tile, tpl, img)。"""
    img = scroll_list_to_top()
    stagnant = 0
    for page in range(MAX_PAGES):
        boxes = ocr_boxes(img)
        tiles = parse_list_tiles(boxes, img, is_material=False)
        for t in tiles:
            if t["cap"] == 1:
                continue          # 经验值礼装（等级上限 1）
            if t["locked"]:
                continue
            tpl = extract_template(img, t)
            if tpl.size == 0 or float(tpl.std()) < 5:
                continue
            if any(tpl_similarity(tpl, s) >= 0.90 for s in skip_tpls):
                continue
            return t, tpl, img
        before = img
        swipe(900, 950, 900, 480, 420, 1.0)
        img = shot()
        if _page_diff(before, img) < 2.0:
            stagnant += 1
            if stagnant >= 2:
                break
        else:
            stagnant = 0
    return None, None, None


def _page_peaks(gray, tpl, area, th, nms_x, nms_y):
    """整页模板匹配（约 16ms/页）：返回所有 ≥th 的峰值 {x,y,score}（模板左上角坐标）。"""
    x0, y0, x1, y1 = area
    sub = gray[y0:y1, x0:x1]
    h, w = tpl.shape[:2]
    if sub.shape[0] <= h or sub.shape[1] <= w:
        return []
    res = cv2.matchTemplate(sub, tpl, cv2.TM_CCOEFF_NORMED)
    peaks = []
    rr = res.copy()
    while True:
        _mn, mx, _ml, ml = cv2.minMaxLoc(rr)
        if mx < th:
            break
        peaks.append({"x": int(ml[0] + x0), "y": int(ml[1] + y0), "score": float(mx)})
        rx0 = max(0, ml[0] - nms_x); rx1 = min(rr.shape[1], ml[0] + nms_x + 1)
        ry0 = max(0, ml[1] - nms_y); ry1 = min(rr.shape[0], ml[1] + nms_y + 1)
        rr[ry0:ry1, rx0:rx1] = -1.0
    return peaks


def count_group_in_target_list(img, tpl, tile):
    """在对象列表里数同名组的总数（含锁定副本与候选自身）。
    整页模板匹配逐页扫（不依赖 OCR tile 框，避免漏检/坐标抖动）；从候选所在页出发：
    先向上滚到组首，再向下滚数到组尾；跨页用 scroll_delta 换算绝对 y 并容差去重。
    返回 (总数, 其中锁定数)。"""
    cum = 0.0
    seen = []          # [(x, abs_y)]
    locked_n = 0

    def collect(page_img):
        nonlocal locked_n
        g = cv2.cvtColor(np.asarray(page_img), cv2.COLOR_RGB2GRAY)
        hits = 0
        for p in _page_peaks(g, tpl, TGT_SCAN_AREA, TH_TARGET, 60, 90):
            ay = p["y"] + cum
            if any(abs(p["x"] - sx) < 30 and abs(ay - sy) < 30 for sx, sy in seen):
                continue
            seen.append((p["x"], ay))
            hits += 1
            # 对象列表 tile 锚点：peak = OCR「等级」框 + (-52, -5)
            if has_lock_icon(g, {"x": p["x"] + 52, "y": p["y"] + 5}, "target"):
                locked_n += 1
        return hits

    collect(img)
    # 向上滚到组首
    cur = img
    for _ in range(8):
        before = cur
        swipe(900, 430, 900, 890, 420, 0.9)
        cur = shot()
        if _page_diff(before, cur) < 1.8:
            break
        d = scroll_delta(cur, before)      # 内容下移量 → cum 减小
        if d:
            cum -= d
        if collect(cur) == 0:
            break
    # 向下滚数到组尾
    for _ in range(8):
        before = cur
        swipe(900, 950, 900, 480, 420, 0.9)
        cur = shot()
        if _page_diff(before, cur) < 1.8:
            break
        d = scroll_delta(before, cur)
        if d:
            cum += d
        if collect(cur) == 0 and cum > 80:
            break
    return len(seen), locked_n


# ---------------------------------------------------------------------------
# 强化素材列表相关
# ---------------------------------------------------------------------------
def ensure_auto_conf_off() -> bool:
    info, boxes, img = read_enhance_screen()
    if info["auto"] is False:
        return True
    if info["auto"] is None:
        return False
    tap(*AUTO_CONF, wait=1.2)
    dboxes = ocr_boxes(shot())
    if "推荐素材选择" in texts(dboxes):
        if any(b["text"] == "开" for b in dboxes):
            tap(*AUTO_CONF_TOGGLE, wait=0.7)
        close = find_box(dboxes, "关闭")
        if close:
            tap_box(close, 1.2)
        else:
            tap(*AUTO_CONF_CLOSE, wait=1.2)
    info, boxes, img = read_enhance_screen()
    return info["auto"] is False


def open_material_list():
    """在强化界面打开素材列表（自动配置若非 OFF 会先关掉）。"""
    ensure_auto_conf_off()
    tap(*ENHANCE_MAT_AREA, wait=1.8)
    boxes = ocr_boxes(shot())
    if "请选择作为强化素材的概念礼装" not in texts(boxes):
        time.sleep(0.9)
        boxes = ocr_boxes(shot())
        if "请选择作为强化素材的概念礼装" not in texts(boxes):
            raise RuntimeError("未能打开强化素材列表")
    return boxes


def ensure_material_star3_filter():
    """素材列表筛选 ★3。"""
    tap(*FILTER_LABEL, wait=1.4)
    boxes = ocr_boxes(shot())
    if "筛选设定" not in texts(boxes):
        time.sleep(0.7)
        boxes = ocr_boxes(shot())
    if "筛选设定" not in texts(boxes):
        tap(1418, 171, wait=1.4)
        boxes = ocr_boxes(shot())
    if "筛选设定" not in texts(boxes):
        raise RuntimeError("未能打开素材筛选设定")
    tap(*FILTER_RESET, wait=0.7)
    b = find_box(boxes, "★3")
    tap(b["cx"] if b else FILTER_STAR3[0], b["cy"] if b else FILTER_STAR3[1], wait=0.6)
    img = shot()
    st = probe_star_states(img)
    if not is_highlighted(st[3]):
        tap(FILTER_STAR3[0], FILTER_STAR3[1], wait=0.6)
        img = shot()
        st = probe_star_states(img)
    if not is_highlighted(st[3]):
        raise RuntimeError("素材筛选 ★3 未确认")
    tap(*FILTER_OK, wait=1.5)
    time.sleep(0.4)


TGT_SCAN_AREA = (80, 240, 1520, 1020)   # 对象列表卡片区域 x0,y0,x1,y1（整页匹配范围）
MAT_SCAN_AREA = (80, 240, 1520, 1020)   # 素材列表卡片区域 x0,y0,x1,y1（整页匹配范围）
MAT_PEAK_TH = 0.58                        # 整页匹配峰值阈值：未锁同卡无横幅≈0.90+，带「突破极限」横幅≈0.65-0.69，锁定灰化≈0.53，异卡≤0.45
PEAK_NMS_X = 70                           # 峰值非极大值抑制半径（列距≈235px，行距≈249px）
PEAK_NMS_Y = 100
MAT_MAX_PAGES = 16                        # 素材列表单轮扫描页数上限（防止预期计数偏差时扫完全部 60+ 页）


def find_material_peaks(gray, tpl_m):
    """素材列表整页模板匹配：返回所有同名卡片峰 {x,y,score}（x,y 为模板左上角，对应 OCR 锚点 (tx-58, ty-3)）。
    一次 matchTemplate 仅约 16ms（相较逐 tile 裁剪匹配快 ~50 倍）。"""
    peaks = _page_peaks(gray, tpl_m, MAT_SCAN_AREA, MAT_PEAK_TH, PEAK_NMS_X, PEAK_NMS_Y)
    peaks.sort(key=lambda p: (round(p["y"] / 40), p["x"]))
    return peaks


def select_same_name_materials(tpl_m, expected=0):
    """扫描素材列表（与排序无关），选中所有同名且可选（未锁定/未装备中）的礼装。
    逐页整页模板匹配（~16ms/页），仅命中页才做 OCR（读已选中计数 / 卸除 / 等级）；
    跨页用 scroll_delta 换算绝对 y 并容差去重。每页批量点击后核对「已选中」，不符则逐张校验。
    expected>0 时：已找到的可选同名数达到预期上限（持有数-自身-锁定数）即提前结束扫描。
    返回 stats: matched / locked / equipped / selected / pages
    """
    stats = {"matched": 0, "locked": 0, "equipped": 0, "selected": 0, "pages": 0}
    if expected == 0:
        log("  [素材] 对象列表已数清：除自身外没有未锁定的同名副本，跳过素材扫描")
        return stats
    img = scroll_list_to_top()
    seen = []          # (x, abs_y)
    cum = 0.0
    stagnant = 0
    total_sel = None
    for page in range(MAT_MAX_PAGES):
        stats["pages"] += 1
        gray = cv2.cvtColor(np.asarray(img), cv2.COLOR_RGB2GRAY)
        peaks = find_material_peaks(gray, tpl_m)
        fresh = []
        for p in peaks:
            ay = p["y"] + cum
            if any(abs(p["x"] - sx) < 40 and abs(ay - sy) < 45 for sx, sy in seen):
                continue
            seen.append((p["x"], ay))
            fresh.append(p)
        if fresh:
            boxes = ocr_boxes(img)
            cur_sel, _ = read_mat_counter(boxes)
            if cur_sel is not None:
                total_sel = cur_sel
            todo = []
            for p in fresh:
                # 锚点换算：peak = OCR「等级」框左上角 + (MAT_TPL_BOX[0], MAT_TPL_BOX[1]) = (tx-58, ty-3)
                tx, ty = p["x"] + 58, p["y"] + 3
                stats["matched"] += 1
                if has_lock_icon(gray, {"x": tx, "y": ty}, "material"):
                    stats["locked"] += 1
                    continue
                cx, cy = p["x"] + 98, p["y"] + 78      # 卡片点击点（模板中心偏下，避开叠加横幅）
                equipped = any(
                    ("卸除" in norm(b["text"]) or "装备中" in norm(b["text"]))
                    and abs(b["cx"] - cx) <= 85 and abs(b["cy"] - cy) <= 75
                    for b in boxes
                )
                if equipped:
                    stats["equipped"] += 1
                    continue
                todo.append((p, cx, cy))
            space = MAX_SELECT - (total_sel or 0)
            if todo and space > 0:
                pick = todo[:space]
                for _p, cx, cy in pick:
                    tap(cx, cy, wait=0.30)
                time.sleep(0.3)
                after_boxes = ocr_boxes(shot())
                new_sel, _ = read_mat_counter(after_boxes)
                if new_sel is not None and cur_sel is not None and (new_sel - cur_sel) >= len(pick) - 1:
                    stats["selected"] += new_sel - cur_sel
                    total_sel = new_sel
                    log(f"  [素材] 第{page + 1}页 点选 {len(pick)} 张同名：已选中 {cur_sel}→{new_sel}")
                else:
                    log(f"  [素材] 第{page + 1}页 批量点选核对不符（{cur_sel}→{new_sel}，点 {len(pick)} 张），逐张校验")
                    cur = new_sel if new_sel is not None else cur_sel
                    for p, cx, cy in pick:
                        tap(cx, cy, wait=0.35)
                        ns, _ = read_mat_counter(ocr_boxes(shot()))
                        if ns is not None and cur is not None and ns > cur:
                            stats["selected"] += 1
                            log(f"  [素材] 已选 匹配={p['score']:.2f}（已选中 {ns}）")
                            cur = ns
                        else:
                            if ns is not None:
                                cur = ns
                            log(f"  [素材] 未能选中 匹配={p['score']:.2f}")
                    total_sel = cur if cur is not None else total_sel
            if (total_sel or 0) >= MAX_SELECT:
                log("  [素材] 已选中达到 20 上限，结束本轮选择")
                break
            found_selectable = stats["matched"] - stats["locked"] - stats["equipped"]
            if expected > 0 and found_selectable >= expected:
                log(f"  [素材] 已找齐预期同名 {found_selectable}/{expected} 张，提前结束扫描")
                break
        before = img
        swipe(900, 950, 900, 480, 420, 0.5)
        img = shot()
        if _page_diff(before, img) < 2.0:
            stagnant += 1
            if stagnant >= 2:
                break
        else:
            stagnant = 0
            d = scroll_delta(before, img)
            if d:
                cum += d
    log(f"  [素材] 扫描 {stats['pages']} 页：同名 {stats['matched']}（锁定 {stats['locked']} 装备中 {stats['equipped']}），已选 {stats['selected']}")
    return stats


# ---------------------------------------------------------------------------
# 强化流程
# ---------------------------------------------------------------------------
def handle_confirm_dialog():
    """处理强化确认弹窗（普通 / 滑块确认）。返回 'ok' / 'stop' / 'unknown'。"""
    boxes = ocr_boxes(shot())
    t = texts(boxes)
    if "不足" in t:
        log(f"[停止] 强化资源不足：{t[:80]}")
        return "stop"
    if "滑动" in t:
        for _ in range(3):
            swipe(535, 780, 1300, 780, 2000, 1.0)
            if "滑动" not in texts(ocr_boxes(shot())):
                break
        boxes = ocr_boxes(shot())
    dec = find_box(boxes, "决定") or find_box(boxes, "确认") or find_box(boxes, "确定")
    if dec:
        tap_box(dec, 1.4)
        return "ok"
    log("[警告] 未找到强化确认按钮")
    return "unknown"


def wait_result_screen(polls: int = 20):
    """轮询等待强化结果画面。返回 (boxes, text, ok)。"""
    rb, rt = [], ""
    for _ in range(polls):
        time.sleep(0.5)
        rb = ocr_boxes(shot())
        rt = texts(rb)
        if ("强化结果" in rt or "SUCCESS" in rt or "大成功" in rt or "成功" in rt
                or "等级提升" in rt or "请点击游戏界面" in rt):
            return rb, rt, True
    return rb, rt, False


def main():
    global _log_fp, MAX_PAGES
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true", help="只统计并打印，不实际选中/强化")
    ap.add_argument("--limit", type=int, default=0, help="最多处理多少个礼装种类（0=不限）")
    ap.add_argument("--max-pages", type=int, default=MAX_PAGES)
    args = ap.parse_args()
    MAX_PAGES = args.max_pages

    _log_fp = open(LOG_DIR / f"ce_run_{datetime.now().strftime('%Y%m%d_%H%M%S')}.log", "w", encoding="utf-8")
    log(f"FGO 概念礼装自动强化开始 | serial={SERIAL} dry_run={args.dry_run} limit={args.limit}")
    log("规则：★3 · 持有数顺序(降序) · 智能筛选/选择排序=关 · 同名互喂(喂完为止) · 数量>4 · 锁定/装备不作素材 · QP不足停止")

    setup_and_enter()
    mat_filter_done = False
    skip_tpls = []
    handled = 0

    while True:
        if args.limit and handled >= args.limit:
            log(f"达到 limit={args.limit}，停止")
            break
        tile, tpl, src_img = find_first_candidate(skip_tpls)
        if tile is None or src_img is None:
            log("对象列表中没有更多可处理的 ★3 礼装，结束。")
            break
        log(f"候选礼装：排序最前的未锁定卡片 等级{tile['level']}/{tile['cap']}"
            + ("（装备中）" if tile.get("equipped") else ""))
        # 先在对象列表里数同名持有总数（含锁定副本与自身）
        cnt_held, cnt_locked = count_group_in_target_list(src_img, tpl, tile)
        log(f"  对象列表里数到同名持有数={cnt_held}（其中锁定 {cnt_locked}）")
        if cnt_held <= 4:
            log(f"排序最前的 ★3 礼装持有数={cnt_held} <= 4，按规则停止。")
            break
        if args.dry_run:
            log("  [dry-run] 不实际强化。跳过该礼装（避免死循环，仅看第一个）")
            break
        # 数完已滚动，重新定位候选（回到顶部重新找一次）
        tile, tpl, src_img = find_first_candidate(skip_tpls)
        if tile is None:
            log("  [警告] 重新定位候选失败，结束")
            break
        time.sleep(0.3)

        # 点击进入强化界面（失败重试；仍失败则跳过该礼装）
        info, ok = None, False
        for _attempt in range(3):
            tap(tile["x"] + 30, tile["y"] + 20, wait=2.0)
            for _ in range(3):
                info, _b, _i = read_enhance_screen()
                if info["is_enhance"]:
                    break
                time.sleep(0.5)
            if info["is_enhance"]:
                ok = True
                break
            time.sleep(0.4)
        if not ok:
            log("  [警告] 未能进入强化界面，跳过该候选")
            skip_tpls.append(tpl)
            try:
                enter_target_list()
            except Exception:
                pass
            continue
        log(f"  强化界面：名称={info['name'] or '?'} 等级={info['level']}/{info['cap']}")

        open_material_list()
        if not mat_filter_done:
            ensure_material_star3_filter()
            mat_filter_done = True
        tpl_m = prep_mat_template(tpl)

        # ---- 多轮：选素材 → 决定 → 强化 → 结果 → 继续喂 ----
        stop_all = False
        for rnd in range(MAX_ROUNDS):
            if rnd > 0:
                open_material_list()
            sel = select_same_name_materials(tpl_m, expected=max(0, cnt_held - 1 - cnt_locked))
            selectable = sel["matched"] - sel["equipped"] - sel["locked"]
            log(f"  第{rnd + 1}轮选中：selected={sel['selected']} / 素材列表里可喂同名={selectable}"
                f"（锁定 {sel['locked']} 装备中 {sel['equipped']}）")
            if sel["selected"] < 1:
                log("  没有可喂的同名未锁定素材，该礼装结束。")
                break
            dec_btn = find_box(ocr_boxes(shot()), "决定")
            if dec_btn:
                tap_box(dec_btn, 1.4)
            else:
                tap(*MAT_DECIDE, wait=1.4)
            info2, _b2, _i2 = read_enhance_screen()
            if not info2["is_enhance"]:
                log("  [警告] 确认素材后未回到强化界面，该礼装结束")
                break
            log(f"  强化前：QP持有={info2['qp_held']} 所需={info2['qp_cost']}")
            if info2["qp_held"] is not None and info2["qp_cost"] is not None and info2["qp_held"] < info2["qp_cost"]:
                log("[停止] QP 不足，停止。")
                stop_all = True
                break
            tap(*ENHANCE_BTN, wait=1.6)
            res = handle_confirm_dialog()
            if res == "stop":
                stop_all = True
                break
            if res != "ok":
                log("  [警告] 未找到强化确认按钮，该礼装结束")
                break
            rb, rt, got = wait_result_screen()
            if not got:
                log(f"  [警告] 未识别到强化结果：{rt[:80]}")
                break
            log("  强化执行成功")
            ok_btn = find_box(rb, "决定") or find_box(rb, "确定") or find_box(rb, "确认")
            if ok_btn:
                tap_box(ok_btn, 1.5)
            else:
                tap(960, 600, wait=1.5)
            time.sleep(0.4)
            aft = texts(ocr_boxes(shot()))
            if "请点击游戏界面" in aft or "强化结果" in aft or "SUCCESS" in aft:
                tap(960, 600, wait=1.5)
            info3, _b3, _i3 = read_enhance_screen()
            if not info3["is_enhance"]:
                log("  强化后已离开强化界面，该礼装结束")
                break
            if sel["selected"] >= selectable:
                log("  可喂素材已全部喂完（selected == 可喂数），该礼装结束")
                break
        handled += 1
        if stop_all:
            break
        try:
            boxes_back = enter_target_list()
            if not ensure_sorted_owned_desc(boxes_back):
                log("  [提示] 返回列表后排序头不符合预期，重新确认排序设置")
                ensure_sort_and_toggles()
        except Exception as e:
            log(f"[警告] 返回对象列表异常：{e}；尝试重新进入")
            try:
                setup_and_enter()
            except Exception as e2:
                log(f"[错误] 无法恢复到对象列表：{e2}")
                break

    log("结束。")
    if _log_fp:
        _log_fp.close()


if __name__ == "__main__":
    main()

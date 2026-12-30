#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
FGO 国服（B 服）追加技能自动强化脚本（MuMu 12 / 1920x1080）。

功能：
  - 默认只处理「追加技能强化」，目标 Lv.8；普通技能逻辑保留但默认不执行。
  - 只处理 ★1/★2/★3 从者，★4/★5 不进入。
  - 每次按技能页实际等级检查；素材/QP 足够才强化，不足跳过。
  - 追加槽未开放时按 1->5 顺序用从者币开放（每个 120），不够跳过。
  - processed.json 仅作历史记录，不作为跳过依据。

只通过 ADB 截图/点击操作 MuMu 模拟器，不读写游戏内存、不修改游戏文件。
"""

from __future__ import annotations

import argparse
import io
import json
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
from PIL import Image, ImageEnhance, ImageOps
from rapidocr_onnxruntime import RapidOCR

# ---------------------------------------------------------------------------
# 固定参数（1920x1080 MuMu 12，FGO 国服）
# ---------------------------------------------------------------------------
def _detect_adb() -> str:
    """优先 FGO_ADB 环境变量；否则找 PATH 和常见 MuMu 安装路径。"""
    env = os.environ.get("FGO_ADB")
    if env:
        return env
    candidates = [
        r"C:\Program Files\Netease\MuMuPlayer-12.0\shell\adb.exe",
        r"C:\Program Files\Netease\MuMu Player 12\shell\adb.exe",
        r"C:\Program Files\MuMu\MuMuPlayer\nx_main\adb.exe",
        r"C:\Program Files\MuMuPlayer-12.0\shell\adb.exe",
        shutil.which("adb"),
    ]
    for candidate in candidates:
        if candidate and os.path.exists(candidate):
            return candidate
    return "adb"


ADB = _detect_adb()


def _detect_serial() -> str:
    """MuMu 重启后设备序列号可能变化；优先选 MuMu 的 loopback/emulator 设备，避开真机。"""
    try:
        out = subprocess.check_output([ADB, "devices"], stderr=subprocess.DEVNULL, timeout=10)
        text = out.decode("utf-8", "replace")
        candidates = []
        for line in text.splitlines()[1:]:
            parts = line.split()
            if len(parts) >= 2 and parts[1] == "device":
                candidates.append(parts[0])
        for prefix in ("127.0.0.1:", "emulator-"):
            for serial in candidates:
                if serial.startswith(prefix):
                    return serial
        if candidates:
            return candidates[0]
    except Exception:
        pass
    return "emulator-5554"


SERIAL = os.environ.get("FGO_SERIAL") or _detect_serial()
TARGET_LEVEL = 8
COIN_COST = 120
SCREEN_W, SCREEN_H = 1920, 1080

BASE_DIR = Path(__file__).resolve().parent
LOG_DIR = BASE_DIR / "logs"
LOG_DIR.mkdir(exist_ok=True)
PROCESSED_PATH = BASE_DIR / "processed.json"
_processed = {}
_normal_top_row = 0

# 界面坐标（1920x1080）
MAIN_MENU_BTN = (1752, 978)
MAIN_ENHANCE_BTN = (682, 960)
ENHANCE_CLOSE_BTN = (150, 60)
SKILL_BACK_BTN = (160, 50)
SKILL_RESELECT_BTN = (374, 48)
LIST_CLOSE_BTN = (150, 60)
LIST_PICK_BTN = (230, 795)
SKILL_PANEL_X = [650, 1080, 1510]
APPEND_PANEL_X = [650, 960, 1200, 1470, 1740]
NORMAL_LIST_X = [250, 530, 810, 1095, 1375]
NORMAL_LIST_TOP_Y = 380
APPEND_CARD_Y = 400
ENHANCE_BTN = (1710, 1005)
CONFIRM_CANCEL = (665, 885)
CONFIRM_OK = (1260, 885)
UNLOCK_CANCEL = (665, 847)
UNLOCK_OK = (1260, 847)

# OCR 区域
LEVEL_REGION = (500, 430, 1400, 70)
MAT_REGION = (560, 780, 760, 140)
QP_REGION = (800, 940, 650, 120)
BOTTOM_RIGHT_REGION = (1500, 900, 420, 180)

_ocr = RapidOCR()
_log_fp = None


def log(msg: str) -> None:
    line = f"[{datetime.now().strftime('%H:%M:%S')}] {msg}"
    print(line, flush=True)
    if _log_fp:
        _log_fp.write(line + "\n")
        _log_fp.flush()


def load_processed() -> None:
    global _processed
    data = {}
    if PROCESSED_PATH.exists():
        try:
            data = json.loads(PROCESSED_PATH.read_text(encoding="utf-8"))
        except Exception:
            data = {}
    if not isinstance(data, dict):
        data = {}
    data.setdefault("normal", {})
    data.setdefault("append", {})
    data.setdefault("last_marker", None)
    _processed = data


def save_processed() -> None:
    tmp = PROCESSED_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(_processed, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, PROCESSED_PATH)


def normalize_name(name: str) -> str:
    import unicodedata

    s = unicodedata.normalize("NFKC", name or "")
    s = re.sub(r"[\s·・.．,，、\-—－]", "", s)
    return s


def _clean_identity_text(t: str) -> str:
    for w in ("生命值", "比命值", "攻击力", "比击力", "HP", "ATK", "等级", "技能", "解放", "所需", "从者", "强化"):
        t = t.replace(w, "")
    return t.strip()


def read_servant_identity(img: Image.Image):
    """从技能页左下角读职阶和从者名。返回 (class, name)。"""
    best = None
    for region in ((120, 850, 440, 115), (120, 860, 500, 110), (150, 860, 450, 150)):
        boxes = ocr_region(img, *region)
        if not boxes:
            continue
        boxes = [b for b in boxes if b["text"]]
        # 职阶行通常在 y≈863-885，名字行在 y≈934，下面的攻击力/生命值要排除
        class_boxes = [b for b in boxes if 850 <= b["y"] < 920]
        name_boxes = [b for b in boxes if 920 <= b["y"] <= 958]
        cls = _clean_identity_text("".join(b["text"] for b in sorted(class_boxes, key=lambda b: b["x"])))
        name = _clean_identity_text("".join(b["text"] for b in sorted(name_boxes, key=lambda b: b["x"])))
        if not name:
            # OCR 行位置有偏移时，兜底取名字行附近最靠下的框
            cand = [b for b in boxes if b["y"] <= 958 and not any(k in b["text"] for k in ("攻击力", "生命值", "强化", "从者"))]
            if cand:
                cand.sort(key=lambda b: b["y"])
                name = _clean_identity_text(cand[-1]["text"])
        if name and name != cls:
            if cls:
                return cls, name
            if best is None:
                best = (cls, name)
    return best if best else ("", "")


def read_servant_signature(img: Image.Image) -> str:
    """读技能页左下方的 HP/ATK 数字，用来区分同名/同职阶的不同从者（例如多个库丘林）。"""
    try:
        boxes = ocr_region(img, 60, 970, 600, 70)
    except Exception:
        return ""
    nums = []
    for b in sorted(boxes, key=lambda b: b["x"]):
        t = b["text"].replace(",", "").replace("，", "").replace(" ", "").strip()
        if re.fullmatch(r"\d{3,6}", t):
            nums.append(t)
    return "-".join(nums[:2])


def find_unload_markers(boxes):
    """返回当前列表里「卸除」的位置 [(visible_row, col, box)]。"""
    markers = []
    for b in boxes:
        if "卸除" not in b["text"]:
            continue
        cx = b["x"] + b["w"] / 2
        cy = b["y"] + b["h"] / 2
        col = min(range(len(NORMAL_LIST_X)), key=lambda i: abs(NORMAL_LIST_X[i] - cx))
        row = min(range(3), key=lambda i: abs((523 + 300 * i) - cy))
        if abs(NORMAL_LIST_X[col] - cx) < 200 and abs((523 + 300 * row) - cy) < 120:
            markers.append((row, col, b))
    return markers


def next_card_after(row: int, col: int):
    if col < len(NORMAL_LIST_X) - 1:
        return row, col + 1
    return row + 1, 0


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
            log(f"[adb] timeout, retry {attempt + 1}/3: {' '.join(args[:3])}")
        if attempt < 2:
            time.sleep(1.0)
    raise last or RuntimeError("adb failed")


def shot() -> Image.Image:
    data = adb_bytes("exec-out", "screencap", "-p")
    return Image.open(io.BytesIO(data)).convert("RGB")


def adb_input(*args: str, retries: int = 5) -> None:
    """执行 input 命令；对瞬时 INJECT_EVENTS 错误重试。"""
    last = None
    for i in range(retries):
        try:
            adb_bytes("shell", "input", *args)
            return
        except RuntimeError as e:
            last = e
            if "INJECT_EVENTS" in str(e) and i < retries - 1:
                log(f"[adb] input 瞬时失败，重试 {i + 1}/{retries - 1}")
                time.sleep(1.0)
                continue
            raise
    if last:
        raise last


def tap(x: int, y: int, wait: float = 0.5) -> None:
    adb_input("tap", str(x), str(y))
    time.sleep(wait)


def swipe(x1: int, y1: int, x2: int, y2: int, dur: int = 800, wait: float = 0.8) -> None:
    adb_input("swipe", str(x1), str(y1), str(x2), str(y2), str(dur))
    time.sleep(wait)


def keyevent(code: int, wait: float = 0.5) -> None:
    adb_input("keyevent", str(code))
    time.sleep(wait)


def ocr_region(img: Image.Image, x: int, y: int, w: int, h: int):
    """OCR 指定区域，返回绝对坐标的 [{text,x,y,w,h,score}]。"""
    crop = img.crop((x, y, x + w, y + h))
    arr = cv2.cvtColor(np.array(crop), cv2.COLOR_RGB2BGR)
    res, _ = _ocr(arr)
    out = []
    if res:
        for box, text, score in res:
            xs = [p[0] for p in box]
            ys = [p[1] for p in box]
            bx, by = int(min(xs)), int(min(ys))
            bw, bh = int(max(xs) - bx), int(max(ys) - by)
            out.append(
                {
                    "text": str(text).strip(),
                    "x": bx + x,
                    "y": by + y,
                    "w": bw,
                    "h": bh,
                    "score": float(score),
                }
            )
    return out


def ocr_region_enhanced(img: Image.Image, x: int, y: int, w: int, h: int, scale: float = 2.0):
    """对数字面板做灰度/对比度增强再 OCR，返回绝对坐标。"""
    crop = img.crop((x, y, x + w, y + h)).convert("L")
    crop = ImageEnhance.Contrast(crop).enhance(2.0)
    crop = crop.resize((int(w * scale), int(h * scale)), Image.LANCZOS)
    arr = cv2.cvtColor(np.array(crop), cv2.COLOR_GRAY2BGR)
    res, _ = _ocr(arr)
    out = []
    if res:
        for box, text, score in res:
            xs = [p[0] / scale for p in box]
            ys = [p[1] / scale for p in box]
            bx, by = int(min(xs)), int(min(ys))
            bw, bh = int(max(xs) - bx), int(max(ys) - by)
            out.append(
                {
                    "text": str(text).strip(),
                    "x": bx + x,
                    "y": by + y,
                    "w": bw,
                    "h": bh,
                    "score": float(score),
                }
            )
    return out


def ocr_region_color_scaled(img: Image.Image, x: int, y: int, w: int, h: int, scale: float = 4.0):
    """彩色高倍放大 OCR，返回绝对坐标；对 711 这类细数字比灰度增强更稳。"""
    crop = img.crop((x, y, x + w, y + h)).resize((int(w * scale), int(h * scale)), Image.LANCZOS)
    arr = cv2.cvtColor(np.array(crop), cv2.COLOR_RGB2BGR)
    res, _ = _ocr(arr)
    out = []
    if res:
        for box, text, score in res:
            xs = [p[0] / scale for p in box]
            ys = [p[1] / scale for p in box]
            bx, by = int(min(xs)), int(min(ys))
            bw, bh = int(max(xs) - bx), int(max(ys) - by)
            out.append(
                {
                    "text": str(text).strip(),
                    "x": bx + x,
                    "y": by + y,
                    "w": bw,
                    "h": bh,
                    "score": float(score),
                }
            )
    return out


def ocr_number_boxes(img: Image.Image, x: int, y: int, w: int, h: int, scale: float = 4.0):
    """同一区域用原图、彩色高倍、高对比增强三种方式 OCR，合并数字框。"""
    out = []
    variants = (
        ocr_region(img, x, y, w, h),
        ocr_region_color_scaled(img, x, y, w, h, scale=scale),
        ocr_region_enhanced(img, x, y, w, h, scale=scale),
    )
    for boxes in variants:
        for b in boxes:
            if is_number_box(b):
                out.append(b)
    # 按文本和位置去重
    seen = set()
    dedup = []
    for b in out:
        key = (b["text"], b["x"], b["y"])
        if key in seen:
            continue
        seen.add(key)
        dedup.append(b)
    dedup.sort(key=lambda b: b["x"])
    return dedup


def ocr_full(img: Image.Image):
    return ocr_region(img, 0, 0, img.width, img.height)


def has(boxes, *substrs) -> bool:
    joined = " ".join(b["text"] for b in boxes)
    return all(s in joined for s in substrs)


def find_box(boxes, substr):
    for b in boxes:
        if substr in b["text"]:
            return b
    return None


def parse_int(text: str):
    s = text.replace(",", "").replace("，", "").replace(" ", "")
    m = re.search(r"\d+", s)
    return int(m.group()) if m else None


def is_number_box(b):
    t = b["text"].strip()
    return bool(re.fullmatch(r"[\d,，]+", t))


def parse_level_from_boxes(boxes):
    """返回 [(level, x_center, y_center)]，按 x 排序。"""
    out = []
    for b in boxes:
        m = re.search(r"等级\s*(\d+)\s*/\s*10", b["text"])
        if not m:
            m = re.search(r"Lv\.?\s*(\d+)", b["text"], re.I)
        if m:
            # 等级文字在每个技能面板里是右对齐的，用右边缘来匹配面板
            out.append((int(m.group(1)), b["x"] + b["w"], b["y"] + b["h"] / 2))
    out.sort(key=lambda t: t[1])
    return out


def parse_requirements(img: Image.Image):
    """
    解析技能页底部素材面板与 QP。
    通过每个「所需」标签定位一列素材，再单独高倍 OCR 该列的所需/持有数字。
    返回 dict:
      pairs: [(required, owned), ...]
      qp_required, qp_owned
    读不出则返回 None。
    """
    panel_boxes = ocr_region(img, *MAT_REGION)
    labels = [b for b in panel_boxes if "所需" in b["text"] and 795 <= b["y"] <= 830]
    if not labels:
        panel_boxes = ocr_region_enhanced(img, *MAT_REGION)
        labels = [b for b in panel_boxes if "所需" in b["text"] and 795 <= b["y"] <= 830]
    if not labels:
        return None
    labels.sort(key=lambda b: b["x"])

    # 先按「所需」标签逐列高倍裁剪；某列读不出时，回退到整块素材面板的原图 OCR
    pairs = []
    targeted_ok = True
    for lab in labels:
        lx, ly = lab["x"], lab["y"]
        req_nums = ocr_number_boxes(img, lx + 125, ly - 25, 210, 62, scale=4.0)
        own_nums = ocr_number_boxes(img, lx + 5, ly + 30, 260, 60, scale=4.0)
        if not req_nums or not own_nums:
            targeted_ok = False
            break
        rv = parse_int(req_nums[0]["text"])
        ov = parse_int(own_nums[0]["text"])
        if rv is None or ov is None:
            targeted_ok = False
            break
        pairs.append((rv, ov))
    if not targeted_ok or len(pairs) != len(labels):
        # 整块面板原图 OCR：用 y 分上下两行、按 x 排序配对
        panel = ocr_region(img, *MAT_REGION)
        top, bottom = [], []
        for b in panel:
            if not is_number_box(b):
                continue
            rel_y = b["y"] - MAT_REGION[1]
            if 25 <= rel_y <= 58:
                top.append(b)
            elif 60 <= rel_y <= 105:
                bottom.append(b)
        top.sort(key=lambda b: b["x"])
        bottom.sort(key=lambda b: b["x"])
        if len(top) == len(bottom) == len(labels):
            pairs = []
            for t, o in zip(top, bottom):
                rv = parse_int(t["text"])
                ov = parse_int(o["text"])
                if rv is None or ov is None:
                    pairs = []
                    break
                pairs.append((rv, ov))
        else:
            pairs = []
    if not pairs:
        return None

    qboxes = ocr_region_enhanced(img, *QP_REGION)
    qnums = []
    for b in qboxes:
        if is_number_box(b):
            qnums.append((b["y"], parse_int(b["text"])))
    qnums.sort()
    qp_req = qp_have = None
    for y, v in qnums:
        rel_y = y - QP_REGION[1]
        if rel_y < 60 and qp_req is None:
            qp_req = v
        elif rel_y >= 60 and qp_have is None:
            qp_have = v
    if qp_req is None or qp_have is None:
        return {"pairs": pairs, "qp_required": qp_req, "qp_owned": qp_have}
    return {"pairs": pairs, "qp_required": qp_req, "qp_owned": qp_have}


def requirements_ok(req) -> bool:
    if req is None:
        return False
    for need, have in req["pairs"]:
        if have < need:
            return False
    if req["qp_required"] is not None and req["qp_owned"] is not None:
        if req["qp_owned"] < req["qp_required"]:
            return False
    if req["qp_required"] is not None and req["qp_owned"] is None:
        return False
    return True


def classify(boxes) -> str:
    txt = " ".join(b["text"] for b in boxes)
    # 同一从者不同灵基的追加技能投资不同时，会出现要求滑块的二次确认框
    if "追加技能强化对象确认" in txt or "请将下方的滑块滑动至最右端" in txt:
        return "append_confirm"
    if "是否进行强化合成" in txt or "是否前往解放追加技能" in txt or "是否前往强化追加技能" in txt:
        return "dialog"
    if "请先选择想要强化的从者" in txt:
        return "normal_empty"
    if "请先选择要强化的从者" in txt:
        return "append_empty"
    if "请选择想要强化的从者" in txt and "追加技能强化" in txt:
        return "append_list"
    if "请选择想要强化技能的从者" in txt:
        return "normal_list"
    txt_nospace = txt.replace(" ", "").replace("　", "")
    if "请点击游戏界面" in txt or "APPENDSKILL" in txt_nospace or "SKILLUP" in txt_nospace:
        return "result"
    if "追加技能的强化/解放" in txt or "请点击「解放」按钮" in txt or "追加技能已经达到强化上限" in txt:
        return "append_skill"
    if "持有技能" in txt and ("技能强化必要道具" in txt or "请点击「强化」按钮" in txt):
        return "normal_skill"
    enhance_texts = (
        "从者技能强化", "追加技能强化", "从者强化", "圣杯转临", "灵衣开放",
        "职阶星图分值", "追加技能切换", "从者宝具强化", "指令卡强化",
        "概念礼装强化", "灵基再临", "牵绊等级上限", "指令纹章",
    )
    if any(t in txt for t in enhance_texts):
        return "enhance_menu"
    if "任务进行度" in txt or "Ordeal Call" in txt or "上次执行" in txt or ("菜单" in txt and "强化" in txt):
        return "main"
    if "通信中" in txt or "加载" in txt:
        return "loading"
    return "unknown"


def wait_screen(predicate, timeout=6.0, interval=0.5):
    end = time.time() + timeout
    last_img = None
    last_boxes = None
    while time.time() < end:
        img = shot()
        boxes = ocr_full(img)
        last_img, last_boxes = img, boxes
        if predicate(img, boxes):
            return img, boxes
        time.sleep(interval)
    return last_img, last_boxes


def wait_for_skill_page(kind: str, timeout: float = 20.0):
    """等待技能页；先连续点击跳过强化/解放动画和结果页。"""
    # 固定连点 8 次，跳过动画/结果页；点右侧空白处避免误选技能
    for _ in range(8):
        tap(1800, 600, wait=0.05)
        time.sleep(0.15)
    end = time.time() + timeout
    img = None
    boxes = None
    while time.time() < end:
        img = shot()
        boxes = ocr_full(img)
        k = classify(boxes)
        if k == kind:
            lv = read_skill_screen(img, boxes, kind == "append_skill")
            if lv:
                return img, boxes, True
            # 可能还停在结果页，继续点
            tap(1800, 600, wait=0.2)
            continue
        if k == "dialog":
            time.sleep(0.3)
            continue
        if k == "result":
            tap(1800, 600, wait=0.2)
            continue
        if k in ("enhance_menu", "normal_list", "append_list"):
            txt = " ".join(b["text"] for b in boxes)
            # 追加技能强化的结果/过渡页只显示“追加技能强化”标题，会被误判成强化菜单；
            # 真正的强化菜单还会同时出现追加技能切换/从者宝具强化等入口。
            if k == "enhance_menu" and "追加技能强化" in txt and not any(
                t in txt for t in ("追加技能切换", "从者宝具强化", "圣杯转临", "灵衣开放", "从者技能强化", "概念礼装")
            ):
                tap(1800, 600, wait=0.3)
                continue
            return img, boxes, False
        time.sleep(0.4)
    return img, boxes, False


def ensure_main_menu(max_loops=12):
    for _ in range(max_loops):
        img = shot()
        boxes = ocr_full(img)
        kind = classify(boxes)
        if kind == "main":
            return True
        if kind == "append_confirm":
            # 特殊确认框：取消按钮在 y≈941
            tap(660, 941, wait=0.8)
            continue
        if kind == "dialog":
            txt = " ".join(b["text"] for b in boxes)
            # 追加技能确认框的按钮在 y≈847，普通强化在 y≈885
            if "追加" in txt:
                tap(*UNLOCK_CANCEL, wait=0.6)
            else:
                tap(*CONFIRM_CANCEL, wait=0.6)
            continue
        if kind == "normal_list" or kind == "append_list":
            tap(*LIST_CLOSE_BTN, wait=0.8)
            continue
        if kind == "normal_skill" or kind == "append_skill":
            tap(*SKILL_BACK_BTN, wait=0.9)
            continue
        if kind in ("normal_empty", "append_empty"):
            tap(*LIST_CLOSE_BTN, wait=0.9)
            continue
        if kind == "enhance_menu":
            tap(*ENHANCE_CLOSE_BTN, wait=1.0)
            continue
        if kind == "loading":
            time.sleep(1.0)
            continue
        if kind == "result":
            tap(1800, 600, wait=0.8)
            continue
        if "请点击游戏界面" in " ".join(b["text"] for b in boxes):
            tap(960, 540, wait=0.8)
            continue
        # 未知界面：优先找关闭/取消/返回
        for word, pt in (("关闭", (150, 60)), ("取消", (665, 885)), ("返回", (160, 50))):
            if find_box(boxes, word):
                tap(*pt, wait=0.7)
                break
        else:
            keyevent(4, wait=0.7)
    return False


def open_enhance_menu():
    if not ensure_main_menu():
        raise RuntimeError("回不到主界面")
    img = shot()
    boxes = ocr_full(img)
    if not (find_box(boxes, "强化") and classify(boxes) == "main"):
        tap(*MAIN_MENU_BTN, wait=0.9)
        img = shot()
        boxes = ocr_full(img)
    if not find_box(boxes, "强化"):
        tap(*MAIN_MENU_BTN, wait=0.9)
        img = shot()
        boxes = ocr_full(img)
    # 主菜单底部的强化入口
    b = find_box(boxes, "强化")
    if b is None:
        raise RuntimeError("找不到主菜单的强化入口")
    tap(b["x"] + b["w"] // 2, b["y"] + b["h"] // 2, wait=1.2)
    img, boxes = wait_screen(lambda i, bs: classify(bs) == "enhance_menu", timeout=5)
    if classify(boxes) != "enhance_menu":
        raise RuntimeError("没进入强化菜单")
    return img, boxes


def scroll_enhance_to(target_text: str):
    """在强化菜单里从顶部向下逐屏查找并点击目标入口。"""
    # 回到顶部
    for _ in range(8):
        before = shot()
        swipe(1500, 300, 1500, 850, 500, wait=0.6)
        after = shot()
        if list_area_diff(before, after) < 8:
            break
    # 逐屏向下找
    for _ in range(15):
        img = shot()
        boxes = ocr_full(img)
        b = find_box(boxes, target_text)
        if b and b["y"] > 150:
            tap(b["x"] + b["w"] // 2, b["y"] + b["h"] // 2, wait=1.2)
            return True
        before = shot()
        swipe(1500, 850, 1500, 300, 600, wait=0.6)
        after = shot()
        if list_area_diff(before, after) < 8:
            break
    return False


def enter_normal_list():
    open_enhance_menu()
    if not scroll_enhance_to("从者技能强化"):
        raise RuntimeError("找不到从者技能强化入口")
    img, boxes = wait_screen(
        lambda i, bs: classify(bs) in ("normal_empty", "normal_skill", "normal_list"),
        timeout=5,
    )
    kind = classify(boxes)
    if kind == "normal_list":
        return img, boxes
    if kind == "normal_skill":
        tap(*SKILL_RESELECT_BTN, wait=1.2)
    elif kind == "normal_empty":
        tap(*LIST_PICK_BTN, wait=1.5)
    else:
        raise RuntimeError(f"没进入从者技能强化页: {kind}")
    img, boxes = wait_screen(lambda i, bs: classify(bs) == "normal_list", timeout=5)
    if classify(boxes) != "normal_list":
        raise RuntimeError("没进入从者列表")
    time.sleep(1.5)
    return img, boxes


def enter_append_list():
    open_enhance_menu()
    if not scroll_enhance_to("追加技能强化"):
        raise RuntimeError("找不到追加技能强化入口")
    img, boxes = wait_screen(
        lambda i, bs: classify(bs) in ("append_empty", "append_skill", "append_list"),
        timeout=5,
    )
    kind = classify(boxes)
    if kind == "append_list":
        return img, boxes
    if kind == "append_skill":
        tap(*SKILL_RESELECT_BTN, wait=1.2)
    elif kind == "append_empty":
        b = find_box(boxes, "点击选择")
        if b:
            tap(b["x"] + b["w"] // 2, b["y"] + b["h"] // 2, wait=1.5)
        else:
            tap(*LIST_PICK_BTN, wait=1.5)
    else:
        raise RuntimeError(f"没进入追加技能强化页: {kind}")
    img, boxes = wait_screen(lambda i, bs: classify(bs) == "append_list", timeout=5)
    if classify(boxes) != "append_list":
        raise RuntimeError("没进入追加从者列表")
    time.sleep(1.5)
    return img, boxes


def return_to_list(kind: str):
    """从技能页点重新选择，返回对应列表；途中自动点掉结果页。"""
    target_list = f"{kind}_list"
    target_empty = f"{kind}_empty"
    img = None
    boxes = None
    for _ in range(10):
        img = shot()
        boxes = ocr_full(img)
        k = classify(boxes)
        if k in (target_list, target_empty):
            break
        if k == "result":
            tap(1800, 600, wait=0.6)
            continue
        if k in ("append_skill", "normal_skill") or "重新选择" in " ".join(b["text"] for b in boxes):
            tap(*SKILL_RESELECT_BTN, wait=1.0)
            continue
        time.sleep(0.5)
    if classify(boxes) == target_empty:
        b = find_box(boxes, "点击选择")
        if b:
            tap(b["x"] + b["w"] // 2, b["y"] + b["h"] // 2, wait=1.5)
        else:
            tap(*LIST_PICK_BTN, wait=1.5)
        img, boxes = wait_screen(lambda i, bs: classify(bs) == target_list, timeout=5)
    time.sleep(1.5)
    return img, boxes


def read_skill_screen(img, boxes, append: bool):
    """
    读取技能页上所有已开放槽位的等级。
    返回 {slot_index: level}，slot_index 从 0 开始。
    """
    # 等级文字在面板内右对齐，用面板右边缘匹配
    right_edges = [880, 1120, 1380, 1650, 1900] if append else [980, 1410, 1840]
    levels = parse_level_from_boxes(ocr_region(img, *LEVEL_REGION))
    out = {}
    for lv, xr, _cy in levels:
        idx = min(range(len(right_edges)), key=lambda i: abs(right_edges[i] - xr))
        if abs(right_edges[idx] - xr) < 260:
            out[idx] = lv
    return out


def select_and_read_requirements(img, boxes, append: bool, idx: int):
    """点击技能槽并读取当前页面的素材/QP需求。"""
    centers = APPEND_PANEL_X if append else SKILL_PANEL_X
    tap(centers[idx], 400, wait=0.5)
    img = shot()
    boxes = ocr_full(img)
    req = parse_requirements(img)
    return img, boxes, req


def find_append_confirm_slider(img: Image.Image):
    """定位特殊确认框的滑块轨道，返回拖动起止坐标；找不到返回 None。"""
    a = np.array(img.convert("L"))
    best_y = None
    best_count = 0
    for y in range(700, 860):
        count = int((a[y, 550:1350] < 80).sum())
        if count > best_count:
            best_count = count
            best_y = y
    if best_y is None or best_count < 200:
        return None
    dark = a[best_y, 450:1400] < 80
    runs = []
    start = None
    for i, d in enumerate(dark):
        if d and start is None:
            start = i
        elif not d and start is not None:
            runs.append((start + 450, i + 450))
            start = None
    if start is not None:
        runs.append((start + 450, 1400))
    if not runs:
        return None
    left, right = max(runs, key=lambda r: r[1] - r[0])
    if right - left < 200:
        return None
    knob_x = max(450, left - 30)
    end_x = min(1900, right + 20)
    return knob_x, best_y, end_x, best_y


def handle_append_confirm():
    """处理“追加技能强化对象确认”滑块框：慢拖到最右，等它切换到普通确认框。"""
    img = None
    boxes = None
    for _ in range(3):
        time.sleep(0.8)  # 等弹窗完全展开，避免第一次拖动被动画吃掉
        try:
            # 固定滑块轨道：y≈780，旋钮约 x=535，右端约 x=1300；慢拖才有效
            swipe(535, 780, 1300, 780, 2000, wait=0.2)
        except RuntimeError as e:
            log(f"    [!] 滑块拖动失败，重试: {e}")
            continue
        # 等特殊框文字消失，避免在过渡动画中重复拖动把普通确认框也点掉
        img, boxes = wait_screen(
            lambda i, bs: classify(bs) != "append_confirm", timeout=6.0, interval=0.5
        )
        if classify(boxes) != "append_confirm":
            break
    return img, boxes


def do_upgrade(img, boxes, append: bool, idx: int, level: int, dry_run: bool):
    """
    对当前选中的槽位执行一次强化。返回 (success, new_level)。
    """
    if dry_run:
        log(f"    [dry-run] 技能{idx + 1} 当前 Lv.{level}，可强化")
        return False, level
    # 点强化
    b = find_box(boxes, "强化")
    if b is None:
        log(f"    [!] 技能{idx + 1} 找不到强化按钮")
        return False, level
    tap(*ENHANCE_BTN, wait=0.8)
    img2 = shot()
    boxes2 = ocr_full(img2)
    kind2 = classify(boxes2)
    if kind2 == "append_confirm":
        log("    [i] 出现追加技能对象确认，滑动滑块")
        img2, boxes2 = handle_append_confirm()
        kind2 = classify(boxes2)
    if kind2 != "dialog":
        log(f"    [!] 技能{idx + 1} 未出现确认框: {kind2}")
        return False, level
    dlg_txt = " ".join(b["text"] for b in boxes2)
    if "是否进行强化合成" in dlg_txt:
        tap(*CONFIRM_OK, wait=0.3)
    elif "是否前往强化追加技能" in dlg_txt:
        tap(*UNLOCK_OK, wait=0.3)
    else:
        log(f"    [!] 技能{idx + 1} 确认框内容异常")
        if "追加" in dlg_txt:
            tap(*UNLOCK_CANCEL, wait=0.5)
        else:
            tap(*CONFIRM_CANCEL, wait=0.5)
        return False, level
    # 等技能页回来（可能先出现“请点击游戏界面”结果页）
    target_kind = "append_skill" if append else "normal_skill"
    img3, boxes3, ok_page = wait_for_skill_page(target_kind, timeout=15)
    if not ok_page:
        log(f"    [!] 技能{idx + 1} 强化后界面异常: {classify(boxes3) if boxes3 else '?'}")
        return False, level
    levels = read_skill_screen(img3, boxes3, append)
    new_level = levels.get(idx)
    centers = APPEND_PANEL_X if append else SKILL_PANEL_X
    # 动画/刷新可能让等级文字暂时读不到，重新点选并多读几次
    for _attempt in range(5):
        if new_level is not None and new_level > level:
            return True, new_level
        time.sleep(0.6)
        tap(centers[idx], 400, wait=0.3)
        img3 = shot()
        boxes3 = ocr_full(img3)
        levels = read_skill_screen(img3, boxes3, append)
        new_level = levels.get(idx)
    if new_level is not None and new_level > level:
        return True, new_level
    log(f"    [!] 技能{idx + 1} 等级未按预期提升: {level} -> {new_level}")
    return False, new_level if new_level is not None else level


def process_skill_screen(append: bool, dry_run: bool, max_slots: int):
    """处理当前技能页。返回 (upgrades, skipped, ok)；ok=False 表示出现意外，不能登记为完成。"""
    img = shot()
    boxes = ocr_full(img)
    if classify(boxes) != ("append_skill" if append else "normal_skill"):
        return 0, 0, False
    upgrades = 0
    skipped = 0
    ok_flag = True
    centers = APPEND_PANEL_X if append else SKILL_PANEL_X
    # 先读取所有已开放槽位等级
    levels = read_skill_screen(img, boxes, append)
    raw_levels = ocr_region(img, *LEVEL_REGION)
    log(f"    [debug] levels={levels} raw=" + " | ".join(f"{b['text']}@{b['x']},{b['y']}" for b in raw_levels))
    for idx in range(len(centers)):
        if idx >= max_slots:
            break
        level = levels.get(idx)
        if level is None:
            # 未开放（追加）或未读到
            if append:
                # 点击该槽看状态
                tap(centers[idx], 400, wait=0.6)
                img = shot()
                boxes = ocr_full(img)
                br = ocr_region(img, *BOTTOM_RIGHT_REGION)
                br_txt = " ".join(b["text"] for b in br)
                top_txt = " ".join(b["text"] for b in boxes)
                if "解放" in br_txt:
                    # 读取硬币需求
                    req = parse_requirements(img)
                    # 追加技能每槽固定 120 从者币；只读持有数，避免 OCR 把 120 读成 1120
                    coins_needed = COIN_COST
                    coins_have = None
                    if req and req["pairs"]:
                        _req, coins_have = req["pairs"][0]
                    if coins_have is None:
                        if "所需道具不足" in top_txt:
                            log(f"    [-] 追加{idx + 1} 从者币不足（数字读不出），跳过")
                            skipped += 1
                            continue
                        log(f"    [!] 追加{idx + 1} 硬币数读不出，跳过")
                        skipped += 1
                        ok_flag = False
                        continue
                    if coins_have < coins_needed:
                        log(
                            f"    [-] 追加{idx + 1} 未开放，从者币 {coins_have}/{coins_needed}，跳过"
                        )
                        skipped += 1
                        continue
                    if dry_run:
                        log(
                            f"    [dry-run] 追加{idx + 1} 未开放，从者币 {coins_have}/{coins_needed}，可解放"
                        )
                        skipped += 1
                        continue
                    # 解放
                    tap(*ENHANCE_BTN, wait=0.8)
                    img2 = shot()
                    boxes2 = ocr_full(img2)
                    kind2 = classify(boxes2)
                    if kind2 == "append_confirm":
                        log(f"    [i] 追加{idx + 1} 出现对象确认，滑动滑块")
                        img2, boxes2 = handle_append_confirm()
                        kind2 = classify(boxes2)
                    if kind2 != "dialog":
                        log(f"    [!] 追加{idx + 1} 解放确认框未出现: {kind2}")
                        skipped += 1
                        ok_flag = False
                        continue
                    tap(*UNLOCK_OK, wait=0.3)
                    img3, boxes3, ok_page = wait_for_skill_page("append_skill", timeout=15)
                    if not ok_page:
                        log(f"    [!] 追加{idx + 1} 解放后界面异常: {classify(boxes3) if boxes3 else '?'}")
                        skipped += 1
                        ok_flag = False
                        continue
                    log(f"    [+] 追加{idx + 1} 已开放")
                    # 解放后刷新等级：动画/结果页可能还没完全结束，多点几次并重读
                    levels = read_skill_screen(img3, boxes3, append)
                    level = levels.get(idx)
                    for _attempt in range(6):
                        if level is not None:
                            break
                        time.sleep(0.7)
                        tap(centers[idx], 400, wait=0.5)
                        img3 = shot()
                        boxes3 = ocr_full(img3)
                        levels = read_skill_screen(img3, boxes3, append)
                        level = levels.get(idx)
                    if level is None:
                        log(f"    [!] 追加{idx + 1} 解放后读不到等级")
                        skipped += 1
                        ok_flag = False
                        continue
                elif "达到强化上限" in top_txt or "无法继续强化" in br_txt:
                    log(f"    [-] 追加{idx + 1} 已达上限，跳过")
                    skipped += 1
                    continue
                else:
                    log(f"    [?] 追加{idx + 1} 状态未知，跳过")
                    skipped += 1
                    ok_flag = False
                    continue
            else:
                log(f"    [?] 普通技能{idx + 1} 读不到等级，跳过")
                skipped += 1
                ok_flag = False
                continue

        # 已开放/普通技能：循环升级
        while level is not None and level < TARGET_LEVEL:
            img, boxes, req = select_and_read_requirements(img, boxes, append, idx)
            if not requirements_ok(req):
                if req:
                    log(
                        f"    [-] 技能{idx + 1} Lv.{level} 素材/QP不足: {req['pairs']} QP {req['qp_owned']}/{req['qp_required']}"
                    )
                else:
                    top_txt = " ".join(b["text"] for b in boxes)
                    if "所需道具不足" in top_txt:
                        log(f"    [-] 技能{idx + 1} Lv.{level} 所需道具不足（数字读不出），跳过")
                    else:
                        log(f"    [-] 技能{idx + 1} Lv.{level} 素材读不出，跳过")
                        ok_flag = False
                skipped += 1
                break
            ok, new_level = do_upgrade(img, boxes, append, idx, level, dry_run)
            if dry_run:
                skipped += 1
                break
            if not ok:
                log(f"    [!] 技能{idx + 1} 强化失败，停止该技能")
                skipped += 1
                ok_flag = False
                break
            log(f"    [+] 技能{idx + 1} Lv.{level} -> Lv.{new_level}")
            upgrades += 1
            level = new_level
            img = shot()
            boxes = ocr_full(img)
    return upgrades, skipped, ok_flag


def list_area_diff(img_a: Image.Image, img_b: Image.Image) -> float:
    a = np.array(img_a.crop((140, 250, 1540, 1080)).convert("L"), dtype=np.int16)
    b = np.array(img_b.crop((140, 250, 1540, 1080)).convert("L"), dtype=np.int16)
    return float(np.abs(a - b).mean())


def scroll_normal_list_to_top():
    """把普通从者列表滚到最上面。"""
    global _normal_top_row
    for _ in range(12):
        before = shot()
        swipe(250, 300, 250, 1000, 2000, wait=1.2)
        after = shot()
        if list_area_diff(before, after) < 8.0:
            break
    _normal_top_row = 0
    time.sleep(0.8)


def scroll_append_list_to_top():
    """把追加从者列表滚到最上面（手指向上 = 往列表前面滚）。"""
    for _ in range(15):
        before = shot()
        swipe(1800, 900, 1800, 300, 600, wait=0.8)
        after = shot()
        if list_area_diff(before, after) < 8.0:
            break
    time.sleep(0.8)


def scroll_normal_list_one_row():
    """向下滚动一行，返回 (after_img, diff)。"""
    global _normal_top_row
    before = shot()
    swipe(250, 700, 250, 300, 2000, wait=1.2)
    after = shot()
    diff = list_area_diff(before, after)
    if diff >= 8.0:
        _normal_top_row += 1
    return after, diff


def scroll_normal_to_abs_row(abs_row: int):
    """把普通列表滚到让绝对行 abs_row 可见。"""
    global _normal_top_row
    scroll_normal_list_to_top()
    target_top = max(0, abs_row - 2)
    for _ in range(target_top):
        _, diff = scroll_normal_list_one_row()
        if diff < 8.0:
            break
    return _normal_top_row


def locate_unload_marker():
    """
    找「卸除」标记，返回 (abs_row, col)。
    先按 last_marker 的绝对行滚过去找；找不到就从顶部全表搜索。
    """
    expected = _processed.get("last_marker")
    if expected:
        row = int(expected.get("row_abs", 0))
        scroll_normal_to_abs_row(row)
        for _ in range(4):
            img = shot()
            boxes = ocr_full(img)
            for vis_row, col, _b in find_unload_markers(boxes):
                abs_row = _normal_top_row + vis_row
                if abs_row == row:
                    return abs_row, col
            _, diff = scroll_normal_list_one_row()
            if diff < 8.0:
                break
    # 全表搜索
    scroll_normal_list_to_top()
    for _ in range(80):
        img = shot()
        boxes = ocr_full(img)
        markers = find_unload_markers(boxes)
        if markers:
            vis_row, col, _b = markers[0]
            return _normal_top_row + vis_row, col
        _, diff = scroll_normal_list_one_row()
        if diff < 8.0:
            break
    return None


def scroll_normal_to_target(row: int, col: int):
    """滚动到目标卡片并返回点击坐标 (x, y)。"""
    scroll_normal_to_abs_row(row)
    vis_row = row - _normal_top_row
    if vis_row < 0 or vis_row > 2:
        return None
    x = NORMAL_LIST_X[col]
    y = NORMAL_LIST_TOP_Y + 300 * vis_row
    return x, y


def process_normal_list(dry_run: bool, limit: int):
    img, boxes = enter_normal_list()
    time.sleep(0.8)
    scroll_normal_list_to_top()
    log(f"进入普通技能从者列表，当前持有: {next((b['text'] for b in boxes if '持有从者' in b['text']), '?')}")
    processed = 0
    total_up = 0
    total_skip = 0
    last_key = None
    while limit <= 0 or processed < limit:
        marker = locate_unload_marker()
        if marker:
            marker_row, marker_col = marker
            target_row, target_col = next_card_after(marker_row, marker_col)
            log(f"卸除标记 abs_row={marker_row} col={marker_col} -> 下一目标 row={target_row} col={target_col}")
        else:
            if not _processed.get("normal") and not _processed.get("last_marker"):
                target_row, target_col = 0, 0
                log("未找到卸除标记，首次运行从左上第一张开始")
            else:
                log("未找到卸除标记，停止（不默认点第一张，避免重复第一行）")
                break

        pos = scroll_normal_to_target(target_row, target_col)
        if pos is None:
            log(f"目标 row={target_row} col={target_col} 不可见或已到列表底部，停止")
            break
        x, y = pos
        ok_screen = False
        for attempt in range(3):
            y_use = y + (40 if attempt == 1 else 0)
            tap(x, y_use, wait=1.2)
            img = shot()
            boxes = ocr_full(img)
            kind = classify(boxes)
            log(f"    点击目标 ({x},{y_use}) 第{attempt + 1}次 -> {kind}")
            if kind == "normal_skill":
                ok_screen = True
                break
            if kind == "normal_empty":
                b = find_box(boxes, "点击选择")
                if b:
                    tap(b["x"] + b["w"] // 2, b["y"] + b["h"] // 2, wait=1.5)
                else:
                    tap(*LIST_PICK_BTN, wait=1.5)
                time.sleep(1.0)
                continue
            if kind == "normal_list":
                time.sleep(0.5)
                continue
            log(f"  [i] 目标位置没进入技能页: {kind}")
            break
        if not ok_screen:
            continue

        cls, name = read_servant_identity(img)
        if not name:
            log("  [!] 读不到从者名，停止（不盲点）")
            break
        key = normalize_name(name) or name
        if key == last_key:
            log(f"  [!] 连续两次遇到同一从者 {key}，停止")
            break
        last_key = key
        log(f"  目标从者: {name} ({cls})")

        if key in _processed.get("normal", {}):
            total_skip += 1
            processed += 1
            log(f"  [-] 已登记，跳过: {key}")
        else:
            levels0 = {}
            try:
                levels0 = read_skill_screen(img, boxes, False)
            except Exception:
                pass
            up, sk, ok_flag = process_skill_screen(False, dry_run, 3)
            total_up += up
            total_skip += sk
            processed += 1
            log(f"  [servant #{processed}] {key} 强化 {up} 次，跳过 {sk} 次")
            if not dry_run and ok_flag:
                _processed.setdefault("normal", {})[key] = {
                    "name": name,
                    "class": cls,
                    "done_at": datetime.now().isoformat(timespec="seconds"),
                    "levels": {str(k): v for k, v in levels0.items()},
                }
            elif not ok_flag:
                log("  [!] 本次处理出现意外，不登记为完成")
        _processed["last_marker"] = {"row_abs": target_row, "col": target_col}
        save_processed()
        img, boxes = return_to_list("normal")
        if classify(boxes) != "normal_list":
            log(f"  [!] 返回列表失败: {classify(boxes)}")
            img, boxes = enter_normal_list()

    log(f"普通技能完成：处理 {processed} 名，强化 {total_up} 次，跳过 {total_skip} 次")
    return total_up


def find_append_cards(boxes):
    """合并「可以强化」「所持」「技能摘要」三种标签定位卡片，避免部分卡片标签漏识别时整张卡被跳过。"""
    raw = []
    for b in boxes:
        if b["text"] == "可以强化" and 150 <= b["y"] <= 1080:
            label_y = b["y"]
            ytap = label_y + 10
            if label_y > 900:
                ytap = label_y + 30
            elif label_y > 600:
                ytap = label_y + 18
            raw.append((b["x"] + 60, ytap))
    for b in boxes:
        if "所持" in b["text"] and 200 <= b["y"] <= 1080:
            # 「所持」在卡片底部，点击它上方一点（摘要/卡面区域）
            raw.append((b["x"] + 95, b["y"] - 20))
    for b in boxes:
        t = b["text"].replace(" ", "").replace("　", "")
        if t.count("/") == 4 and 250 <= b["y"] <= 1080:
            if any(c.isdigit() for c in t) or "-" in t:
                raw.append((b["x"] + 60, b["y"] + 10))
    cards = []
    for x, y in raw:
        dup = False
        for cx, cy, _ in cards:
            if abs(cx - x) < 110 and abs(cy - y) < 150:
                dup = True
                break
        if not dup:
            cards.append((x, y, y))
    cards.sort(key=lambda t: (t[1], t[0]))
    return cards


def exit_append_select_mode(boxes):
    """追加列表误入多选（选择对象/统一标记）时，退出选择模式。"""
    txt = " ".join(b["text"] for b in boxes)
    if "选择对象" in txt or "统一标记" in txt or "统一锁定" in txt:
        keyevent(4, wait=0.8)
        return True
    return False


def apply_low_rarity_filter():
    """只保留 ★1/★2/★3；不额外点“仅在列表中显示选择的项目”，避免把它误切换成只显示选中项。"""
    tap(1457, 194, wait=0.8)   # 筛选
    tap(338, 955, wait=0.6)    # 回到初始设定（清空所有筛选）
    tap(963, 368, wait=0.3)    # ★3
    tap(1245, 369, wait=0.3)   # ★2
    tap(1526, 367, wait=0.3)   # ★1
    tap(1582, 955, wait=1.0)   # 决定


def group_append_rows(cards):
    """把追加列表的卡片按行分组。返回 [[label_y, [(x, y), ...]], ...]。"""
    rows = []
    for x, ytap, y in sorted(cards, key=lambda t: t[2]):
        if rows and abs(y - rows[-1][0]) < 150:
            rows[-1][1].append((x, ytap))
        else:
            rows.append([y, [(x, ytap)]])
    return rows


def process_append_list(dry_run: bool, limit: int):
    img, boxes = enter_append_list()
    # 强制只保留 ★1/★2/★3 从者；4/5 星不进入、不强化
    apply_low_rarity_filter()
    scroll_append_list_to_top()
    img = shot()
    boxes = ocr_full(img)
    filter_reset_done = False
    if not find_append_cards(boxes):
        apply_low_rarity_filter()
        filter_reset_done = True
        img = shot()
        boxes = ocr_full(img)
        scroll_append_list_to_top()
        img = shot()
        boxes = ocr_full(img)
    log(f"进入追加技能从者列表，可见卡片数: {len(find_append_cards(boxes))}")
    processed = 0
    total_up = 0
    total_skip = 0
    attempted = set()
    pending_rows = []
    no_new_rows = 0
    row_y = None
    last_x = None
    for row_idx in range(120):
        if limit > 0 and processed >= limit:
            break
        if not pending_rows:
            img = shot()
            boxes = ocr_full(img)
            rows = group_append_rows(find_append_cards(boxes))
            if not rows:
                if not filter_reset_done:
                    apply_low_rarity_filter()
                    filter_reset_done = True
                    scroll_append_list_to_top()
                    continue
                log("追加列表没有可强化卡片，结束")
                break
            # 把当前画面里所有可见行都排进队列，避免滚到底部时漏掉最后几行
            pending_rows = [r[0] for r in rows]
            last_x = None
        row_y = pending_rows.pop(0)
        last_x = None
        row_had_new = False
        img = shot()
        boxes = ocr_full(img)
        rows = group_append_rows(find_append_cards(boxes))
        target = None
        if rows:
            target = min(rows, key=lambda r: abs(r[0] - row_y))
            row_y = target[0]
        log(f"追加列表第 {row_idx + 1} 行（y={row_y}），卡片 {len(target[1]) if target else 0} 张")
        # 处理当前行，右→左；每张卡片返回后重新识别，避免列表偏移导致点到上一行
        while True:
            if limit > 0 and processed >= limit:
                break
            img = shot()
            boxes = ocr_full(img)
            rows = group_append_rows(find_append_cards(boxes))
            if not rows:
                break
            target = min(rows, key=lambda r: abs(r[0] - row_y))
            row_y = target[0]
            row_cards = sorted(target[1], key=lambda t: -t[0])
            if last_x is not None:
                row_cards = [c for c in row_cards if c[0] < last_x - 10]
            if not row_cards:
                break
            x, ytap = row_cards[0]
            last_x = x
            tap(x, ytap, wait=1.2)
            img = shot()
            boxes = ocr_full(img)
            if classify(boxes) != "append_skill":
                log(f"  [i] 追加位置 ({x},{ytap}) 没进入技能页: {classify(boxes)}")
                img, boxes = return_to_list("append")
                continue
            cls, name = read_servant_identity(img)
            if not name:
                log("  [!] 追加技能页读不到从者名，跳过")
                img, boxes = return_to_list("append")
                continue
            sig = read_servant_signature(img)
            display = normalize_name(name) or name
            key = f"{cls}|{display}|{sig}" if sig else f"{cls}|{display}"
            if key in attempted:
                total_skip += 1
                processed += 1
                log(f"  [-] 本轮已检查过，跳过: {display}")
            else:
                attempted.add(key)
                row_had_new = True
                up, sk, ok_flag = process_skill_screen(True, dry_run, 5)
                total_up += up
                total_skip += sk
                processed += 1
                log(f"  [append servant #{processed}] {display} 强化 {up} 次，跳过 {sk} 次")
                if not dry_run and ok_flag:
                    _processed.setdefault("append", {})[key] = {
                        "name": name,
                        "class": cls,
                        "signature": sig,
                        "done_at": datetime.now().isoformat(timespec="seconds"),
                    }
                    save_processed()
                elif not ok_flag:
                    log("  [!] 本次处理出现意外，不登记为完成")
            img, boxes = return_to_list("append")
            if classify(boxes) != "append_list":
                log(f"  [!] 返回追加列表失败: {classify(boxes)}")
                img, boxes = enter_append_list()
        if row_had_new:
            no_new_rows = 0
        else:
            no_new_rows += 1
            if no_new_rows >= 3:
                log("连续多行没有新从者，结束")
                break
        if limit > 0 and processed >= limit:
            break
        if pending_rows:
            # 同一画面里还有下一行，先不滚动
            last_x = None
            continue
        before = shot()
        # 追加列表：手指向下 = 往列表后面滚（之前用反了，会滚回上一行）
        swipe(1800, 300, 1800, 900, 600, wait=1.2)
        after = shot()
        diff = list_area_diff(before, after)
        log(f"追加列表向下滚动，差异 {diff:.1f}")
        if diff < 8.0:
            log("追加列表已到底部")
            break
        last_x = None
    log(f"追加技能完成：处理 {processed} 名，强化 {total_up} 次，跳过 {total_skip} 次")
    return total_up


def preflight():
    if not Path(ADB).exists():
        raise RuntimeError(f"ADB 不存在: {ADB}")
    out = adb_bytes("devices")
    if SERIAL.encode() not in out:
        raise RuntimeError(f"找不到设备 {SERIAL}: {out.decode('utf-8', 'ignore')}")
    img = shot()
    if img.size != (SCREEN_W, SCREEN_H):
        raise RuntimeError(f"分辨率不是 {SCREEN_W}x{SCREEN_H}: {img.size}")


def main():
    global _log_fp
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true", help="只导航和读取，不点强化/解放/决定")
    ap.add_argument("--limit", type=int, default=0, help="每个阶段最多处理多少名从者，0=全部")
    ap.add_argument("--normal-only", action="store_true", help="只跑普通技能（默认只跑追加）")
    ap.add_argument("--append-only", action="store_true", help="只跑追加技能（默认行为）")
    ap.add_argument("--with-normal", action="store_true", help="追加之外再跑普通技能")
    args = ap.parse_args()

    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    _log_fp = open(LOG_DIR / f"run_{ts}.log", "w", encoding="utf-8")
    log("=== FGO 技能强化脚本启动 ===")
    log(f"目标等级 Lv.{TARGET_LEVEL}，追加技能开放顺序 1->5，每个 {COIN_COST} 从者币")
    log(f"模式: {'dry-run' if args.dry_run else '执行'}, limit={args.limit}")
    try:
        load_processed()
        preflight()
        if args.normal_only or args.with_normal:
            process_normal_list(args.dry_run, args.limit)
        if not args.normal_only:
            process_append_list(args.dry_run, args.limit)
        log("=== 全部完成 ===")
    except Exception as e:
        log(f"!!! 出错: {e}")
        raise
    finally:
        if _log_fp:
            _log_fp.close()


if __name__ == "__main__":
    main()

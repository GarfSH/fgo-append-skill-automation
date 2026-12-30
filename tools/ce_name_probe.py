#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Tap a specific CE tile (by approx x) and print its name, re-anchoring via OCR each time.

用法：游戏停在「概念礼装强化」对象列表；先设置 FGO_ADB / FGO_SERIAL（可选），再运行
    python tools/ce_name_probe.py            # 默认探测 x≈387、587 两张卡
    python tools/ce_name_probe.py 387 752    # 探测指定 x 坐标附近的卡片
"""
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

from PIL import Image
from rapidocr_onnxruntime import RapidOCR


def _detect_adb() -> str:
    env = os.environ.get("FGO_ADB")
    if env:
        return env
    for candidate in (
        shutil.which("adb"),
        r"C:\Program Files\Netease\MuMuPlayer-12.0\shell\adb.exe",
        r"C:\Program Files\MuMu\MuMuPlayer\nx_main\adb.exe",
    ):
        if candidate and os.path.exists(candidate):
            return candidate
    return "adb"


ADB = _detect_adb()
SERIAL = os.environ.get("FGO_SERIAL", "127.0.0.1:16384")
LOG_DIR = Path(__file__).resolve().parent.parent / "logs"
LOG_DIR.mkdir(exist_ok=True)
SHOT = str(LOG_DIR / "probe_ce.png")
ocr = RapidOCR()
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


def shot():
    data = subprocess.check_output([ADB, "-s", SERIAL, "exec-out", "screencap", "-p"], timeout=20)
    with open(SHOT, "wb") as f:
        f.write(data)
    return Image.open(SHOT).convert("RGB")


def tap(x, y):
    subprocess.run([ADB, "-s", SERIAL, "shell", "input", "tap", str(x), str(y)], timeout=15)


def ocr_boxes():
    res, _ = ocr(SHOT)
    out = []
    if res:
        for box, text, score in res:
            out.append({
                "text": text.strip(),
                "x": int(min(p[0] for p in box)), "y": int(min(p[1] for p in box)),
            })
    return out


def tiles(boxes):
    ts = []
    for b in boxes:
        m = re.search(r"等级(\d+)/(\d+)", b["text"].replace(" ", ""))
        if m:
            ts.append((b["y"], b["x"], int(m.group(1)), int(m.group(2))))
    ts.sort()
    return ts


def name(boxes):
    for b in boxes:
        if 820 <= b["y"] <= 1000 and b["x"] < 520 and len(b["text"]) >= 2:
            t = b["text"]
            if any(k in t for k in ("概念", "攻击", "生命", "强化", "帮助")):
                continue
            return t
    return "?"


if __name__ == "__main__":
    print("Clear current state: ensure target list")
    target_xs = [int(v) for v in sys.argv[1:]] or [387, 587]
    for tx in target_xs:
        shot()
        boxes = ocr_boxes()
        ts = tiles(boxes)
        print("tiles:", [(t[0], t[1], t[2], t[3]) for t in ts[:10]])
        cand = [t for t in ts if abs(t[1] - tx) < 60]
        if not cand:
            print("no tile near x", tx)
            continue
        t = min(cand, key=lambda v: v[0])  # topmost
        tap(t[1] + 55, t[0] + 12)
        time.sleep(2.2)
        shot()
        boxes = ocr_boxes()
        print(f"tile x={t[1]} y={t[0]} lv={t[2]}/{t[3]} -> name:", name(boxes))
        # back to list
        tap(374, 48)
        time.sleep(2.0)

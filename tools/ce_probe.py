#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Explore CE enhancement list: tap tiles by OCR anchor and print names/levels.

用法：游戏停在「概念礼装强化」对象列表；先设置 FGO_ADB / FGO_SERIAL（可选），再运行
    python tools/ce_probe.py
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


def ocr_img(im, scale=1.0):
    if scale != 1.0:
        im = im.resize((int(im.width * scale), int(im.height * scale)), Image.LANCZOS)
    tmp = SHOT.replace(".png", "_ocr.png")
    im.save(tmp)
    res, _ = ocr(tmp)
    boxes = []
    if res:
        for box, text, score in res:
            xs = [p[0] for p in box]
            ys = [p[1] for p in box]
            boxes.append({
                "text": text.strip(),
                "x": int(min(xs) / scale), "y": int(min(ys) / scale),
                "w": int((max(xs) - min(xs)) / scale), "h": int((max(ys) - min(ys)) / scale),
                "score": float(score),
            })
    return boxes


def tile_levels(boxes):
    tiles = []
    for b in boxes:
        m = re.search(r"等级\s*(\d+)\s*/\s*(\d+)", b["text"].replace(" ", ""))
        if m:
            tiles.append((b["y"], b["x"], int(m.group(1)), int(m.group(2))))
    tiles.sort()
    return tiles


def name_on_enhance():
    boxes = ocr_img(shot(), 1.0)
    for b in boxes:
        if 820 <= b["y"] <= 1000 and b["x"] < 520 and len(b["text"]) >= 2 and "概念礼装" not in b["text"] and "攻击" not in b["text"] and "生命" not in b["text"] and "+" not in b["text"]:
            return b["text"]
    return "?"


if __name__ == "__main__":
    print("initial state:", [b["text"] for b in ocr_img(shot())[:6]])
    for i in range(4):
        boxes = ocr_img(shot(), 1.0)
        tiles = tile_levels(boxes)
        if not tiles:
            print("no tiles on screen")
            break
        print("tiles on screen:", len(tiles), tiles[:7])
        ty, tx, lv, cap = tiles[i] if i < len(tiles) else tiles[0]
        # tap above level text on card art
        tap(tx + 55, ty + 12)
        time.sleep(2.2)
        nm = name_on_enhance()
        print(f"tile {i}: lv {lv}/{cap} -> name: {nm}")
        tap(374, 48)  # reselect -> back to target list
        time.sleep(2.0)

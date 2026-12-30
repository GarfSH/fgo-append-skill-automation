#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Debug: compare material tile art against target list tile art with NCC.

前置：游戏停在「概念礼装强化」对象列表（或素材列表，脚本会自动返回）。
用法：先设置 FGO_ADB / FGO_SERIAL 环境变量，然后 python tools/ce_mat_test.py
"""
import os
import sys
import time

import cv2
import numpy as np

# 相对项目根目录导入 fgo_ce_max
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import fgo_ce_max as m


def crop_target_art(img, t):
    ty, tx = t["y"], t["x"]
    g = cv2.cvtColor(np.asarray(img)[ty - 160:ty - 58, tx - 25:tx + 130], cv2.COLOR_RGB2GRAY)
    return g


def crop_mat_art(img, t, y0=70, y1=215):
    ty, tx = t["y"], t["x"]
    g = cv2.cvtColor(np.asarray(img)[ty + y0:ty + y1, tx - 20:tx + 225], cv2.COLOR_RGB2GRAY)
    return g


def ncc(a, b, size=(120, 80)):
    a = cv2.resize(a, size).astype(np.float32)
    b = cv2.resize(b, size).astype(np.float32)
    a = (a - a.mean()) / (a.std() + 1e-6)
    b = (b - b.mean()) / (b.std() + 1e-6)
    return float((a * b).mean())


def main():
    # 当前在素材列表 → 关闭到强化界面 → 重新选择 → 目标列表
    boxes = m.ocr_boxes(m.shot())
    if "请选择作为强化素材" in m.texts(boxes):
        b = m.find_box(boxes, "关闭")
        if b:
            m.tap_box(b, 1.5)
    time.sleep(1.0)
    boxes = m.ocr_boxes(m.shot())
    if "请选择想要强化的概念礼装" in m.texts(boxes):
        b = m.find_box(boxes, "重新选择")
        if b:
            m.tap_box(b, 1.5)
    time.sleep(1.0)
    img = m.shot()
    boxes = m.ocr_boxes(img)
    tiles = m.parse_list_tiles(boxes, img, is_material=False)
    print("target list tiles:", len(tiles))
    for t in tiles[:10]:
        print("  ", t["level"], t["cap"], t["x"], t["y"])
    if not tiles:
        print("当前画面没有识别到卡片，请确认停在对象列表")
        return
    # 默认取第一张卡；也可通过命令行 `python tools/ce_mat_test.py 等级 上限` 指定（例如 28 60）
    cand = tiles
    if len(sys.argv) >= 3:
        try:
            lv, cap = int(sys.argv[1]), int(sys.argv[2])
            cand = [t for t in tiles if t["level"] == lv and t["cap"] == cap]
        except ValueError:
            cand = []
    if not cand:
        print("没有匹配等级的卡片，改用第一张")
        cand = tiles
    ref = crop_target_art(img, cand[0])
    print("ref tile:", cand[0]["x"], cand[0]["y"], "lv", cand[0]["level"], "/", cand[0]["cap"])
    # 点击进入强化
    m.tap(cand[0]["x"] + 55, cand[0]["y"] + 12, wait=2.0)
    info, _b2, _img2 = m.read_enhance_screen()
    print("enhance:", info["name"], info["level"], info["is_enhance"])
    # 打开素材列表
    m.open_material_list()
    bo = m.ocr_boxes(m.shot())
    print("material list opened:", "请选择作为强化素材" in m.texts(bo))
    m.ensure_material_star3_filter()
    time.sleep(0.5)
    img3 = m.shot()
    boxes3 = m.ocr_boxes(img3, 2.0)
    mt = m.parse_list_tiles(boxes3, img3, is_material=True)
    print("material tiles:", len(mt))
    scores = []
    for t in mt:
        art = crop_mat_art(img3, t)
        s = ncc(ref, art)
        scores.append((s, t["level"], t["x"], t["y"]))
    scores.sort(reverse=True)
    for s, lv, x, y in scores[:15]:
        print(f"  ncc={s:.3f} lv={lv} pos=({x},{y})")
    if scores:
        print("lowest:", scores[-3:])


if __name__ == "__main__":
    main()

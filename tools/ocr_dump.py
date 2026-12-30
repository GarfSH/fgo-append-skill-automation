import os
import sys

from PIL import Image
from rapidocr_onnxruntime import RapidOCR


def main():
    if len(sys.argv) < 2:
        print("usage: ocr_dump.py IMAGE [x y w h] [scale]")
        return 1
    img_path = sys.argv[1]
    if len(sys.argv) >= 6:
        im = Image.open(img_path)
        x, y, w, h = map(int, sys.argv[2:6])
        im = im.crop((x, y, x + w, y + h))
        if len(sys.argv) >= 7:
            scale = float(sys.argv[6])
            im = im.resize((int(im.width * scale), int(im.height * scale)), Image.LANCZOS)
        tmp = os.path.join(os.path.dirname(os.path.abspath(img_path)), f"_ocr_crop_{os.getpid()}.png")
        im.save(tmp)
        img_path = tmp
    ocr = RapidOCR()
    res, _ = ocr(img_path)
    out = []
    if res:
        for box, text, score in res:
            xs = [p[0] for p in box]
            ys = [p[1] for p in box]
            out.append(
                f"{int(min(xs))},{int(min(ys))},{int(max(xs) - min(xs))},{int(max(ys) - min(ys))}\t{text}\t{score:.2f}"
            )
    sys.stdout.reconfigure(encoding="utf-8")
    print("\n".join(out))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""把「三视图转面图」自动切成 正面 / 侧面 / 背面 三张

原理：白底图上按列统计"非背景像素"，找出三段连续内容区，各裁一张。
只用 PIL，不依赖 numpy。
"""
import os
import sys
from PIL import Image

BG_THRESHOLD = 22      # 与白底的差异阈值
MIN_GAP_RATIO = 0.012  # 小于图宽 1.2% 的空隙视为同一主体内部间隙
PAD_RATIO = 0.04


def column_profile(img):
    """返回每一列的非背景像素数量"""
    g = img.convert("L")
    w, h = g.size
    px = g.load()
    prof = []
    for x in range(w):
        cnt = 0
        for y in range(0, h, 2):          # 隔行采样，速度足够
            if px[x, y] < 255 - BG_THRESHOLD:
                cnt += 1
        prof.append(cnt)
    return prof


def find_bands(prof, w):
    thresh = 1                       # 一列里至少有 1 个非背景像素就算有内容
    gap_need = max(3, int(w * MIN_GAP_RATIO))
    bands, start, gap = [], None, 0
    for x, v in enumerate(prof):
        if v > thresh:
            if start is None:
                start = x
            gap = 0
        else:
            if start is not None:
                gap += 1
                if gap >= gap_need:
                    bands.append((start, x - gap))
                    start, gap = None, 0
    if start is not None:
        bands.append((start, len(prof) - 1))
    # 丢掉太窄的碎块（噪声）
    min_w = int(w * 0.05)
    bands = [b for b in bands if b[1] - b[0] >= min_w]
    return bands


def vertical_bounds(img, x0, x1):
    g = img.convert("L")
    w, h = g.size
    px = g.load()
    top, bot = None, None
    for y in range(h):
        row_has = False
        for x in range(x0, x1, 2):
            if px[x, y] < 255 - BG_THRESHOLD:
                row_has = True
                break
        if row_has:
            if top is None:
                top = y
            bot = y
    if top is None or bot is None:
        return 0, h - 1               # 这一列完全空白
    return top, bot


def main():
    src = sys.argv[1]
    outdir = sys.argv[2]
    names = ["01_image.png", "01_view_left.png", "01_view_back.png"]

    img = Image.open(src).convert("RGB")
    w, h = img.size
    prof = column_profile(img)
    bands = find_bands(prof, w)
    print(f"[split] 图 {w}x{h}，检出 {len(bands)} 个主体区块：{bands}")

    if len(bands) != 3:
        # 只有 2 块时若把最后一段再裁一次，第三张会是白图，喂给多视角模型只会更差；
        # 统一退回"等分三份"，结果可预期
        print(f"[split] 主体数量不是 3（{len(bands)}），退回等分三份")
        bands = [(0, w // 3), (w // 3, 2 * w // 3), (2 * w // 3, w - 1)]

    os.makedirs(outdir, exist_ok=True)
    pad_x = int(w * PAD_RATIO)
    for (x0, x1), name in zip(bands[:3], names):
        top, bot = vertical_bounds(img, x0, x1)
        pad_y = int((bot - top) * PAD_RATIO) + 4
        box = (max(0, x0 - pad_x), max(0, top - pad_y),
               min(w, x1 + pad_x), min(h, bot + pad_y))
        crop = img.crop(box)
        # 统一成同样的画布比例，避免三张尺度差异过大
        side = max(crop.size)
        canvas = Image.new("RGB", (side, side), (255, 255, 255))
        canvas.paste(crop, ((side - crop.width) // 2, (side - crop.height) // 2))
        canvas.save(os.path.join(outdir, name))
        print(f"[split] {name}  {box}  -> {canvas.size}")

    print("[split] DONE")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:      # 让上层日志能看到失败原因，而不是静默没产物
        print(f"[split] ERROR {e!r}")
        sys.exit(2)

"""Measure the differences between a design PNG and an app golden PNG.

Usage: python tools/visual_diff.py <design.png> <golden.png> <out-prefix>
(Tracks B and C: tools/review_shots.py calls it for every screen of a sprint.)

Writes <out-prefix>-diff.png (the golden in grey, changed blocks in red, one
red box per changed band) and <out-prefix>-report.txt, and prints the report.
All positions in the report are logical px (PNG px / 2), from the top of the
screen. The top 59 px (device status bar, never drawn by the app) are skipped.

Flutter and Chrome draw text and edges a little differently (anti-aliasing,
sub-pixel colour fringes, 1 px rounding). A plain pixel compare flags all of
it, and reviewers and fixers then chase noise. So the compare is coarse: both
images are averaged into BLOCK x BLOCK PNG px cells, and a cell counts as
changed only when no cell within SHIFT cells in the other image is within TOL,
or when the cell is flat in both images and its colour differs by FLAT_TOL.
Measured on B5/B6 goldens (2026-10-18): noise fell from ~15 to ~4 bands per
screen; missing or extra items, wrong text and flat colour shifts of 8+ still
show. Moves under ~4 px are not flagged: the reviewer sees them in the images.

The report gives a vision model facts it cannot measure well by eye: exact
changed areas, the colours on both sides, and whether a band only moved.
"""
import sys
from collections import Counter

import numpy as np
from PIL import Image, ImageDraw

SCALE = 2
IGNORE_TOP = 59 * SCALE   # status bar
BLOCK = 8                 # PNG px per cell side (4 logical px)
SHIFT = 1                 # cells searched around each cell (absorbs 1 px rounding)
TOL = 32                  # per-channel difference of the cell averages that counts as changed
FLAT_SD = 2               # a cell this even (std per channel) in both images is flat
FLAT_TOL = 8              # per-channel difference that counts as changed in a flat cell
PIX_TOL = 12              # per-channel difference for the colour pairs and the move search
GAP = 6                   # rows of calm (PNG px) that still join one band
MAX_SHIFT = 24            # PNG px searched for a pure move (12 logical px)
HEIGHT_TOL = 2            # logical px of page height difference that is rounding, not a finding


def hexc(c):
    return '#%02x%02x%02x' % tuple(c[:3])


def changed_cells(a, b, w, h):
    """Bool array (rows, cols) of changed BLOCK x BLOCK cells."""
    cw, ch = w // BLOCK, h // BLOCK
    box = (0, 0, cw * BLOCK, ch * BLOCK)
    ca = np.asarray(a.crop(box).resize((cw, ch), Image.BOX), dtype=np.int16)
    cb = np.asarray(b.crop(box).resize((cw, ch), Image.BOX), dtype=np.int16)

    def nearest(x, y):  # smallest difference from x to any cell of y within SHIFT
        pad = np.pad(y, ((SHIFT, SHIFT), (SHIFT, SHIFT), (0, 0)), mode='edge')
        best = np.full((ch, cw), 999, np.int16)
        for dy in range(2 * SHIFT + 1):
            for dx in range(2 * SHIFT + 1):
                best = np.minimum(best, np.abs(x - pad[dy:dy + ch, dx:dx + cw]).max(2))
        return best

    cells = np.maximum(nearest(ca, cb), nearest(cb, ca)) > TOL
    # Flat cells (no text or edge in either image) have no anti-aliasing noise, so a small
    # colour change there counts (a button a few shades off).
    pa = np.asarray(a.crop(box), dtype=np.int16).reshape(ch, BLOCK, cw, BLOCK, 3)
    pb = np.asarray(b.crop(box), dtype=np.int16).reshape(ch, BLOCK, cw, BLOCK, 3)
    flat = (pa.std((1, 3)).max(2) < FLAT_SD) & (pb.std((1, 3)).max(2) < FLAT_SD)
    cells |= flat & (np.abs(ca - cb).max(2) > FLAT_TOL)
    cells[:-(-IGNORE_TOP // BLOCK)] = False
    return cells


def bands_of(cells):
    """[(y0, y1, x0, x1)] in PNG px, joining changed cell rows closer than GAP."""
    bands, cur = [], None
    for r in np.where(cells.any(1))[0]:
        y0, y1 = r * BLOCK, r * BLOCK + BLOCK - 1
        cols = np.where(cells[r])[0]
        x0, x1 = cols.min() * BLOCK, cols.max() * BLOCK + BLOCK - 1
        if cur and y0 - cur[1] <= GAP:
            cur[1], cur[2], cur[3] = y1, min(cur[2], x0), max(cur[3], x1)
        else:
            cur = [y0, y1, x0, x1]
            bands.append(cur)
    return bands


def shift_of(pa, pb, w, y0, y1):
    """A dy (PNG px) that makes the design band equal the golden band, if any."""
    best, best_err = None, None
    h = min(pa.shape[0], pb.shape[0])
    xs = slice(0, w, 3)
    for dy in range(-MAX_SHIFT, MAX_SHIFT + 1):
        if dy == 0:
            continue
        ys = [y for y in range(y0, y1 + 1, 2) if 0 <= y - dy < h]
        if not ys:
            continue
        diff = np.abs(pa[[y - dy for y in ys], xs] - pb[ys, xs]).max(2) > PIX_TOL
        err = diff.mean()
        if best_err is None or err < best_err:
            best, best_err = dy, err
    return best if best_err is not None and best_err < 0.01 else None


def main(design_path, golden_path, prefix):
    a = Image.open(design_path).convert('RGB')
    b = Image.open(golden_path).convert('RGB')
    lines = []
    if a.size[0] != b.size[0]:
        lines.append(f'WIDTH DIFFERS: design {a.size[0] // SCALE} px, app {b.size[0] // SCALE} px. Stop: FAIL.')
        out = '\n'.join(lines)
        print(out)
        open(prefix + '-report.txt', 'w', encoding='utf-8').write(out + '\n')
        return
    w, h = a.size[0], min(a.size[1], b.size[1])
    if abs(a.size[1] // SCALE - b.size[1] // SCALE) > HEIGHT_TOL:
        lines.append(f'HEIGHT DIFFERS: design {a.size[1] // SCALE} px, app {b.size[1] // SCALE} px '
                     f'(compared the top {h // SCALE} px).')
    elif a.size[1] != b.size[1]:  # B7b: a 2 px longer page failed two screens that matched
        lines.append(f'Height near: design {a.size[1] // SCALE} px, app {b.size[1] // SCALE} px '
                     f'(within {HEIGHT_TOL} px: rounding, not a finding).')
    cells = changed_cells(a, b, w, h)
    body = cells[-(-IGNORE_TOP // BLOCK):]
    pct = 100 * body.sum() / body.size if body.size else 0
    lines.append(f'Changed pixels: {pct:.2f}% of the screen below the status bar '
                 f'(in {BLOCK // SCALE} px cells; text anti-aliasing and 1 px rounding ignored).')
    bands = bands_of(cells)
    lines.append(f'Changed bands: {len(bands)}' + (' (none: the images match)' if not bands else ''))

    pa = np.asarray(a, dtype=np.int16)[:h]
    pb = np.asarray(b, dtype=np.int16)[:h]
    grey = b.convert('L').convert('RGB')
    g = grey.load()
    for r, c in zip(*np.where(cells)):
        for y in range(r * BLOCK, min(h, r * BLOCK + BLOCK)):
            for x in range(c * BLOCK, c * BLOCK + BLOCK, 2):
                g[x, y] = (230, 0, 0)
    draw = ImageDraw.Draw(grey)
    for i, (y0, y1, x0, x1) in enumerate(bands, 1):
        draw.rectangle([x0 - 4, y0 - 4, x1 + 4, y1 + 4], outline=(230, 0, 0), width=3)
        draw.text((x0, max(0, y0 - 18)), f'B{i}', fill=(230, 0, 0))
        da, db = pa[y0:y1 + 1, x0:x1 + 1], pb[y0:y1 + 1, x0:x1 + 1]
        mask = np.abs(da - db).max(2) > PIX_TOL
        pairs = Counter(zip(map(hexc, da[mask]), map(hexc, db[mask])))
        top = ', '.join(f'design {d} -> app {p} ({n} px)' for (d, p), n in pairs.most_common(3))
        dy = shift_of(pa, pb, w, max(IGNORE_TOP, y0 - 2), min(h - 1, y1 + 2))
        move = f'; looks MOVED by {dy / SCALE:+.0f} px vertically (same pixels, new place)' if dy else ''
        lines.append(f'B{i}: y {y0 // SCALE}-{y1 // SCALE}, x {x0 // SCALE}-{x1 // SCALE} '
                     f'({(y1 - y0) // SCALE + 1} px tall, {int(mask.sum())} changed px){move}. Colours: {top}')
    grey.save(prefix + '-diff.png')
    out = '\n'.join(lines)
    print(out)
    open(prefix + '-report.txt', 'w', encoding='utf-8').write(out + '\n')


if __name__ == '__main__':
    main(*sys.argv[1:4])

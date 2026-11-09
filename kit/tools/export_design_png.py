"""Render every artboard of a design into PNGs for golden review (headless Chrome).

Usage (from the repo root):
    python tools/export_design_png.py design/customer

Writes `<design>/exports/png/NN-name.png` at 2x (804 px wide = 402 logical px,
the same scale as the app goldens). A screen marked `.screen--fit` or
`.screen--overlay` is exactly one viewport (402 x 874); any other screen is
captured full length (the page grows with its content).

The design folder is read only, so the script renders a temporary copy that
adds one style rule: a magenta page background, used to find where a long
screen ends. Needs Google Chrome and Pillow.
"""
import pathlib
import shutil
import subprocess
import sys
import tempfile

from PIL import Image

CHROME = r'C:\Program Files\Google\Chrome\Application\chrome.exe'
WIDTH, HEIGHT, SCALE, TALL = 402, 874, 2, 4000


def is_mark(rgb):
    """Magenta, or magenta under a soft shadow's last faint pixels."""
    r, g, b = rgb
    return r > 200 and b > 200 and g < 60

design = pathlib.Path(sys.argv[1]).resolve()
out = design / 'exports' / 'png'
out.mkdir(parents=True, exist_ok=True)

with tempfile.TemporaryDirectory() as tmp:
    copy = pathlib.Path(tmp) / 'design'
    shutil.copytree(design, copy, ignore=shutil.ignore_patterns('exports'))
    for page in sorted((copy / 'screens').glob('*.html')):
        html = page.read_text(encoding='utf-8')
        fit = 'screen--fit' in html or 'screen--overlay' in html
        page.write_text(
            html.replace('</head>', '<style>html,body{background:#ff00ff!important;width:402px!important;margin:0!important}</style></head>', 1),
            encoding='utf-8')
        target = out / f'{page.stem}.png'
        height = HEIGHT if fit else TALL
        subprocess.run([
            CHROME, '--headless=new', '--disable-gpu', '--hide-scrollbars',
            f'--force-device-scale-factor={SCALE}', f'--window-size={WIDTH},{height}',
            '--virtual-time-budget=3000', f'--screenshot={target}', page.as_uri(),
        ], check=True, capture_output=True)
        img = Image.open(target).convert('RGB')
        if not fit:
            # Cut the magenta below the screen; never shorter than one viewport.
            w, h = img.size
            bottom = h
            while bottom > HEIGHT * SCALE and all(is_mark(img.getpixel((x, bottom - 1))) for x in (2, w // 2, w - 3)):
                bottom -= 1
            img = img.crop((0, 0, w, bottom))
        img.save(target)
        print(f'{target.name} {img.size[0]}x{img.size[1]}')

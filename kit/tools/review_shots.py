"""Build the Track B / C review screenshots for one sprint: design | app | diff, per screen.

Usage (from the repo root, the worktree D:\\tablebooking-customer or D:\\tablebooking-restaurant):
    python tools/review_shots.py B5 test/screens/welcome_test.dart test/screens/otp_test.dart
    python tools/review_shots.py B5 --no-test <files>   (rebuild images and titles only, no flutter run)
    python tools/review_shots.py B5 --no-test <files>   (rebuild images and titles only; no flutter run)

The sprint id picks the app (TRACKS): B sprints use customer_app/ and design/customer/,
C sprints use restaurant_app/ and design/restaurant/.
Golden test paths are relative to the app folder. Needs no app, device or emulator.
1. Regenerates the sprint's goldens: `flutter test --no-pub --update-goldens <files>` (one process).
2. Finds each screen from `expectScreenGolden(tester, '<name>')` in those files. A golden is
   paired with the design export of the same name: design/<design>/exports/png/<name>.png
   (run `python tools/export_design_png.py design/<design>` first). A golden named
   `<name>-320` or `<name>-360` is a narrow-width check and is shown without a diff.
3. Runs tools/visual_diff.py per pair and saves into review/<sprint>/ (git-ignored):
   <name>.png (design | app | diff, titled with id, diff % and verdict), <name>-cut<N>.png
   (viewport-height cuts of long screens), <name>-report.txt, <name>-diff.png, and index.html.
The verdict is the reviewer's (`VERDICT:` in review/<sprint>/<name>-review.txt) when present,
else the diff's: MATCH (0 bands) or CHECK (N bands). The script never says a screen passes.
Prints the "Review screenshots" section every reply must end with.
"""
import html
import re
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
TRACKS = {"B": ("customer_app", "customer"), "C": ("restaurant_app", "restaurant")}  # sprint letter → app, design
APP = ROOT / "customer_app"
DESIGN_NAME = "customer"
DESIGN = ROOT / "design" / DESIGN_NAME / "exports" / "png"
GOLDENS = APP / "test" / "goldens"
VIEWPORT = 874 * 2  # one screen height at 2x
TITLE_H = 70
GAP = 24

sys.path.insert(0, str(ROOT / "tools"))
import visual_diff  # noqa: E402


def set_track(sprint):
    """Point APP, DESIGN and GOLDENS at the app of the sprint's track (B or C)."""
    global APP, DESIGN_NAME, DESIGN, GOLDENS
    if sprint[:1].upper() not in TRACKS:
        sys.exit(f"Unknown track in sprint id {sprint!r}; expected one of: {', '.join(TRACKS)}.")
    app, DESIGN_NAME = TRACKS[sprint[:1].upper()]
    APP = ROOT / app
    DESIGN = ROOT / "design" / DESIGN_NAME / "exports" / "png"
    GOLDENS = APP / "test" / "goldens"


def font(size):
    for name in ("arialbd.ttf", "arial.ttf", "DejaVuSans-Bold.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def golden_names(test_files):
    names = []
    for f in test_files:
        src = (APP / f).read_text(encoding="utf-8")
        for n in re.findall(r"expectScreenGolden\(\s*\w+\s*,\s*'([^']+)'", src):
            if n not in names:
                names.append(n)
    return names


def diff_stats(report):
    pct = re.search(r"Changed pixels: ([\d.]+)%", report)
    bands = re.search(r"Changed bands: (\d+)", report)
    size = "WIDTH DIFFERS" in report or "HEIGHT DIFFERS" in report
    return (float(pct.group(1)) if pct else None), (int(bands.group(1)) if bands else None), size


def verdict_for(out, name, bands, size_issue):
    review = out / f"{name}-review.txt"
    if review.exists():
        m = re.search(r"VERDICT:\s*(PASS|FAIL)", review.read_text(encoding="utf-8"))
        if m:
            return m.group(1) + " (reviewer)"
    if size_issue:
        return "FAIL (size differs)"
    return "MATCH (0 bands)" if bands == 0 else f"CHECK ({bands} bands)"


def side_by_side(panels, title):
    """panels: list of (label, image). Returns one image with a title bar."""
    h = max(im.size[1] for _, im in panels)
    w = sum(im.size[0] for _, im in panels) + GAP * (len(panels) + 1)
    canvas = Image.new("RGB", (w, h + TITLE_H + 40), "white")
    d = ImageDraw.Draw(canvas)
    d.text((GAP, 18), title, fill=(20, 20, 20), font=font(30))
    x = GAP
    for label, im in panels:
        d.text((x, TITLE_H), label, fill=(90, 90, 90), font=font(22))
        canvas.paste(im, (x, TITLE_H + 34))
        x += im.size[0] + GAP
    return canvas


def save_cuts(img, out, name):
    body = img.size[1] - TITLE_H - 34
    if body <= VIEWPORT:
        return []
    cuts = []
    head = img.crop((0, 0, img.size[0], TITLE_H + 34))
    for i, top in enumerate(range(TITLE_H + 34, img.size[1], VIEWPORT), 1):
        part = img.crop((0, top, img.size[0], min(img.size[1], top + VIEWPORT)))
        cut = Image.new("RGB", (img.size[0], head.size[1] + part.size[1]), "white")
        cut.paste(head, (0, 0))
        cut.paste(part, (0, head.size[1]))
        p = out / f"{name}-cut{i}.png"
        cut.save(p)
        cuts.append(p)
    return cuts


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # cp1252 console vs non-ASCII names
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    no_test = "--no-test" in sys.argv  # rebuild images and titles only (e.g. after reviews)
    args = [a for a in sys.argv[1:] if a != "--no-test"]
    sprint, files = args[0], args[1:]
    set_track(sprint)
    out = ROOT / "review" / sprint
    out.mkdir(parents=True, exist_ok=True)

    if no_test:
        test_note = "goldens regenerated (earlier run; images rebuilt only)"
    else:
        run = subprocess.run(["flutter", "test", "--no-pub", "--update-goldens", *files], cwd=APP,
                             capture_output=True, text=True, encoding="utf-8", errors="replace",
                             shell=sys.platform == "win32")
        test_note = "goldens regenerated" if run.returncode == 0 else \
            "flutter test FAILED (exit %d); last lines:\n%s" % (run.returncode, "\n".join(run.stdout.splitlines()[-15:]))

    rows = []
    for name in golden_names(files):
        golden = GOLDENS / f"{name}.png"
        narrow = re.search(r"-(320|360)$", name)
        if not golden.exists():
            rows.append({"name": name, "error": f"no golden {golden}"})
            continue
        if narrow:
            img = side_by_side([(f"app at {narrow.group(1)} px", Image.open(golden).convert("RGB"))],
                               f"{sprint} · {name} · narrow check (no design)")
            p = out / f"{name}.png"
            img.save(p)
            rows.append({"name": name, "image": p, "pct": None, "verdict": "narrow check", "cuts": save_cuts(img, out, name)})
            continue
        design = DESIGN / f"{name}.png"
        if not design.exists():
            rows.append({"name": name, "error": f"no design PNG {design} (run tools/export_design_png.py design/{DESIGN_NAME})"})
            continue
        prefix = str(out / name)
        visual_diff.main(str(design), str(golden), prefix)
        report = Path(prefix + "-report.txt").read_text(encoding="utf-8")
        pct, bands, size_issue = diff_stats(report)
        verdict = verdict_for(out, name, bands, size_issue)
        img = side_by_side([("DESIGN", Image.open(design).convert("RGB")),
                            ("APP", Image.open(golden).convert("RGB")),
                            ("DIFF (red = changed)", Image.open(prefix + "-diff.png").convert("RGB"))],
                           f"{sprint} · {name} · diff {pct if pct is not None else '?'}% · {verdict}")
        p = out / f"{name}.png"
        img.save(p)
        rows.append({"name": name, "image": p, "pct": pct, "verdict": verdict, "cuts": save_cuts(img, out, name)})

    write_index(out, sprint, rows, test_note)
    print_section(out, rows, test_note)


def write_index(out, sprint, rows, test_note):
    parts = [f"<!doctype html><meta charset='utf-8'><title>{sprint} review</title>",
             "<style>body{font:15px system-ui;margin:24px;background:#f4f4f4}img{max-width:100%;border:1px solid #ccc;background:#fff}"
             "section{margin:0 0 40px}h2{margin:8px 0}.e{color:#b00}</style>",
             f"<h1>{sprint}: design | app | diff</h1><p>{html.escape(test_note).replace(chr(10), '<br>')}</p>"]
    for r in rows:
        if "error" in r:
            parts.append(f"<section><h2>{html.escape(r['name'])}</h2><p class='e'>{html.escape(r['error'])}</p></section>")
            continue
        pct = "—" if r["pct"] is None else f"{r['pct']}%"
        cuts = " ".join(f"<a href='{c.name}'>cut {i}</a>" for i, c in enumerate(r["cuts"], 1))
        parts.append(f"<section><h2>{html.escape(r['name'])} · diff {pct} · {html.escape(r['verdict'])}</h2>"
                     f"<p><a href='{r['name']}-report.txt'>report</a> {cuts}</p><img src='{r['image'].name}'></section>")
    (out / "index.html").write_text("\n".join(parts), encoding="utf-8")


def print_section(out, rows, test_note):
    win = lambda p: str(p).replace("/", "\\")  # noqa: E731
    print("\n## Review screenshots")
    print(f"- Folder: {win(out)}\\")
    print(f"- Index: {win(out / 'index.html')}")
    if not test_note.startswith("goldens regenerated"):
        print(f"- NOTE: {test_note.splitlines()[0]}")
    for r in rows:
        if "error" in r:
            print(f"- {r['name']}: NOT BUILT: {r['error']}")
        else:
            pct = "—" if r["pct"] is None else f"{r['pct']}%"
            print(f"- {win(r['image'])}: diff {pct}, {r['verdict']}")


if __name__ == "__main__":
    main()

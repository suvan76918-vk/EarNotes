import io, pathlib, sys
import numpy as np
from PIL import Image
from fontTools.pens.recordingPen import RecordingPen
from fontTools.svgLib.path import parse_path
from playwright.sync_api import sync_playwright
import parts
from parts import INK, PAPER, CORAL
OUT = pathlib.Path(__file__).resolve().parent.parent; WORK = pathlib.Path(__file__).parent
f = lambda v: f"{v:.2f}".rstrip("0").rstrip(".")


def outline(d, width):
    """A round-ended stroke as solid shapes. Each smooth run becomes one shape; they overlap at the corners."""
    pen = RecordingPen(); parse_path(d, pen); runs, run, here, first = [], [], None, None
    def add(p):
        nonlocal run
        p = [np.array(q, float) for q in p]
        if np.linalg.norm(p[3] - p[0]) < 1e-6: return
        if run:
            a, b = run[-1][3] - run[-1][2], p[1] - p[0]
            if a @ b / np.linalg.norm(a) / np.linalg.norm(b) < np.cos(np.radians(1)): runs.append(run); run = []
        run.append(p)
    for kind, pts in pen.value:
        if kind == "moveTo":
            if run: runs.append(run); run = []
            here = first = pts[0]
        elif kind == "lineTo" or kind == "closePath":
            to = np.array(pts[0] if pts else first, float); a = np.array(here, float); add([a, a + (to - a) / 3, a + (to - a) * 2 / 3, to]); here = tuple(to)
        elif kind == "curveTo": add([here, *pts]); here = pts[-1]
    if run: runs.append(run)
    r, shapes = width / 2, []
    for run in runs:
        def side(sign):
            out = []
            for p in run:
                straight = abs(np.cross(p[3] - p[0], p[1] - p[0])) + abs(np.cross(p[3] - p[0], p[2] - p[0])) < 1e-6
                n = 1 if straight else 6
                for t0 in np.arange(n) / n:
                    seg = []
                    for t in (t0, t0 + 1 / n):
                        u = 1 - t; P = u**3*p[0] + 3*u*u*t*p[1] + 3*u*t*t*p[2] + t**3*p[3]
                        V = 3*u*u*(p[1]-p[0]) + 6*u*t*(p[2]-p[1]) + 3*t*t*(p[3]-p[2]); A = 6*u*(p[2]-2*p[1]+p[0]) + 6*t*(p[3]-2*p[2]+p[1])
                        L = np.linalg.norm(V); N = np.array([V[1], -V[0]]) / L * sign
                        seg.append((P + N * r, V * (1 + sign * r * np.cross(V, A) / L**3)))
                    (a, da), (b, db) = seg; out.append((a, a + da / n / 3, b - db / n / 3, b))
            return out
        one, two = side(1), [s[::-1] for s in side(-1)[::-1]]
        c = lambda s: "C" + " ".join(f"{f(q[0])} {f(q[1])}" for q in s[1:])
        xy = lambda q: f"{f(q[0])} {f(q[1])}"
        shapes.append(f"M{xy(one[0][0])}" + "".join(map(c, one)) + f"A{f(r)} {f(r)} 0 0 1 {xy(two[0][0])}" + "".join(map(c, two)) + f"A{f(r)} {f(r)} 0 0 1 {xy(one[0][0])}Z")
    return "".join(shapes)


np.cross = lambda a, b: a[0] * b[1] - a[1] * b[0]
fill = lambda d, c: f'<path fill="{c}" d="{d}"/>'
def symbol(ink, line, w=parts.WEIGHT): return fill(outline(parts.LOOP, w), ink) + fill(outline(parts.JOINED, w) + f"M78 {f(47 - w/2)}H{f(77.85 + w/2)}L{f(78 + w/2)} 47H78Z", line)
def word(ink):
    ds, w = parts.letters(); return f'<g transform="translate(97 0)">' + fill("".join(outline(d, parts.WEIGHT) for d in ds), ink) + "</g>", 97 + w
def svg(box, body, title="EarNotes"): return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{box}" role="img" aria-label="{title}"><title>{title}</title>{body}</svg>\n'
_, W = word(INK); LOGO, SYM = f"10.5 -6.5 {W - 10.5:.1f} 104", "10.5 4.5 74 92.1"  # cropped to the artwork
def logo(ink, line): return svg(LOGO, symbol(ink, line) + word(ink)[0])
def tile(rounded=True, small=False):
    """The app icon. Tiny sizes get a thicker, larger, plain version."""
    size, w = (74, 16) if small else (68, 14)
    k = size / 92; x, y = 50 - 47.5 * k, 50 - 50.5 * k
    back = "" if small else '<radialGradient id="g" cx=".82" cy=".08" r="1.05"><stop offset="0" stop-color="#5B1BE0"/><stop offset=".55" stop-color="#2A0E5C"/><stop offset="1" stop-color="#14081F"/></radialGradient>'
    return svg("0 0 100 100", f'{back}<rect width="100" height="100" rx="{22 if rounded else 0}" fill="{INK if small else "url(#g)"}"/>'
               f'<g transform="translate({x:.2f} {y:.2f}) scale({k:.4f})">{symbol(PAPER, CORAL, w)}</g>', "EarNotes app icon")


files = {"logo/earnotes-logo-on-light": logo(INK, CORAL), "logo/earnotes-logo-on-dark": logo(PAPER, CORAL), "logo/earnotes-logo-black": logo("#000000", "#000000"), "logo/earnotes-logo-white": logo(PAPER, PAPER),
         "symbol/earnotes-symbol-on-light": svg(SYM, symbol(INK, CORAL)), "symbol/earnotes-symbol-on-dark": svg(SYM, symbol(PAPER, CORAL)),
         "symbol/earnotes-symbol-black": svg(SYM, symbol("#000000", "#000000")), "symbol/earnotes-symbol-white": svg(SYM, symbol(PAPER, PAPER)),
         "app-icon/earnotes-icon": tile(), "app-icon/earnotes-icon-square": tile(False), "app-icon/earnotes-icon-small": tile(small=True)}
for d in ("logo", "symbol", "app-icon"): (OUT / d).mkdir(parents=True, exist_ok=True)
for name, s in files.items(): (OUT / f"{name}.svg").write_text(s, "utf-8")

I = {k.split("/")[1].removeprefix("earnotes-"): v for k, v in files.items()}
def show(key, style): return I[key].replace("<svg ", f'<svg style="{style}" ', 1).replace('id="g"', f'id="g{abs(hash(style)) % 9999}"').replace("url(#g)", f"url(#g{abs(hash(style)) % 9999})")
sw = lambda c, n, t: f'<div style="background:{c};color:{t};height:92px;border-radius:12px;padding:14px;box-sizing:border-box;flex:1;{"border:1px solid #ddd" if c == PAPER else ""}"><b>{n}</b><br>{c}</div>'
guide = f'''<meta charset=utf-8><style>@page{{size:1123px 1370px;margin:0}}*{{-webkit-print-color-adjust:exact}}body{{margin:0;width:1123px;height:1370px;font:15px/1.5 "Segoe UI";color:{INK};background:#fff}}
.p{{padding:0 64px}}h2{{font:600 17px "Segoe UI";margin:34px 0 12px}}.b{{border-radius:16px;display:flex;align-items:center;justify-content:center}}.g{{display:flex;gap:18px}}</style>
<div style="background:{INK};height:380px;border-radius:0" class=b>{show("logo-on-dark", "width:720px")}</div><div class=p>
<h2>The idea</h2><div class=g style="align-items:center;gap:36px">{show("symbol-on-light", "height:150px")}<div style="max-width:700px;font-size:18px">The first letter is an ear. The coral line across it is a line of writing. You hear it, and it is written down. Every letter was drawn for this name, so it is not typed in a font.</div></div>
<h2>Versions</h2><div class=g><div class=b style="flex:1;height:130px;border:1px solid #ddd">{show("logo-on-light", "width:200px")}</div><div class=b style="flex:1;height:130px;background:{INK}">{show("logo-on-dark", "width:201px")}</div><div class=b style="flex:1;height:130px;border:1px solid #ddd">{show("logo-black", "width:202px")}</div><div class=b style="flex:1;height:130px;background:{CORAL}">{show("logo-white", "width:203px")}</div></div>
<h2>App icon</h2><div class=g style="align-items:flex-end;gap:30px">{show("icon", "width:150px")}{show("icon", "width:96px")}{show("icon", "width:64px")}{show("icon-small", "width:32px")}{show("icon-small", "width:24px")}{show("icon-small", "width:16px")}<span style="max-width:420px">Sizes of 32 and below use a thicker, plainer drawing so it stays clear in the taskbar.</span></div>
<h2>Colours</h2><div class=g>{sw(INK, "Night", "#fff")}{sw(CORAL, "Coral", INK)}{sw("#5B1BE0", "Violet, app icon only", "#fff")}{sw(PAPER, "White", INK)}</div>
<div class=g style="gap:60px"><div style="flex:1"><h2>Do</h2>Leave empty space around it, at least as wide as the letter "o".<br>Use the full logo 80 pixels (20 mm) wide or more. Below that, use the symbol.<br>On photos or busy colours, use the all-white or all-black version.</div>
<div style="flex:1"><h2>Do not</h2>Stretch it, tilt it, or add shadows and outlines.<br>Recolour the letters, or put the coral line on red or orange.<br>Retype the name in a font next to the symbol.</div></div></div>'''
with sync_playwright() as p:
    b = p.chromium.launch(); q = b.new_page()
    def shot(s, w, h=None):
        vb = [float(v) for v in s.split('viewBox="')[1].split('"')[0].split()]; h = h or round(w * vb[3] / vb[2])
        q.set_viewport_size({"width": w, "height": h}); q.set_content(f'<style>body{{margin:0}}svg{{display:block;width:{w}px;height:{h}px}}</style>{s}')
        return Image.open(io.BytesIO(q.screenshot(omit_background=True))).convert("RGBA")
    for name, s in files.items():
        if name.startswith("logo/"): shot(s, 2400).save(OUT / f"{name}.png", optimize=True)
        elif name.startswith("symbol/"): shot(s, 1024).save(OUT / f"{name}.png", optimize=True)
    icon = {n: shot(files["app-icon/earnotes-icon-small" if n <= 32 else "app-icon/earnotes-icon"], n) for n in (16, 20, 24, 32, 40, 48, 64, 128, 256, 512, 1024)}
    for n in (32, 64, 128, 256, 512, 1024): icon[n].save(OUT / f"app-icon/earnotes-icon-{n}.png", optimize=True)
    shot(files["app-icon/earnotes-icon-square"], 512).save(OUT / "app-icon/earnotes-icon-square-512.png", optimize=True)
    icon[256].save(OUT / "app-icon/earnotes.ico", sizes=[(n, n) for n in icon if n <= 256], append_images=[i for n, i in icon.items() if n < 256])
    q.set_viewport_size({"width": 1123, "height": 1370}); q.set_content(guide); q.screenshot(path=str(WORK / "guide.png")); q.pdf(path=str(OUT / "EarNotes logo guide.pdf"), prefer_css_page_size=True, print_background=True)
    # checks: the solid shapes must match the original strokes, and nothing may be cut off
    ds, w = parts.letters(); strokes = svg(LOGO, parts.ear("#000000") + '<g transform="translate(97 0)">' + "".join(parts.path(d, "#000000") for d in ds) + "</g>")
    a, c = (np.asarray(shot(s, 1600))[..., 3].astype(int) for s in (strokes, files["logo/earnotes-logo-black"]))
    print("pixels that differ from the drawing:", int((abs(a - c) > 128).sum()), "of", a.size)
    for name in ("logo/earnotes-logo-black", "symbol/earnotes-symbol-black"):
        vb = files[name].split('viewBox="')[1].split('"')[0]; x, y, vw, vh = map(float, vb.split())
        big = np.asarray(shot(files[name].replace(vb, f"{x-5} {y-5} {vw+10} {vh+10}"), 1600))[..., 3] > 128; k = (vw + 10) / 1600
        r, cc = np.where(big.any(1))[0], np.where(big.any(0))[0]; print(name, "margins l,t,r,b:", [round(v, 1) for v in (cc[0]*k-5, r[0]*k-5, vw+5-cc[-1]*k, vh+5-r[-1]*k)])
    b.close()
lum = lambda h: sum(m * (v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4) for m, v in zip((.2126, .7152, .0722), (int(h[i:i+2], 16) / 255 for i in (1, 3, 5))))
con = lambda a, b: (max(lum(a), lum(b)) + .05) / (min(lum(a), lum(b)) + .05)
print("contrast: letters on white %.1f, coral on white %.1f, coral on night %.1f" % (con(INK, PAPER), con(CORAL, PAPER), con(CORAL, INK)))
ico = Image.open(OUT / "app-icon/earnotes.ico"); print("ico sizes:", sorted(s[0] for s in ico.info["sizes"]))
sheet = Image.new("RGB", (900, 260), "#F0F0F0"); sheet.paste("#202020", (0, 130, 900, 260)); x = 20
for n in (16, 20, 24, 32, 48, 64):
    ico.size = (n, n); i = ico.copy().convert("RGBA").resize((n * 2, n * 2) if n < 48 else (n, n), Image.Resampling.NEAREST)
    for y in (30, 160): sheet.paste(i, (x, y), i)
    x += i.width + 40
sheet.save(WORK / "ico.png")

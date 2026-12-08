pkill -9 -f vc_bot.py 2>/dev/null; source botenv/bin/activate && pip install -q -U pillow yt-dlp && (pip install -q tgcrypto psutil >/dev/null 2>&1 || true) && cat << 'VCUI_EOF' > vc_ui.py
# -*- coding: utf-8 -*-
"""
vc_ui.py  --  DEEP · Monster Audio Setup
Telegram VC screen-share ke liye premium UI (sirf Pillow chahiye, Termux par chalta hai)

Do themes:  "synthwave"  aur  "rgb"

Left  : VC me jitne bande hain (naam, speaking wave, mic, optional photo)
Right : Python server terminal (log lines, loading bar, CPU / RAM / ping / uptime)

Install (Termux):   pkg install python python-pillow      (psutil optional: pkg install python-psutil)
Test karo      :    python vc_ui.py demo       ->  demo_synthwave.png , demo_rgb.png
"""
import os, sys, time, math, random, collections, asyncio, threading, urllib.request
from functools import lru_cache
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageChops

W, H = 1920, 1080
START = time.time()
LANCZOS = Image.LANCZOS
BICUBIC = Image.BICUBIC


# ═════════════════════════════ fonts ═════════════════════════════
_FONT_DIRS = ["./fonts", "/system/fonts", "/usr/share/fonts", "/usr/local/share/fonts",
              "/data/data/com.termux/files/usr/share/fonts", os.path.expanduser("~/.fonts"),
              os.path.expanduser("~/fonts")]
_ROLES = {
    "reg":   ["Inter-Regular.otf", "Inter-Regular.ttf", "Roboto-Regular.ttf", "DejaVuSans.ttf", "NotoSans-Regular.ttf"],
    "semi":  ["Inter-SemiBold.otf", "Inter-SemiBold.ttf", "Roboto-Medium.ttf", "Roboto-Bold.ttf", "DejaVuSans-Bold.ttf", "NotoSans-Bold.ttf"],
    "bold":  ["Inter-Bold.otf", "Inter-Bold.ttf", "Roboto-Bold.ttf", "DejaVuSans-Bold.ttf", "NotoSans-Bold.ttf"],
    "serif": ["Cardo-Bold.ttf", "NotoSerif-Bold.ttf", "DroidSerif-Bold.ttf", "DejaVuSerif-Bold.ttf"],
    "uni":   ["NotoSansDevanagari-Regular.ttf", "NotoSansDevanagari-Bold.ttf", "NotoSansDevanagariUI-Regular.ttf", "Mukta-Regular.ttf",
              "NotoSansCJK-Regular.ttc", "DroidSansFallback.ttf", "DejaVuSans.ttf"],
    "mono":  ["DejaVuSansMono.ttf", "RobotoMono-Regular.ttf", "DroidSansMono.ttf", "NotoSansMono-Regular.ttf", "CutiveMono-Regular.ttf"],
}
_DL_BASE = "https://github.com/dejavu-fonts/dejavu-fonts/raw/version_2_37/ttf/"
_DL_FILES = ["DejaVuSans.ttf", "DejaVuSans-Bold.ttf", "DejaVuSansMono.ttf", "DejaVuSerif-Bold.ttf"]
_index = None
_tried_dl = False


def _build_index():
    idx = {}
    for d in _FONT_DIRS:
        if not os.path.isdir(d):
            continue
        for root, _, files in os.walk(d):
            for f in files:
                if f.lower().endswith((".ttf", ".otf")) and "[" not in f:
                    idx.setdefault(f, os.path.join(root, f))
    return idx


def _download_fonts():
    global _tried_dl
    if _tried_dl:
        return
    _tried_dl = True
    os.makedirs("fonts", exist_ok=True)
    for f in _DL_FILES:
        p = os.path.join("fonts", f)
        if not os.path.exists(p):
            try:
                urllib.request.urlretrieve(_DL_BASE + f, p)
            except Exception:
                pass


@lru_cache(maxsize=256)
def font(role, size):
    global _index
    if _index is None:
        _index = _build_index()
    for attempt in (0, 1):
        for name in _ROLES[role]:
            if name in _index:
                try:
                    return ImageFont.truetype(_index[name], int(size))
                except Exception:
                    pass
        if attempt == 0:
            _download_fonts()
            _index = _build_index()
    try:
        return ImageFont.load_default(int(size))
    except TypeError:
        return ImageFont.load_default()


# ═════════════════════════════ colour / gradient helpers ═════════════════════════════
def C(h, a=None):
    h = h.lstrip("#")
    t = tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
    return t if a is None else t + (int(a),)


def mix(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(len(a)))


def ramp(stops, t):
    if t <= stops[0][0]:
        return stops[0][1]
    for (p0, c0), (p1, c1) in zip(stops, stops[1:]):
        if t <= p1:
            return mix(c0, c1, (t - p0) / (p1 - p0) if p1 > p0 else 0)
    return stops[-1][1]


def grad(size, stops, d=(0, 1), res=96):
    """multi-stop gradient. d = direction vector, (0,1)=upar se neeche, (1,1)=left-top se right-bottom"""
    dx, dy = d
    n = math.hypot(dx, dy) or 1
    dx, dy = dx / n, dy / n
    sw = res if abs(dx) > 1e-6 else 2
    sh = res if abs(dy) > 1e-6 else 2
    mode = "RGBA" if len(stops[0][1]) == 4 else "RGB"
    im = Image.new(mode, (sw, sh))
    px = im.load()
    for y in range(sh):
        for x in range(sw):
            u = (x + .5) / sw - .5
            v = (y + .5) / sh - .5
            t = (u * dx + v * dy) / (abs(dx) + abs(dy)) + .5
            px[x, y] = ramp(stops, min(1, max(0, t)))
    return im.resize(size, BICUBIC)


def rr_mask(size, r, inset=0.0, ss=4):
    w, h = size
    m = Image.new("L", (w * ss, h * ss), 0)
    i = inset * ss
    ImageDraw.Draw(m).rounded_rectangle((i, i, w * ss - 1 - i, h * ss - 1 - i), max(0, (r - inset)) * ss, fill=255)
    return m.resize((w, h), LANCZOS)


def comp(img, layer, pos):
    """alpha_composite jo negative / bahar ki position bhi sambhal le"""
    x, y = int(pos[0]), int(pos[1])
    w, h = layer.size
    sx, sy = max(0, -x), max(0, -y)
    dx, dy = max(0, x), max(0, y)
    ex, ey = min(w, img.width - x), min(h, img.height - y)
    if ex <= sx or ey <= sy:
        return
    img.alpha_composite(layer.crop((sx, sy, ex, ey)), (dx, dy))


def fill_rr(img, box, r, color):
    x0, y0, x1, y1 = [int(v) for v in box]
    w, h = x1 - x0, y1 - y0
    if w <= 0 or h <= 0:
        return
    m = rr_mask((w, h), r)
    a = color[3] if len(color) == 4 else 255
    lay = Image.new("RGBA", (w, h), tuple(color[:3]) + (255,))
    lay.putalpha(m.point(lambda v: v * a // 255))
    comp(img, lay, (x0, y0))


def stroke_rr(img, box, r, color, width=1.0):
    x0, y0, x1, y1 = [int(v) for v in box]
    w, h = x1 - x0, y1 - y0
    if w <= 0 or h <= 0:
        return
    ring = ImageChops.subtract(rr_mask((w, h), r), rr_mask((w, h), r, inset=width))
    a = color[3] if len(color) == 4 else 255
    lay = Image.new("RGBA", (w, h), tuple(color[:3]) + (255,))
    lay.putalpha(ring.point(lambda v: v * a // 255))
    comp(img, lay, (x0, y0))


def blob(img, cx, cy, rx, ry, col, alpha, q=4):
    w, h = img.size
    lay = Image.new("RGBA", (w // q, h // q), (0, 0, 0, 0))
    ImageDraw.Draw(lay).ellipse(((cx - rx) / q, (cy - ry) / q, (cx + rx) / q, (cy + ry) / q),
                                fill=tuple(col[:3]) + (int(255 * alpha),))
    lay = lay.filter(ImageFilter.GaussianBlur(max(rx, ry) / q * .42)).resize((w, h), BICUBIC)
    img.alpha_composite(lay)


def alpha_lines(img, segs, color):
    """patli transparent rekhayen (ImageDraw RGBA par blend nahi karta, isliye alag layer)"""
    lay = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ld = ImageDraw.Draw(lay)
    for seg in segs:
        ld.line(seg, fill=color)
    img.alpha_composite(lay)


def tw(f, s, sp=0):
    if not sp:
        return f.getlength(s)
    return sum(f.getlength(c) for c in s) + sp * (len(s) - 1)


def txt(d, xy, s, f, fill, sp=0, anchor="l"):
    x, y = xy
    w = tw(f, s, sp)
    if anchor == "m":
        x -= w / 2
    elif anchor == "r":
        x -= w
    if not sp:
        d.text((x, y), s, font=f, fill=fill, anchor="lm")
        return w
    for ch in s:
        d.text((x, y), ch, font=f, fill=fill, anchor="lm")
        x += f.getlength(ch) + sp
    return w


# ═════════════════════════════ themes ═════════════════════════════
THEMES = {
    "rgb": dict(
        a1=C("#ff3b5c"), a2=C("#27f59a"), a3=C("#3b82ff"),
        acc=C("#e9ecf5"), acc2=C("#9aa3b8"), ok=C("#27f59a"), wait=C("#ffc247"), err=C("#ff5f57"),
        border=[(0, C("#ff3b5c")), (.30, C("#c14bff")), (.55, C("#3b82ff")), (.80, C("#27f59a")), (1, C("#ff3b5c"))],
        pbg=(C("#12121a", 245), C("#08080c", 250)), blur=0,
        word=[(0, C("#ffffff")), (.55, C("#b9c0d4")), (1, C("#7c8499"))], word_glow=C("#508cff", 90),
        glow=C("#508cff", 90), ring=[(0, C("#ff3b5c")), (.25, C("#c14bff")), (.5, C("#3b82ff")), (.75, C("#27f59a")), (1, C("#ff3b5c"))],
        av=(C("#ff3b5c"), C("#3b82ff")), bg="rgb"),
    "synthwave": dict(
        a1=C("#ff5fb0"), a2=C("#ffc15e"), a3=C("#9b5cff"),
        acc=C("#fff0f8"), acc2=C("#d6a6c9"), ok=C("#ffc15e"), wait=C("#ff9ad2"), err=C("#ff6b6b"),
        border=[(0, C("#ffb4dc")), (.35, C("#ff5fb0")), (.65, C("#9b5cff")), (1, C("#ffc15e"))],
        pbg=(C("#160430", 148), C("#0c021e", 168)), blur=18,
        word=[(0, C("#fff2c2")), (.55, C("#ffa6d6")), (1, C("#c46bff"))], word_glow=C("#ff5fb0", 100),
        glow=C("#ff5fb0", 102), ring=[(0, C("#ffb4dc")), (.3, C("#ff5fb0")), (.6, C("#9b5cff")), (.85, C("#ffc15e")), (1, C("#ffb4dc"))],
        av=(C("#ff5fb0"), C("#9b5cff")), bg="synth"),
}


# ═════════════════════════════ backgrounds ═════════════════════════════
def _stars(img, n, seed, col=(255, 255, 255), ymax=H):
    rnd = random.Random(seed)
    lay = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    for _ in range(n):
        x, y = rnd.uniform(0, W), rnd.uniform(0, ymax)
        s = rnd.choice([1, 1, 1.5, 2])
        a = int(255 * rnd.uniform(.25, .9))
        d.ellipse((x - s, y - s, x + s, y + s), fill=col + (a,))
    glow = lay.filter(ImageFilter.GaussianBlur(3))
    img.alpha_composite(glow)
    img.alpha_composite(lay)


def _vignette(img, strength=.55):
    m = Image.new("L", (64, 36), 0)
    px = m.load()
    for y in range(36):
        for x in range(64):
            u, v = (x / 63 - .5) * 2 / 1.2, (y / 35 - .4) * 2 / 1.0
            r = math.hypot(u, v)
            px[x, y] = int(255 * strength * min(1, max(0, (r - .55) / .65)))
    m = m.resize((W, H), BICUBIC)
    lay = Image.new("RGBA", (W, H), (0, 0, 0, 255))
    lay.putalpha(m)
    img.alpha_composite(lay)


def _noise(img, amount=.035):
    n = Image.effect_noise((W, H), 70).convert("RGBA")
    base = img.copy()
    img.paste(Image.blend(base, n, amount))


def bg_rgb():
    img = grad((W, H), [(0, C("#07070c")), (1, C("#030305"))], (0, 1)).convert("RGBA")
    blob(img, 160, 40, 900, 560, C("#ff285a"), .30)
    blob(img, 1900, 1080, 900, 640, C("#286eff"), .34)
    blob(img, 1060, 1180, 700, 400, C("#1effa0"), .18)
    g = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(g)
    for x in range(0, W, 80):
        d.line((x, 0, x, H), fill=(255, 255, 255, 9))
    for y in range(0, H, 80):
        d.line((0, y, W, y), fill=(255, 255, 255, 9))
    m = Image.new("L", (64, 36), 0)
    px = m.load()
    for y in range(36):
        for x in range(64):
            r = math.hypot((x / 63 - .5) * 2, (y / 35 - .4) * 2)
            px[x, y] = int(255 * max(0, 1 - r / 1.0))
    g.putalpha(ImageChops.multiply(g.getchannel("A"), m.resize((W, H), BICUBIC)))
    img.alpha_composite(g)
    _stars(img, 50, 1)
    _vignette(img)
    return img


def bg_synth():
    img = grad((W, H), [(0, C("#0c0222")), (.38, C("#240a52")), (.62, C("#6a1b86")), (.82, C("#d93b86")), (1, C("#ffa95a"))], (0, 1)).convert("RGBA")
    _stars(img, 60, 3, ymax=560)
    HZ = 640
    # sun (aadha gola, slits ke saath)
    sw, sh = 880, 410
    sun = grad((sw, sh), [(0, C("#ffe9a8")), (.35, C("#ffb35e")), (.70, C("#ff4f9a")), (1, C("#b33ad8"))], (0, 1)).convert("RGBA")
    m = Image.new("L", (sw * 2, sh * 2), 0)
    ImageDraw.Draw(m).pieslice((0, 0, sw * 2 - 1, sh * 4 - 1), 180, 360, fill=255)
    m = m.resize((sw, sh), LANCZOS)
    md = ImageDraw.Draw(m)
    for a, b in ((.55, .59), (.72, .77), (.87, .92)):
        md.rectangle((0, int(sh * a), sw, int(sh * b)), fill=0)
    sun.putalpha(m.point(lambda v: int(v * .95)))
    comp(img, sun, (W // 2 - sw // 2, HZ - sh))
    # zameen (floor)
    fl = grad((W, H - HZ), [(0, C("#7a1d96")), (.45, C("#e0408f")), (1, C("#ffab5c"))], (0, 1)).convert("RGBA")
    fl.putalpha(Image.new("L", fl.size, 235))
    img.alpha_composite(fl, (0, HZ))
    gl = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gd = ImageDraw.Draw(gl)
    for i in range(-26, 27):
        gd.line((W / 2, HZ, W / 2 + i * 190, H), fill=(255, 150, 220, 95), width=2)
    N = 14
    for k in range(1, N + 1):
        t = (k / N) ** 2.1
        y = HZ + t * (H - HZ)
        gd.line((0, y, W, y), fill=(255, 150, 220, int(40 + 70 * t)), width=2)
    img.alpha_composite(gl)
    # horizon glow
    hz = Image.new("RGBA", (W, 60), (0, 0, 0, 0))
    ImageDraw.Draw(hz).rectangle((0, 28, W, 30), fill=(255, 217, 160, 255))
    hz = hz.filter(ImageFilter.GaussianBlur(10))
    comp(img, hz, (0, HZ - 30))
    line = grad((W, 2), [(0, C("#ffd9a0", 0)), (.5, C("#ffd9a0", 255)), (1, C("#ffd9a0", 0))], (1, 0))
    comp(img, line, (0, HZ))
    _vignette(img, .35)
    return img


# ═════════════════════════════ static building blocks ═════════════════════════════
def draw_panel(img, box, r, th):
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    pad = 130
    # shadow
    sm = Image.new("L", (w + 2 * pad, h + 2 * pad), 0)
    ImageDraw.Draw(sm).rounded_rectangle((pad, pad + 30, pad + w, pad + h + 30), r, fill=255)
    sm = sm.filter(ImageFilter.GaussianBlur(40))
    sh = Image.new("RGBA", sm.size, (0, 0, 0, 255))
    sh.putalpha(sm.point(lambda v: int(v * .6)))
    comp(img, sh, (x0 - pad, y0 - pad))
    # glow
    gm = Image.new("L", (w + 2 * pad, h + 2 * pad), 0)
    ImageDraw.Draw(gm).rounded_rectangle((pad + 10, pad + 10, pad + w - 10, pad + h - 10), r, fill=255)
    gm = gm.filter(ImageFilter.GaussianBlur(36))
    gc = th["glow"]
    gl = Image.new("RGBA", gm.size, tuple(gc[:3]) + (255,))
    gl.putalpha(gm.point(lambda v: int(v * gc[3] / 255 * .9)))
    comp(img, gl, (x0 - pad, y0 - pad))
    mask = rr_mask((w, h), r)
    # backdrop blur (sirf synthwave)
    if th["blur"]:
        reg = img.crop((x0, y0, x1, y1)).convert("RGB").filter(ImageFilter.GaussianBlur(th["blur"])).convert("RGBA")
        img.paste(reg, (x0, y0), mask)
    # fill
    fg = grad((w, h), [(0, th["pbg"][0]), (1, th["pbg"][1])], (0, 1)).convert("RGBA")
    fg.putalpha(ImageChops.multiply(fg.getchannel("A"), mask))
    comp(img, fg, (x0, y0))
    # top highlight
    hh = 140
    hl = grad((w, hh), [(0, (255, 255, 255, 18)), (1, (255, 255, 255, 0))], (0, 1)).convert("RGBA")
    inner = rr_mask((w, h), r, inset=1.5)
    hl.putalpha(ImageChops.multiply(hl.getchannel("A"), inner.crop((0, 0, w, hh))))
    comp(img, hl, (x0, y0))
    # gradient border
    ring = ImageChops.subtract(mask, inner)
    bd = grad((w, h), th["border"], (1, 1)).convert("RGBA")
    bd.putalpha(ring)
    comp(img, bd, (x0, y0))
    # andar ki patli 1px roshni
    line = Image.new("RGBA", (w - 2 * r, 1), (255, 255, 255, 34))
    comp(img, line, (x0 + r, y0 + 2))


def draw_wordmark(img, th, title, subtitle):
    f = font("serif", 54)
    sp = 54 * .62
    wd = int(tw(f, title, sp)) + 60
    mask = Image.new("L", (wd, 100), 0)
    md = ImageDraw.Draw(mask)
    x = 30
    for ch in title:
        md.text((x, 50), ch, font=f, fill=255, anchor="lm")
        x += f.getlength(ch) + sp
    ox, oy = int(W / 2 - (tw(f, title, sp)) / 2) - 30, 0
    gc = th["word_glow"]
    gl = Image.new("RGBA", mask.size, tuple(gc[:3]) + (255,))
    gl.putalpha(mask.filter(ImageFilter.GaussianBlur(14)).point(lambda v: int(v * gc[3] / 255 * 1.6)))
    comp(img, gl, (ox, oy))
    tg = grad(mask.size, [(.15, th["word"][0][1]), (.5, th["word"][1][1]), (.85, th["word"][2][1])], (0, 1)).convert("RGBA")
    tg.putalpha(mask)
    comp(img, tg, (ox, oy))
    d = ImageDraw.Draw(img, "RGBA")
    txt(d, (W / 2, 93), subtitle.upper(), font("reg", 12), th["acc2"] + (255,), sp=8.4, anchor="m")
    for side in (0, 1):
        ln = grad((560, 1), [(0, tuple(th["a2"]) + (0,)), (1, tuple(th["a2"]) + (255,))], (1, 0))
        if side:
            ln = ln.transpose(Image.FLIP_LEFT_RIGHT)
        comp(img, ln, (70 if not side else W - 70 - 560, 62))


def draw_static(th, title, subtitle, term_title):
    img = (bg_rgb() if th["bg"] == "rgb" else bg_synth())
    _noise(img, .03)
    draw_wordmark(img, th, title, subtitle)
    draw_panel(img, (70, 122, 710, 960), 26, th)
    draw_panel(img, (750, 122, 1850, 960), 26, th)
    d = ImageDraw.Draw(img, "RGBA")
    acc, acc2 = th["acc"], th["acc2"]
    # left header
    txt(d, (100, 157), "VOICE CHAT", font("semi", 15), acc, sp=6.3)
    txt(d, (100, 181), "Live participants", font("reg", 12), acc2, sp=1.4)
    # right header
    for i, c in enumerate(("#ff5f57", "#febc2e", "#28c840")):
        cx = 787 + i * 23
        d.ellipse((cx - 6.5, 158.5, cx + 6.5, 171.5), fill=C(c, 255))
    w1 = txt(d, (866, 165), "PYTHON SERVER", font("semi", 15), acc, sp=5.4)
    txt(d, (866 + w1 + 16, 165), term_title, font("reg", 14), acc2, sp=1.8)
    ver = "PYTHON %d.%d" % sys.version_info[:2]
    fv = font("reg", 12)
    vw = tw(fv, ver, 2.4)
    stroke_rr(img, (1820 - vw - 26, 152, 1820, 178), 13, (255, 255, 255, 36), 1)
    txt(d, (1820 - vw - 13, 165), ver, fv, acc2, sp=2.4)
    alpha_lines(img, [(100, 205, 680, 205), (780, 197, 1820, 197)], (255, 255, 255, 24))
    alpha_lines(img, [(780, 240 + i * 42 + 21, 1820, 240 + i * 42 + 21) for i in range(11)], (255, 255, 255, 12))
    return img


# ═════════════════════════════ small cached sprites ═════════════════════════════
@lru_cache(maxsize=64)
def _icon(kind, col):
    s, ss = 24, 4
    im = Image.new("RGBA", (s * ss, s * ss), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    lw = int(2.4 * ss)
    P = lambda *pts: [(x * ss, y * ss) for x, y in pts]
    if kind == "cmd":
        d.line(P((8, 6), (15, 12), (8, 18)), fill=col, width=lw, joint="curve")
    elif kind == "ok":
        d.line(P((6, 12.5), (10.5, 17), (18, 7.5)), fill=col, width=lw, joint="curve")
    elif kind == "err":
        d.line(P((7, 7), (17, 17)), fill=col, width=lw)
        d.line(P((17, 7), (7, 17)), fill=col, width=lw)
    else:
        for x in (6, 12, 18):
            d.ellipse(P((x - 1.8, 15.2), (x + 1.8, 18.8)), fill=col)
    return im.resize((s, s), LANCZOS)


@lru_cache(maxsize=32)
def _mic(col, slash):
    s, ss = 24, 4
    im = Image.new("RGBA", (s * ss, s * ss), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    lw = int(1.7 * ss)
    cx = s * ss / 2
    d.rounded_rectangle((cx - 3.2 * ss, 2.5 * ss, cx + 3.2 * ss, 13.5 * ss), 3.2 * ss, outline=col, width=lw)
    d.arc((cx - 6.8 * ss, 6 * ss, cx + 6.8 * ss, 18.5 * ss), 0, 180, fill=col, width=lw)
    d.line((cx, 18.5 * ss, cx, 21.5 * ss), fill=col, width=lw)
    if slash:
        d.line((cx - 8 * ss, 3 * ss, cx + 8 * ss, 21 * ss), fill=(255, 95, 110, 255), width=lw)
    return im.resize((s, s), LANCZOS)


@lru_cache(maxsize=64)
def _ring(stops_key, r):
    stops = list(stops_key)
    s = (r + 3) * 2
    im = Image.new("RGBA", (s * 3, s * 3))
    px = im.load()
    c = s * 3 / 2
    for y in range(s * 3):
        for x in range(s * 3):
            t = (math.atan2(y - c, x - c) / (2 * math.pi)) % 1
            px[x, y] = ramp(stops, t) + (255,)
    im = im.resize((s, s), LANCZOS)
    m = Image.new("L", (s * 4, s * 4), 0)
    ImageDraw.Draw(m).ellipse((0, 0, s * 4 - 1, s * 4 - 1), fill=255)
    im.putalpha(m.resize((s, s), LANCZOS))
    return im


_photo_cache = {}


def _avatar(initial, c0, c1, r, photo=None):
    key = (initial, c0, c1, r, photo)
    if key in _photo_cache:
        return _photo_cache[key]
    s = r * 2
    if photo and os.path.exists(photo):
        try:
            im = Image.open(photo).convert("RGBA")
            side = min(im.size)
            im = im.crop(((im.width - side) // 2, (im.height - side) // 2, (im.width + side) // 2, (im.height + side) // 2)).resize((s, s), LANCZOS)
        except Exception:
            im = None
    else:
        im = None
    if im is None:
        im = grad((s, s), [(0, c0), (1, c1)], (1, 1)).convert("RGBA")
        ImageDraw.Draw(im).text((s / 2, s / 2 + 1), initial, font=font("uni" if ord(initial[0]) > 0x24F else "bold", int(r * .86)), fill=(10, 10, 16, 255), anchor="mm")
    m = Image.new("L", (s * 4, s * 4), 0)
    ImageDraw.Draw(m).ellipse((0, 0, s * 4 - 1, s * 4 - 1), fill=255)
    im.putalpha(m.resize((s, s), LANCZOS))
    if len(_photo_cache) > 200:
        _photo_cache.clear()
    _photo_cache[key] = im
    return im


# ═════════════════════════════ system stats ═════════════════════════════
try:
    import psutil
    _proc = psutil.Process()
except Exception:
    psutil = None
    _proc = None


def sys_stats():
    cpu = mem = None
    memp = 40
    try:
        if psutil:
            cpu = psutil.cpu_percent(interval=None)
            mem = _proc.memory_info().rss / 1048576
            memp = psutil.virtual_memory().percent
    except Exception:
        pass
    if mem is None:
        try:
            with open("/proc/self/status") as f:
                for ln in f:
                    if ln.startswith("VmRSS"):
                        mem = int(ln.split()[1]) / 1024
        except Exception:
            pass
    if cpu is None:
        try:
            cpu = min(100, os.getloadavg()[0] * 100 / (os.cpu_count() or 1))
        except Exception:
            pass
    return cpu, mem, memp


# ═════════════════════════════ main class ═════════════════════════════
class VCScreen:
    """
    ui = VCScreen("synthwave")          # ya "rgb"
    ui.log("session loaded", "ok")      # kinds: cmd / ok / wait / err
    ui.set_participants([...])
    ui.render("frame.png")
    """

    def __init__(self, theme="synthwave", title="DEEP", subtitle="MONSTER AUDIO SETUP",
                 terminal_title="termux@deep  ·  ~/bot",
                 footer=("Online", "1080p · 30 fps", "Telegram Voice Chat", "Encrypted")):
        self.th = THEMES[theme]
        self.theme = theme
        self.title, self.subtitle, self.term_title = title, subtitle, terminal_title
        self.footer = list(footer)
        self.lines = collections.deque(maxlen=11)
        self.participants = []
        self.progress = 82
        self.progress_label = "LOADING MODULES"
        self.latency_ms = None
        self._base = None
        self._lock = threading.Lock()
        self._rnd_seed = random.random() * 100
        for k, m in (("cmd", "python bot.py --stream --vc live"), ("ok", "connecting to telegram api  ·  42 ms"),
                     ("ok", "session loaded  ·  userbot online"), ("wait", "joining voice chat"),
                     ("ok", "vc joined  ·  screen share started")):
            self.lines.append((k, m))

    # ---------- public API ----------
    def log(self, text, kind="ok"):
        self.lines.append((kind, str(text)))

    def set_progress(self, pct, label=None):
        self.progress = max(0, min(100, pct))
        if label:
            self.progress_label = label

    def set_participants(self, plist):
        out = []
        for p in plist:
            if isinstance(p, str):
                p = {"name": p}
            out.append({"name": str(p.get("name") or "User"), "speaking": bool(p.get("speaking")),
                        "muted": bool(p.get("muted")), "host": bool(p.get("host")),
                        "photo": p.get("photo"), "tag": p.get("tag")})
        self.participants = out

    def render(self, path=None):
        with self._lock:
            if self._base is None:
                self._base = draw_static(self.th, self.title, self.subtitle, self.term_title)
            img = self._base.copy()
            t = time.time()
            self._left(img, t)
            self._right(img)
            self._footer(img)
            if path is None:
                return img.convert("RGB")
            tmp = path + ".tmp.png"
            img.convert("RGB").save(tmp, "PNG", compress_level=1)
            os.replace(tmp, path)
            return path

    # ---------- left: participants ----------
    def _left(self, img, t):
        th = self.th
        d = ImageDraw.Draw(img, "RGBA")
        n = len(self.participants)
        # LIVE pill
        txt_live = "LIVE · %d" % n
        fl = font("semi", 12)
        pw = tw(fl, txt_live, 2.4) + 54
        px1 = 680
        fill_rr(img, (px1 - pw, 153, px1, 187), 17, (255, 255, 255, 10))
        stroke_rr(img, (px1 - pw, 153, px1, 187), 17, (255, 255, 255, 36), 1)
        dot = Image.new("RGBA", (30, 30), (0, 0, 0, 0))
        ImageDraw.Draw(dot).ellipse((11, 11, 19, 19), fill=(255, 77, 109, 255))
        glow = dot.filter(ImageFilter.GaussianBlur(4))
        comp(img, glow, (int(px1 - pw + 12), 155))
        comp(img, dot, (int(px1 - pw + 12), 155))
        txt(d, (px1 - pw + 36, 170), txt_live, fl, th["acc"], sp=2.4)

        top, bottom = 218, 944
        pitch = 72
        rh = 68
        cap = int((bottom - top) // pitch)
        show = self.participants
        more = 0
        if n > cap:
            pitch = max(44, (bottom - top) / min(n, 16))
            rh = pitch - 4
            cap = int((bottom - top) // pitch)
            if n > cap:
                more = n - (cap - 1)
                show = self.participants[:cap - 1]
        for i, p in enumerate(show):
            self._row(img, 100, int(top + i * pitch), 580, int(rh), p, t, i)
        if more:
            y = int(top + len(show) * pitch + rh / 2)
            txt(d, (390, y), "+ %d aur VC me" % more, font("reg", 15), th["acc2"], sp=1.5, anchor="m")

    def _row(self, img, x0, y, w, rh, p, t, idx):
        th = self.th
        s = rh / 68.0
        sp = p["speaking"]
        cy = y + rh / 2
        d = ImageDraw.Draw(img, "RGBA")
        if sp:
            gm = Image.new("L", (w + 80, rh + 80), 0)
            ImageDraw.Draw(gm).rounded_rectangle((40, 40, 40 + w, 40 + rh), 16, fill=255)
            gm = gm.filter(ImageFilter.GaussianBlur(13))
            gl = Image.new("RGBA", gm.size, tuple(th["a1"]) + (255,))
            gl.putalpha(gm.point(lambda v: int(v * .24)))
            comp(img, gl, (x0 - 40, y - 40))
            bgf = grad((w, rh), [(0, (255, 255, 255, 22)), (1, (255, 255, 255, 5))], (1, 0)).convert("RGBA")
            bgf.putalpha(ImageChops.multiply(bgf.getchannel("A"), rr_mask((w, rh), 16)))
            comp(img, bgf, (x0, y))
            stroke_rr(img, (x0, y, x0 + w, y + rh), 16, (255, 255, 255, 34), 1)
        # avatar
        r = int(24 * s)
        ax = x0 + 14 + 24 * s
        ring = _ring(tuple((a, tuple(b)) for a, b in th["ring"]), r)
        if not sp:
            ring = ring.copy()
            ring.putalpha(ring.getchannel("A").point(lambda v: int(v * .55)))
        else:
            pr = Image.new("RGBA", (ring.width + 40, ring.height + 40), (0, 0, 0, 0))
            pr.paste(ring, (20, 20))
            sg = pr.filter(ImageFilter.GaussianBlur(8))
            comp(img, sg, (int(ax - pr.width / 2), int(cy - pr.height / 2)))
        comp(img, ring, (int(ax - ring.width / 2), int(cy - ring.height / 2)))
        d.ellipse((ax - r - 1, cy - r - 1, ax + r + 1, cy + r + 1), fill=(8, 8, 14, 255))
        av = _avatar(p["name"][:1].upper() or "?", tuple(th["av"][0]), tuple(th["av"][1]), r - 2, p.get("photo"))
        comp(img, av, (int(ax - av.width / 2), int(cy - av.height / 2)))
        # naam + status
        nx = int(ax + r + 18)
        name = p["name"]
        fn = font("uni" if any(ord(c) > 0x24F for c in name) else "semi", max(14, int(21 * s)))
        maxw = 330 - (r * 2)
        while tw(fn, name) > maxw and len(name) > 3:
            name = name[:-2]
        if name != p["name"]:
            name = name.rstrip() + "…"
        ny = cy - 9 * s
        nw = txt(d, (nx, ny), name, fn, th["acc"])
        tag = p.get("tag") or ("HOST" if p["host"] else None)
        if tag:
            ft = font("bold", max(8, int(10 * s)))
            tww = tw(ft, tag, 2.4)
            bx0 = nx + nw + 12
            tg = grad((int(tww + 18), int(20 * s)), [(0, th["a1"]), (1, th["a2"])], (1, 0)).convert("RGBA")
            tg.putalpha(rr_mask(tg.size, tg.height / 2))
            comp(img, tg, (int(bx0), int(ny - 10 * s)))
            txt(d, (bx0 + 9, ny), tag, ft, (10, 10, 16, 255), sp=2.4)
        status = "Speaking" if sp else ("Muted" if p["muted"] else "Listening")
        txt(d, (nx, cy + 14 * s), status, font("reg", max(10, int(13 * s))), th["a1"] if sp else th["acc2"], sp=.8)
        # mic
        mic_col = tuple(th["a1"]) + (255,) if sp else tuple(th["acc2"]) + (130,)
        mic = _mic(mic_col, bool(p["muted"] and not sp))
        mx = x0 + w - 14 - 24
        comp(img, mic, (mx, int(cy - 12)))
        # waveform
        if sp:
            bars = Image.new("RGBA", (60, 44), (0, 0, 0, 0))
            bd = ImageDraw.Draw(bars)
            for i in range(5):
                hgt = 8 + 22 * abs(math.sin(t * 5.2 + i * 1.35 + idx * 2.1 + self._rnd_seed))
                x = 8 + i * 8
                bd.rounded_rectangle((x, 22 - hgt / 2, x + 4, 22 + hgt / 2), 2, fill=tuple(th["a1"]) + (255,))
            gl = bars.filter(ImageFilter.GaussianBlur(5))
            wx = mx - 70
            comp(img, gl, (wx, int(cy - 22)))
            comp(img, bars, (wx, int(cy - 22)))

    # ---------- right: terminal ----------
    def _right(self, img):
        th = self.th
        d = ImageDraw.Draw(img, "RGBA")
        fm = font("mono", 22)
        for i, (kind, text) in enumerate(self.lines):
            y = 240 + i * 42
            col = {"cmd": th["a2"], "ok": th["ok"], "wait": th["wait"], "err": th["err"]}.get(kind, th["ok"])
            ic = _icon(kind if kind in ("cmd", "ok", "err") else "wait", tuple(col) + (255,))
            gl = ic.filter(ImageFilter.GaussianBlur(4))
            comp(img, gl, (780, y - 12))
            comp(img, ic, (780, y - 12))
            s = text
            fm = font("uni", 22) if any(ord(c) > 0x24F for c in s) else font("mono", 22)
            while tw(fm, s) > 960 and len(s) > 4:
                s = s[:-2]
            if s != text:
                s += "…"
            txt(d, (822, y), s, fm, th["acc"])
        # progress
        txt(d, (780, 715), self.progress_label.upper(), font("semi", 12), th["acc2"], sp=3.6)
        txt(d, (1820, 715), "%d %%" % self.progress, font("semi", 12), th["acc"], sp=1.2, anchor="r")
        fill_rr(img, (780, 733, 1820, 747), 7, (255, 255, 255, 18))
        stroke_rr(img, (780, 733, 1820, 747), 7, (255, 255, 255, 28), 1)
        pw = int((1036) * self.progress / 100)
        if pw > 6:
            bar = grad((pw, 10), [(0, th["a3"]), (.5, th["a1"]), (1, th["a2"])], (1, 0)).convert("RGBA")
            bar.putalpha(rr_mask((pw, 10), 5))
            gm = bar.filter(ImageFilter.GaussianBlur(7))
            comp(img, gm, (782, 735))
            comp(img, bar, (782, 735))
        # stats
        cpu, mem, memp = sys_stats()
        up = int(time.time() - START)
        stats = [("CPU", "--" if cpu is None else "%d%%" % cpu, cpu or 0),
                 ("MEMORY", "--" if mem is None else "%d MB" % mem, memp),
                 ("LATENCY", "-- ms" if self.latency_ms is None else "%d ms" % self.latency_ms, min(100, (self.latency_ms or 0) / 2)),
                 ("UPTIME", "%d : %02d h" % (up // 3600, up % 3600 // 60), (up / 3600 % 24) / 24 * 100)]
        for i, (lab, val, pct) in enumerate(stats):
            x = 780 + i * 264
            cg = grad((248, 120), [(0, (255, 255, 255, 18)), (1, (255, 255, 255, 5))], (0, 1)).convert("RGBA")
            cg.putalpha(ImageChops.multiply(cg.getchannel("A"), rr_mask((248, 120), 16)))
            comp(img, cg, (x, 773))
            stroke_rr(img, (x, 773, x + 248, 893), 16, (255, 255, 255, 28), 1)
            txt(d, (x + 20, 804), lab, font("semi", 11), th["acc2"], sp=3.3)
            txt(d, (x + 20, 840), val, font("semi", 30), th["acc"])
            fill_rr(img, (x + 20, 869, x + 228, 874), 2.5, (255, 255, 255, 20))
            bw = int(208 * max(0, min(100, pct)) / 100)
            if bw > 4:
                b = grad((bw, 5), [(0, th["a3"]), (1, th["a1"])], (1, 0)).convert("RGBA")
                b.putalpha(rr_mask((bw, 5), 2.5))
                comp(img, b.filter(ImageFilter.GaussianBlur(3)), (x + 20, 869))
                comp(img, b, (x + 20, 869))

    # ---------- footer ----------
    def _footer(self, img):
        th = self.th
        f = font("reg", 12)
        sp = 4.1
        gap = 26
        items = [s.upper() for s in self.footer]
        total = sum(tw(f, s, sp) for s in items) + gap * (len(items) - 1) + 22
        x = W / 2 - total / 2
        y = 1050
        d = ImageDraw.Draw(img, "RGBA")
        dotc = tuple(th["a1"]) + (255,)
        d.ellipse((x, y - 3.5, x + 7, y + 3.5), fill=dotc)
        x += 22
        for s in items:
            sl = Image.new("RGBA", (int(tw(f, s, sp)) + 20, 40), (0, 0, 0, 0))
            txt(ImageDraw.Draw(sl), (10, 22), s, f, (0, 0, 0, 255), sp=sp)
            sl = sl.filter(ImageFilter.GaussianBlur(3))
            sl.putalpha(sl.getchannel("A").point(lambda v: min(255, v * 2)))
            comp(img, sl, (int(x - 10), int(y - 20)))
            w = txt(d, (x, y), s, f, th["acc"], sp=sp)
            x += w + sp + gap


# ═════════════════════════════ auto refresh loop (asyncio) ═════════════════════════════
async def keep_updating(ui, get_participants, path="frame.png", interval=1.0):
    """
    Har `interval` sec me VC ke bande padhkar naya frame likhta hai.
    get_participants : async ya normal function jo list return kare:
        [{"name":"Aarav","speaking":True,"muted":False,"host":False,"photo":"/path/x.jpg"}, ...]
    """
    loop = asyncio.get_event_loop()
    while True:
        try:
            res = get_participants()
            if asyncio.iscoroutine(res):
                res = await res
            ui.set_participants(res or [])
            await loop.run_in_executor(None, ui.render, path)
        except Exception as e:                      # loop kabhi band na ho
            print("[vc_ui] frame error:", e)
        await asyncio.sleep(interval)


# ═════════════════════════════ demo ═════════════════════════════
if __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1] == "demo":
    names = ["DEEP", "Aarav", "Riya", "Kabir", "Simran", "Rohan", "Neha", "Vikram", "Ananya", "Arjun"]
    plist = [{"name": n, "speaking": i in (0, 2, 5), "host": i == 0} for i, n in enumerate(names)]
    extra = [(k, m) for k, m in (("ok", "encoder ffmpeg h264  ·  1080p30"), ("wait", "syncing participants"),
                                  ("ok", "participants synced  ·  10 live"), ("ok", "audio stream 48 kHz  ·  stereo"),
                                  ("ok", "heartbeat  ·  latency 38 ms"), ("ok", "server running on 0.0.0.0:8080"))]
    for th in ("synthwave", "rgb"):
        ui = VCScreen(th)
        for k, m in extra:
            ui.log(m, k)
        ui.latency_ms = 38
        ui.set_participants(plist)
        t0 = time.time()
        out = ui.render("demo_%s.png" % th)
        print(out, "%.2fs" % (time.time() - t0))


# ═════════════════════════════════════════════════════════════════════
#  APNE BOT ME JODNE KA TARIKA  (neeche sirf namuna hai, apni library ke hisaab se badlo)
# ═════════════════════════════════════════════════════════════════════
#
#  from vc_ui import VCScreen, keep_updating
#
#  ui = VCScreen("synthwave")            # ya "rgb"
#  ui.log("bot start hua", "ok")         # jab bhi kuch hota hai terminal me dikhane ke liye
#
#  async def get_participants():
#      # yahan apni library se VC ke bande lo aur is format me return karo:
#      # [{"name": "Aarav", "speaking": True, "muted": False, "host": False, "photo": None}, ...]
#      #
#      # pytgcalls namuna (version ke hisaab se naam alag ho sakte hain):
#      #   parts = await call.get_participants(chat_id)
#      #   for p in parts:
#      #       u = await app.get_users(p.user_id)         # naam yahan se milta hai
#      #       out.append({"name": u.first_name, "muted": p.muted, "speaking": False})
#      return []
#
#  # Bot start hone ke baad (asyncio loop ke andar):
#  #   asyncio.create_task(keep_updating(ui, get_participants, "frame.png", interval=1.0))
#  #
#  # Phir screen share me wahi "frame.png" chalao. ffmpeg se image ko video bana ke bhejna ho to:
#  #   -re -f image2 -loop 1 -framerate 2 -i frame.png ...
#
#  Hindi naam ke liye Devanagari font chahiye: Android me aam taur par pehle se hota hai,
#  warna NotoSansDevanagari-Regular.ttf ko ./fonts folder me rakh do.
VCUI_EOF
cat << 'EOF' > vc_bot.py
import asyncio, base64, itertools, json, os, re, shutil, sys, threading, time, wave
from collections import defaultdict, deque
from datetime import datetime
import httpx
try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError:
    Image = ImageDraw = ImageFont = None
try:
    from vc_ui import VCScreen
except Exception as _vce:
    print('vc_ui import error:', _vce)
    VCScreen = None
from pyrogram import Client, filters, enums
from pyrogram.raw import functions as raw_fn, types as raw_tp
try:
    from pyrogram.errors import FloodWait
except ImportError:
    FloodWait = None
from pytgcalls import PyTgCalls, idle
from pytgcalls.types import AudioQuality, MediaStream
try:
    from pytgcalls import MediaDevices
except ImportError:
    MediaDevices = None
try:
    from pytgcalls.types import VideoParameters
except ImportError:
    from pytgcalls.types.raw import VideoParameters

if os.path.exists(".env"):
    with open(".env", encoding="utf-8") as _ef:
        for _ln in _ef:
            _ln = _ln.strip()
            if _ln and not _ln.startswith("#") and "=" in _ln:
                _k, _v = _ln.split("=", 1)
                os.environ.setdefault(_k.strip(), _v.strip().strip('"').strip("'"))

KEYS = {
    "TG_API_ID": "39503771",
    "TG_API_HASH": "58b6f3e2dcd4bb1c5605d11a26f22b2b",
    "ELEVENLABS_API_KEY": "sk_7e23fa2c915f50430fc7c8cded092fda0e0f2ca26746426e",
    "GEMINI_API_KEY": "AQ.Ab8RN6KgfxXoQBCxzMTlZa7LhZ2glQdzMoqZomQALB52rTOonA",
    "GEMINI_BACKUP_KEY": "AIzaSyCHDCub4DJ63kil9p1IOu2oZbGQr3fXgPU",
    "GEMINI_KEY_3": "",
    "GEMINI_KEY_4": "",
    "GEMINI_KEY_5": "",
}

OWNER_ID = 8624509833
JOD_LIVE_CHAT_ID = -1003345974763
DEVELOPER_NAME = "डीप (Deep)"
DM_LINK_MSG = "https://t.me/Jodlive\n\nhttps://t.me/+HWkDX4-QVbk4ZTM9"
VOICES = {
    "1": ("Male · Puck / Adam", "Puck", "pNInz6obpgDQGcFmaJgB"),
    "2": ("Female · Aoede / Sarah", "Aoede", "EXAVITQu4vr4xnSDxMaL"),
}
EL_ACTIVE_VOICES = {"1": "pNInz6obpgDQGcFmaJgB", "2": "EXAVITQu4vr4xnSDxMaL"}
GEMINI_TTS_MODELS = ["gemini-3.8-flash-tts", "gemini-3.8-flash-lite-tts", "gemini-3.1-flash-tts-preview", "gemini-2.5-flash-preview-tts"]
GEMINI_NATIVE = "https://generativelanguage.googleapis.com/v1beta"
SAFETY_OFF = [
    {"category": "HARM_CATEGORY_HARASSMENT", "threshold": "BLOCK_NONE"},
    {"category": "HARM_CATEGORY_HATE_SPEECH", "threshold": "BLOCK_NONE"},
    {"category": "HARM_CATEGORY_SEXUALLY_EXPLICIT", "threshold": "BLOCK_NONE"},
    {"category": "HARM_CATEGORY_DANGEROUS_CONTENT", "threshold": "BLOCK_NONE"},
]
MAX_TTS_CHARS, PFX = 320, ["/", "!"]
BOSS_VC_FALLBACKS = ["हेलो बॉस, कैसे हो आप? आ गए क्या?", "अरे बॉस दीप, वापस आ गए! कैसे हो आप सर?", "वेलकम बैक बॉस! आपके बिना वीसी सूना लग रहा था!"]

C = {"r": "\033[0m", "d": "\033[2m", "red": "\033[91m", "g": "\033[92m", "y": "\033[93m", "b": "\033[94m", "m": "\033[95m", "c": "\033[96m"}
recent_screen_logs = deque(maxlen=12)
screen_events = deque(maxlen=14)
_EV_KIND = {'g': 'ok', 'y': 'wait', 'red': 'err', 'c': 'cmd', 'b': 'ok', 'm': 'ok'}
screen_dirty = defaultdict(lambda: True)
screen_resume_ev = {}

def mark_screens_dirty():
    for scid in list(screen_sharing.keys()):
        if screen_sharing.get(scid): screen_dirty[scid] = True

def log(tag, text, col="r", ts=None):
    ts = ts or datetime.now().strftime("%d-%m %H:%M:%S")
    print(f"{C['d']}[{ts}]{C['r']} {C[col]}{tag}{C['r']} {text}", flush=True)
    cl = re.sub(r"[\U00010000-\U0010ffff]", "", f"[{ts[6:]}] {tag} {text}").strip()
    if cl: recent_screen_logs.append(cl[:42]); mark_screens_dirty()
    try:
        ev = re.sub(r"[\U00010000-\U0010ffff\u2600-\u27bf\u2b00-\u2bff]", "", f"{tag} {text}").strip()
        if ev: screen_events.append((_EV_KIND.get(col, 'ok'), ev[:80]))
    except Exception: pass

def key(n): return (os.environ.get(n) or KEYS.get(n, "") or "").strip()
def gem_kw(gk: str): return {"params": {"key": gk}} if gk.startswith("AQ.") else {"headers": {"x-goog-api-key": gk}}

if not shutil.which("ffmpeg") or not shutil.which("ffprobe"): log("◈", "ffmpeg/ffprobe missing!", "red"); sys.exit(1)
if not key("TG_API_ID") or not key("TG_API_HASH"): log("◈", "TG_API_ID / TG_API_HASH missing!", "red"); sys.exit(1)

TMP_DIR, CACHE_DIR, WELCOME_DB_FILE = "vc_tmp", "vc_cache", "vc_welcomed.json"
os.makedirs(TMP_DIR, exist_ok=True); os.makedirs(CACHE_DIR, exist_ok=True)
for _f in os.listdir(TMP_DIR):
    try: os.remove(os.path.join(TMP_DIR, _f))
    except Exception: pass

SILENT_WAV_PATH = os.path.join(TMP_DIR, "silence.wav")
if not os.path.exists(SILENT_WAV_PATH):
    with wave.open(SILENT_WAV_PATH, "wb") as wf:
        wf.setnchannels(2); wf.setsampwidth(2); wf.setframerate(48000); wf.writeframes(b"\x00" * 64000)
def ensure_silence_wav(): return SILENT_WAV_PATH

def load_welcomed_db():
    if os.path.exists(WELCOME_DB_FILE):
        try:
            with open(WELCOME_DB_FILE, "r", encoding="utf-8") as f:
                d = json.load(f)
                if isinstance(d, dict): return d
        except Exception: pass
    return {}

welcomed_db = load_welcomed_db()
def save_welcomed_db():
    try:
        with open(WELCOME_DB_FILE, "w", encoding="utf-8") as f: json.dump(welcomed_db, f, ensure_ascii=False, indent=2)
    except Exception: pass

def is_user_welcomed(cid: int, uid: int) -> bool: return str(uid) in welcomed_db.get(str(cid), {})
def mark_user_welcomed(cid: int, uid: int, name: str):
    ck, uk = str(cid), str(uid)
    if ck not in welcomed_db: welcomed_db[ck] = {}
    welcomed_db[ck][uk] = {"user_id": uid, "chat_id": cid, "name": name, "ts": datetime.now().strftime("%Y-%m-%d %H:%M:%S")}
    save_welcomed_db()

app = Client("vc_ai_bot", api_id=int(key("TG_API_ID")), api_hash=key("TG_API_HASH"), sleep_threshold=3, workers=16)
call_py = PyTgCalls(app)

START_TIME = time.monotonic()
slot_counter, pq_seq, boss_vc_seq = itertools.count(), itertools.count(), itertools.count()
MY_USER_ID, last_vc_chat_id, dm_enabled, tts_mode = 0, None, True, "auto"
speak_off_groups, vc_active = set(), set()
vc_titles = {}
live_tg_bubbles, live_dm_feed = defaultdict(lambda: deque(maxlen=8)), deque(maxlen=4)
group_voices, prep_queues, play_queues, prep_workers, play_workers = {}, {}, {}, {}, {}
dm_cooldowns, video_stop_ev, screen_stop_ev = {}, {}, {}
welcome_in_progress, bot_speaking, video_playing, screen_sharing = defaultdict(bool), defaultdict(bool), defaultdict(bool), defaultdict(bool)
welcome_inflight_until, welcome_pending, welcome_sched_tasks = {}, defaultdict(list), {}
last_boss_vc_welcome, known_vc_members, owner_left_vc = {}, defaultdict(set), defaultdict(bool)
vc_names, vc_state = defaultdict(dict), defaultdict(dict)
vc_call_refs, call_id_to_chat, vc_poll_tasks = {}, {}, {}
tts_cooldown_until, tts_429_fails, invalid_gem_keys = defaultdict(float), defaultdict(int), set()
el_cooldown_until = {"t": 0.0}
last_quota_notice = {"t": 0.0}
_http, _init_lock, _init_done = None, None, False

class LLMError(Exception):
    def __init__(self, status, body): super().__init__(f"HTTP {status}: {body}"); self.status = status
class QuotaExhausted(RuntimeError): pass
class ContentBlocked(RuntimeError): pass
class NoVC(RuntimeError): pass

def is_owner_msg(m) -> bool:
    if m is None: return False
    if getattr(m, "outgoing", False): return True
    u = getattr(m, "from_user", None)
    if u is not None: return u.id == OWNER_ID
    sc = getattr(m, "sender_chat", None)
    return bool(sc is not None and (m.chat.type == enums.ChatType.CHANNEL or sc.id == m.chat.id))

def clean_name(name: str) -> str:
    s = re.sub(r"\s+", " ", re.sub(r"[^\w\s\u0900-\u097F]", " ", name or "")).strip()
    return " ".join(s.split()[:2]) or "दोस्त"

def all_gem_keys():
    out = []
    for k in (key("GEMINI_API_KEY"), key("GEMINI_BACKUP_KEY"), key("GEMINI_KEY_3"), key("GEMINI_KEY_4"), key("GEMINI_KEY_5")):
        if k and k not in out: out.append(k)
    return out

def valid_gem_keys(): return [k for k in all_gem_keys() if k not in invalid_gem_keys]

def is_invalid_key_err(status, text):
    low = (text or "").lower()
    return status in (400, 401, 403) and ("api_key_invalid" in low or "api key not valid" in low or "permission_denied" in low or "access_token_type_unsupported" in low or "api_key_service_blocked" in low)

def get_http():
    global _http
    if _http is None: _http = httpx.AsyncClient(timeout=httpx.Timeout(18.0, connect=3.0), limits=httpx.Limits(max_keepalive_connections=12, max_connections=20))
    return _http

async def ensure_ready():
    global _init_done, _init_lock, MY_USER_ID
    if not MY_USER_ID:
        try: MY_USER_ID = (await app.get_me()).id
        except Exception: pass
    if _init_done: return
    if _init_lock is None: _init_lock = asyncio.Lock()
    async with _init_lock:
        if _init_done: return
        el_k = key("ELEVENLABS_API_KEY")
        if el_k:
            try:
                rv = await get_http().get("https://api.elevenlabs.io/v1/voices", headers={"xi-api-key": el_k}, timeout=6.0)
                if rv.status_code == 200:
                    vlist = rv.json().get("voices") or []
                    m_ind, f_ind, m_any, f_any = None, None, None, None
                    for v in vlist:
                        vid, lbl = v.get("voice_id", ""), (v.get("labels") or {})
                        gnd, acc = str(lbl.get("gender", "")).lower(), str(lbl.get("accent", "")).lower()
                        if "indian" in acc or "hindi" in acc:
                            if gnd == "male" and not m_ind: m_ind = vid
                            elif gnd == "female" and not f_ind: f_ind = vid
                        if gnd == "male" and not m_any: m_any = vid
                        elif gnd == "female" and not f_any: f_any = vid
                    if m_ind or m_any: EL_ACTIVE_VOICES["1"] = m_ind or m_any
                    if f_ind or f_any: EL_ACTIVE_VOICES["2"] = f_ind or f_any
                    log("✦ ElevenLabs", f"Connected ({len(vlist)} voices)", "g")
            except Exception as e:
                log("◇ ElevenLabs", f"Check err: {str(e)[:70]}", "y")

        for idx, gk in enumerate(all_gem_keys()):
            try:
                r = await get_http().get(f"{GEMINI_NATIVE}/models", **gem_kw(gk), timeout=5.0)
                if is_invalid_key_err(r.status_code, r.text): invalid_gem_keys.add(gk)
            except Exception: pass
        _init_done = True
        log("✦", f"Ready | Bot ID: {MY_USER_ID} | ElevenLabs: {'🟢' if el_k else '🔴'} | Gemini Keys: {len(valid_gem_keys())}", "g")

async def safe_reply(msg, txt, plain=False):
    if msg is None: return
    try: await (msg.reply(txt, parse_mode=enums.ParseMode.DISABLED) if plain else msg.reply(txt))
    except Exception: pass

def rm(p):
    if p and os.path.dirname(p) == TMP_DIR and p != SILENT_WAV_PATH and os.path.exists(p):
        try: os.remove(p)
        except Exception: pass

async def ff_studio_wav(raw_file: str, out_wav: str, fallback_len: int = 48000):
    proc = await asyncio.create_subprocess_exec(
        "ffmpeg", "-y", "-loglevel", "error", "-i", raw_file,
        "-af", "highpass=f=70,volume=1.35,alimiter=limit=0.95",
        "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", out_wav,
        stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
    )
    await asyncio.wait_for(proc.communicate(), timeout=8)
    target = out_wav if (proc.returncode == 0 and os.path.exists(out_wav) and os.path.getsize(out_wav) > 44) else raw_file
    if target == out_wav: rm(raw_file)
    try:
        with wave.open(target, "rb") as wf: dur = wf.getnframes() / float(wf.getframerate())
    except Exception: dur = max(1.0, fallback_len / 48000.0)
    return target, max(0.55, dur)

# ==================== FAST TTS: ELEVENLABS + GEMINI ====================
async def elevenlabs_synth(t: str, voice_key: str, slot: int, out_wav: str):
    el_key = key("ELEVENLABS_API_KEY")
    if not el_key or time.monotonic() < el_cooldown_until["t"]: return None
    el_vid = EL_ACTIVE_VOICES.get(voice_key, VOICES.get(voice_key, VOICES["1"])[2])
    for model_id in ("eleven_flash_v2_5", "eleven_multilingual_v2"):
        try:
            body = {"text": t, "model_id": model_id, "voice_settings": {"stability": 0.42, "similarity_boost": 0.78, "style": 0.30, "use_speaker_boost": True}}
            if model_id == "eleven_flash_v2_5": body["language_code"] = "hi"
            r = await get_http().post(
                f"https://api.elevenlabs.io/v1/text-to-speech/{el_vid}",
                headers={"xi-api-key": el_key, "Content-Type": "application/json", "Accept": "audio/mpeg"},
                timeout=12.0, json=body,
            )
            if r.status_code != 200:
                if r.status_code in (401, 402): el_cooldown_until["t"] = time.monotonic() + 300
                raise LLMError(r.status_code, r.text[:160])
            mp3_p = os.path.join(TMP_DIR, f"el_{slot}.mp3")
            with open(mp3_p, "wb") as f: f.write(r.content)
            target, dur = await ff_studio_wav(mp3_p, out_wav, len(r.content))
            return target, dur, f"elevenlabs/{model_id}"
        except Exception as e:
            log("◇ ElevenLabs", f"{model_id}: {str(e)[:80]}", "y")
            if time.monotonic() < el_cooldown_until["t"]: break
    return None

async def gemini_synth(t: str, voice_key: str, slot: int, out_wav: str):
    _, gem_voice, _ = VOICES.get(voice_key, VOICES["1"])
    gem_keys = valid_gem_keys()
    if not gem_keys: return None
    now = time.monotonic()
    for model in GEMINI_TTS_MODELS:
        for gk in gem_keys:
            if gk in invalid_gem_keys or now < tts_cooldown_until[(model, gk)]: continue
            ck = (model, gk)
            try:
                r = await get_http().post(
                    f"{GEMINI_NATIVE}/models/{model}:generateContent",
                    **gem_kw(gk), timeout=14.0,
                    json={"contents": [{"parts": [{"text": t}]}], "safetySettings": SAFETY_OFF, "generationConfig": {"responseModalities": ["AUDIO"], "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": gem_voice}}}}},
                )
                if r.status_code != 200:
                    low_txt = r.text.lower()
                    if "content_blocked" in low_txt or "prohibited" in low_txt or "safety" in low_txt:
                        raise ContentBlocked("Google TTS ने यह लाइन ब्लॉक की।")
                    if is_invalid_key_err(r.status_code, r.text): invalid_gem_keys.add(gk)
                    raise LLMError(r.status_code, r.text[:160])
                cands = r.json().get("candidates") or []
                if cands and str(cands[0].get("finishReason", "")).upper() in ("SAFETY", "PROHIBITED_CONTENT", "OTHER"):
                    raise ContentBlocked("Google TTS सेफ्टी ब्लॉक।")
                parts = (cands[0].get("content") or {}).get("parts") or [] if cands else []
                if not parts: raise ContentBlocked("Google TTS खाली/ब्लॉक ऑडियो।")
                inline = parts[0].get("inlineData") or parts[0].get("inline_data") or {}
                b64 = inline.get("data", "")
                if not b64: raise RuntimeError("Empty audio")
                audio_bytes = base64.b64decode(b64)
                mime = (inline.get("mimeType") or inline.get("mime_type") or "").lower()
                raw_wav = os.path.join(TMP_DIR, f"gem_{slot}.wav")
                if "wav" in mime or audio_bytes[:4] == b"RIFF":
                    with open(raw_wav, "wb") as f: f.write(audio_bytes)
                else:
                    m_rate = re.search(r"rate=(\d+)", mime)
                    with wave.open(raw_wav, "wb") as wf:
                        wf.setnchannels(1); wf.setsampwidth(2); wf.setframerate(int(m_rate.group(1)) if m_rate else 24000); wf.writeframes(audio_bytes)
                target, dur = await ff_studio_wav(raw_wav, out_wav, len(audio_bytes))
                tts_429_fails[ck] = 0
                return target, dur, f"{model}/{gem_voice}"
            except ContentBlocked: raise
            except Exception as e:
                s = str(e)
                if "429" in s or "RESOURCE_EXHAUSTED" in s or "QUOTA" in s.upper():
                    tts_429_fails[ck] += 1; tts_cooldown_until[ck] = now + min(45 * tts_429_fails[ck], 300)
                elif "404" in s or "NOT_FOUND" in s: tts_cooldown_until[ck] = now + 21600
                elif is_invalid_key_err(getattr(e, "status", 0), s): tts_cooldown_until[ck] = now + 86400
                else: tts_cooldown_until[ck] = now + 8
    return None

async def synth(text: str, voice_key: str, slot: int, out_override: str = None):
    await ensure_ready()
    t = re.sub(r"https?://\S+", "लिंक", text)
    t = re.sub(r"[*_`#~>|\[\]{}]", " ", re.sub(r"[\U00010000-\U0010ffff\u2600-\u27bf]", "", t)).strip()[:MAX_TTS_CHARS] or "ठीक है"
    out_wav = out_override or os.path.join(TMP_DIR, f"out_{slot}.wav")
    if tts_mode == "gemini":
        res = await gemini_synth(t, voice_key, slot, out_wav)
        if res: return res
        if key("ELEVENLABS_API_KEY"):
            res = await elevenlabs_synth(t, voice_key, slot, out_wav)
            if res: return res
    else:
        if key("ELEVENLABS_API_KEY"):
            res = await elevenlabs_synth(t, voice_key, slot, out_wav)
            if res: return res
        if tts_mode != "eleven":
            res = await gemini_synth(t, voice_key, slot, out_wav)
            if res: return res
    raise QuotaExhausted("TTS quota hit")

async def get_join_greet_wav(vkey: str):
    cpath = os.path.join(CACHE_DIR, f"greet_active_{vkey}.wav")
    if os.path.exists(cpath) and os.path.getsize(cpath) > 1024:
        with wave.open(cpath, "rb") as wf: return cpath, max(0.5, wf.getnframes() / float(wf.getframerate()))
    out_f, dur, _ = await synth("एक्टिव! हेलो, मैं एक एआई असिस्टेंट हूँ, मुझे दीप ने बनाया है।", vkey, 90, out_override=cpath)
    return out_f, dur

async def get_leave_wav(vkey: str):
    cpath = os.path.join(CACHE_DIR, f"leave_gem_{vkey}.wav")
    if os.path.exists(cpath) and os.path.getsize(cpath) > 1024:
        with wave.open(cpath, "rb") as wf: return cpath, max(0.5, wf.getnframes() / float(wf.getframerate()))
    out_f, dur, _ = await synth("मैं वीसी से जा रहा हूँ। मिलते हैं बाद में दोस्तों!", vkey, 92, out_override=cpath)
    return out_f, dur

async def prewarm_leave_wav(vkey: str):
    try: await get_leave_wav(vkey)
    except Exception: pass

async def play_audio_studio(cid, path):
    await play_file(cid, MediaStream(path, audio_parameters=AudioQuality.STUDIO, video_flags=MediaStream.Flags.IGNORE))

async def play_file(cid, stream_obj):
    for attempt in range(2):
        try: await call_py.play(cid, stream_obj); return
        except Exception as e:
            s = str(e).upper()
            if "GROUPCALL" in s or "NOACTIVE" in s or "NO ACTIVE" in s or "GROUP_CALL" in s:
                vc_active.discard(cid); raise NoVC()
            if attempt == 1: raise
            await asyncio.sleep(0.20)

def drain_queue(q):
    if q is None: return
    while not q.empty():
        try: q.get_nowait(); q.task_done()
        except Exception: break

# ==================== SCREEN SHARE: PREMIUM UI (vc_ui.py) ====================
# 1080p/6fps = still UI ke liye sabse saaf text (kam fps -> har frame ko zyada bitrate), 720 chahiye to /screenshare 720
SCR_PRESETS = {"1080": (1920, 1080, 6), "720": (1280, 720, 8)}
SCR_W, SCR_H, SCR_FPS = SCR_PRESETS["1080"]
SCR_FILE_SEC, SCR_MIN_GAP = 90, 6.0
screen_cfg, _screen_uis, net_latency = {}, {}, {"ms": None}
THEME_NAMES = {"synthwave": "Synthwave", "rgb": "RGB Obsidian"}

def scr_label(c): return '🖥️ ' + str(SCR_H) + 'p ' + str(screen_cfg.get(c, ''))

def _clean_ui(s: str) -> str: return re.sub(r"[\U00010000-\U0010ffff]", "", s or "").strip()

def collect_participants(cid: int):
    now = time.time()
    out = [{"name": "JOD LIVE", "tag": "BOT", "speaking": bool(bot_speaking[cid]), "muted": cid in speak_off_groups}]
    rest = []
    for pid in list(known_vc_members[cid]):
        st = vc_state[cid].get(pid, {})
        act = st.get("active") or 0
        nm = "Deep" if pid == OWNER_ID else (vc_names[cid].get(pid) or "User")
        rest.append({"name": nm, "host": pid == OWNER_ID, "muted": bool(st.get("muted")), "speaking": bool(act and (now - act) < 3.0)})
    rest.sort(key=lambda p: (not p["host"], not p["speaking"], p["name"].lower()))
    return out + rest

def screen_sig(cid: int):
    return (tuple((p["name"], p["speaking"], p["muted"]) for p in collect_participants(cid)), tuple(list(screen_events)[-11:]), int(time.time() // 60))

def get_screen_ui(cid: int, theme: str):
    k = (cid, theme, SCR_H)
    if k not in _screen_uis:
        _screen_uis.clear()
        _screen_uis[k] = VCScreen(theme, title="DEEP", subtitle="MONSTER AUDIO SETUP", terminal_title="termux@deep  ·  vc_bot.py",
                                  footer=("Online", f"{SCR_H}p · {SCR_FPS} fps", "Telegram Voice Chat", "Encrypted"))
    return _screen_uis[k]

def render_bot_screen(cid: int, theme: str, out_png: str):
    ui = get_screen_ui(cid, theme)
    ui.set_participants(collect_participants(cid))
    ui.latency_ms = net_latency["ms"]
    ui.lines.clear()
    for kind, txt_ in list(screen_events)[-11:]: ui.lines.append((kind, txt_))
    ui.render(out_png)

async def build_bot_screen_mp4(cid: int, out_mp4: str, audio_wav: str = None, dur_sec: int = None):
    dur_sec = dur_sec or SCR_FILE_SEC
    png_p = os.path.join(TMP_DIR, f"scr_{cid}_{int(time.time()*1000)}.png")
    await asyncio.to_thread(render_bot_screen, cid, screen_cfg.get(cid, "synthwave"), png_p)
    v_flags = ["-vf", f"scale={SCR_W}:{SCR_H}:flags=lanczos,format=yuv420p", "-r", str(SCR_FPS), "-c:v", "libx264", "-preset", "veryfast", "-tune", "stillimage",
               "-crf", "19", "-g", str(SCR_FPS * 2), "-pix_fmt", "yuv420p", "-movflags", "+faststart"]
    if audio_wav and os.path.exists(audio_wav):
        cmd = ["ffmpeg", "-y", "-loglevel", "error", "-loop", "1", "-framerate", str(SCR_FPS), "-i", png_p, "-i", audio_wav, "-shortest", *v_flags, "-c:a", "aac", "-b:a", "192k", out_mp4]
    else:
        cmd = ["ffmpeg", "-y", "-loglevel", "error", "-loop", "1", "-framerate", str(SCR_FPS), "-i", png_p, "-t", str(dur_sec), *v_flags, out_mp4]
    proc = await asyncio.create_subprocess_exec(*cmd, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE)
    _, err = await asyncio.wait_for(proc.communicate(), timeout=60)
    rm(png_p)
    if proc.returncode != 0 or not os.path.exists(out_mp4):
        raise RuntimeError((err or b"").decode(errors="ignore").strip()[-120:] or "Screen MP4 encode failed")

def prune_video_cache(keep: int = 4):
    try:
        fs = sorted((os.path.join(CACHE_DIR, f) for f in os.listdir(CACHE_DIR) if f.startswith('vid_')), key=os.path.getmtime, reverse=True)
        for f in fs[keep:]: os.remove(f)
    except Exception: pass

async def probe_video(path):
    w, h, fps, dur, has_aud, vcodec, pix_fmt = 1280, 720, 30, 0.0, True, "h264", "yuv420p"
    try:
        p = await asyncio.create_subprocess_exec(
            "ffprobe", "-v", "error", "-select_streams", "v:0",
            "-show_entries", "stream=width,height,avg_frame_rate,r_frame_rate,codec_name,pix_fmt:format=duration",
            "-of", "csv=p=0:s=|", path,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
        )
        out, _ = await asyncio.wait_for(p.communicate(), timeout=10)
        lines = [ln.strip() for ln in out.decode().splitlines() if ln.strip()]
        if lines:
            parts = lines[0].split("|")
            if len(parts) >= 2:
                w = max(16, int(parts[0]) & ~1)
                h = max(16, int(parts[1]) & ~1)
            for rate_str in parts[2:4]:
                if rate_str and rate_str != "0/0":
                    try:
                        val = (float(rate_str.split("/")[0]) / max(1.0, float(rate_str.split("/")[1]))) if "/" in rate_str else float(rate_str)
                        if 10.0 <= val <= 65.0:
                            fps = max(15, min(60, round(val)))
                            break
                    except Exception: pass
            if len(parts) >= 5 and parts[4]: vcodec = parts[4].lower()
            if len(parts) >= 6 and parts[5]: pix_fmt = parts[5].lower()
            for ln in lines:
                if "|" not in ln:
                    try: dur = float(ln)
                    except Exception: pass
        pa = await asyncio.create_subprocess_exec("ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=index", "-of", "csv=p=0", path, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
        aout, _ = await asyncio.wait_for(pa.communicate(), timeout=5)
        has_aud = bool(aout.decode().strip())
    except Exception: pass
    return w, h, fps, dur, has_aud, vcodec, pix_fmt

def fit_max_side(w: int, h: int, max_side: int):
    if max_side <= 0 or max(w, h) <= max_side: return w & ~1, h & ~1
    if w >= h: tw = max_side & ~1; th = max(16, int(round(tw * (h / w))) & ~1)
    else: th = max_side & ~1; tw = max(16, int(round(th * (w / h))) & ~1)
    return tw, th

async def prepare_webrtc_video(vpath: str, w: int, h: int, orig_fps: int, max_side: int, max_fps: int, vcodec: str, pix_fmt: str, has_aud: bool):
    tw, th = fit_max_side(w, h, max_side)
    tfps = max(15, min(max_fps, orig_fps))
    needs_norm = (vcodec not in ("h264", "avc1")) or ("10le" in pix_fmt) or (tw != w) or (th != h) or (orig_fps > max_fps)
    if not needs_norm:
        return vpath, tw, th, tfps, has_aud, False
    out_p = os.path.join(TMP_DIR, f"play_{int(time.time()*1000)}.mp4")
    cmd = [
        "ffmpeg", "-y", "-loglevel", "error", "-i", vpath,
        "-vf", f"scale={tw}:{th}:flags=lanczos,fps={tfps}",
        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "17",
        "-maxrate", "8000k", "-bufsize", "16000k",
        "-g", str(tfps * 2), "-pix_fmt", "yuv420p", "-movflags", "+faststart",
    ]
    if has_aud: cmd.extend(["-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-ac", "2"])
    cmd.append(out_p)
    proc = await asyncio.create_subprocess_exec(*cmd, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
    await asyncio.wait_for(proc.communicate(), timeout=180)
    if proc.returncode == 0 and os.path.exists(out_p) and os.path.getsize(out_p) > 1024:
        return out_p, tw, th, tfps, has_aud, True
    rm(out_p)
    return vpath, tw, th, tfps, has_aud, False

# ==================== VC / LIVE STREAM MEMBER TRACKER ====================
def extract_vc_peer(peer, users_map, chats_map):
    if isinstance(peer, raw_tp.PeerUser):
        uid = peer.user_id; u = users_map.get(uid)
        if u and getattr(u, "bot", False): return None, "", True
        return uid, (getattr(u, "first_name", "") if u else ""), True
    if isinstance(peer, raw_tp.PeerChannel):
        cid_raw = peer.channel_id; c = chats_map.get(cid_raw)
        return (-1000000000000 - cid_raw), (getattr(c, "title", "") if c else ""), False
    if isinstance(peer, raw_tp.PeerChat):
        cid_raw = peer.chat_id; c = chats_map.get(cid_raw)
        return (-cid_raw), (getattr(c, "title", "") if c else ""), False
    return None, "", True

async def resolve_peer_name(pid: int, is_user: bool) -> str:
    try:
        if is_user:
            u = await app.get_users(pid)
            return "" if getattr(u, "is_bot", False) else clean_name(getattr(u, "first_name", "") or "")
        return clean_name(getattr(await app.get_chat(pid), "title", "") or "")
    except Exception: return "दोस्त"

def queue_welcome_member(cid: int, pid: int, uname: str):
    if any(x[0] == pid for x in welcome_pending[cid]): return
    welcome_pending[cid].append((pid, uname))
    t = welcome_sched_tasks.get(cid)
    if t is None or t.done(): welcome_sched_tasks[cid] = asyncio.create_task(_welcome_scheduler(cid))

async def _welcome_scheduler(cid: int):
    try:
        await asyncio.sleep(1.5)
        while cid in vc_active and welcome_pending[cid]:
            pq, oq = prep_queues.get(cid), play_queues.get(cid)
            while (cid in vc_active) and (welcome_in_progress[cid] or bot_speaking[cid] or video_playing[cid] or (pq and not pq.empty()) or (oq and not oq.empty())):
                await asyncio.sleep(0.25)
            if cid not in vc_active or not welcome_pending[cid]: break
            raw_list = []
            while welcome_pending[cid] and len(raw_list) < 8:
                item = welcome_pending[cid].pop(0)
                if not is_user_welcomed(cid, item[0]): raw_list.append(item)
            if not raw_list: continue
            welcome_in_progress[cid] = True
            if not enqueue(cid, "welcome_batch", None, ", ".join(nm for _, nm in raw_list), raw_list, prio=1, is_owner=False, uid=raw_list[0][0]):
                welcome_in_progress[cid] = False
            await asyncio.sleep(0.6)
    except Exception: welcome_in_progress[cid] = False

def handle_vc_member_joined(cid: int, pid: int, raw_name: str):
    if cid not in vc_active or pid == MY_USER_ID or pid == cid: return
    now = time.monotonic()
    if pid == OWNER_ID:
        if now - last_boss_vc_welcome.get(cid, 0.0) < 8.0: return
        owner_left_vc[cid] = False; last_boss_vc_welcome[cid] = now
        enqueue(cid, "boss_vc_join", None, DEVELOPER_NAME, "boss_rejoin", prio=0, is_owner=True, uid=OWNER_ID)
        return
    if is_user_welcomed(cid, pid) or now < welcome_inflight_until.get((cid, pid), 0.0): return
    welcome_inflight_until[(cid, pid)] = now + 35.0
    queue_welcome_member(cid, pid, clean_name(raw_name))

async def get_input_group_call(cid: int):
    peer = await app.resolve_peer(cid)
    if isinstance(peer, raw_tp.InputPeerChannel):
        full = await app.invoke(raw_fn.channels.GetFullChannel(channel=raw_tp.InputChannel(channel_id=peer.channel_id, access_hash=peer.access_hash)))
    elif isinstance(peer, raw_tp.InputPeerChat):
        full = await app.invoke(raw_fn.messages.GetFullChat(chat_id=peer.chat_id))
    else: return None
    return getattr(full.full_chat, "call", None)

async def sync_vc_participants(cid: int, first_scan: bool = False):
    call_ref = vc_call_refs.get(cid)
    if call_ref is None:
        call_ref = await get_input_group_call(cid)
        if call_ref is None: vc_active.discard(cid); return
        vc_call_refs[cid] = call_ref; call_id_to_chat[call_ref.id] = cid
    current_ids, new_members, offset = set(), [], ""
    for _ in range(3):
        res = await app.invoke(raw_fn.phone.GetGroupParticipants(call=call_ref, ids=[], sources=[], offset=offset, limit=100))
        users_map, chats_map = {u.id: u for u in (getattr(res, "users", None) or [])}, {c.id: c for c in (getattr(res, "chats", None) or [])}
        for p in (getattr(res, "participants", None) or []):
            if getattr(p, "left", False) or getattr(p, "is_self", False): continue
            pid, pname, is_user = extract_vc_peer(p.peer, users_map, chats_map)
            if pid is None or pid == MY_USER_ID or pid == cid: continue
            current_ids.add(pid)
            vc_state[cid][pid] = {"muted": bool(getattr(p, "muted", False)), "active": getattr(p, "active_date", 0) or 0}
            if pname: vc_names[cid][pid] = clean_name(pname)
            if pid not in known_vc_members[cid]: new_members.append((pid, pname, is_user))
        nxt = getattr(res, "next_offset", "") or ""
        if not nxt or nxt == offset: break
        offset = nxt
    for lpid in (known_vc_members[cid] - current_ids):
        known_vc_members[cid].discard(lpid)
        if lpid == OWNER_ID: owner_left_vc[cid] = True
    if first_scan: log("❖ VC Snapshot", f"{len(current_ids)} members visible in VC/Live.", "c")
    if len(known_vc_members[cid]) != len(current_ids): mark_screens_dirty()
    for pid, pname, is_user in new_members:
        known_vc_members[cid].add(pid)
        if first_scan and pid == OWNER_ID: continue
        if not pname:
            pname = await resolve_peer_name(pid, is_user)
            if not pname: continue
            vc_names[cid][pid] = pname
        handle_vc_member_joined(cid, pid, pname)

async def vc_poll_loop(cid: int, wait_intro: float = 0.8):
    await asyncio.sleep(max(0.6, wait_intro))
    if cid not in vc_active: return
    try: await sync_vc_participants(cid, first_scan=True)
    except Exception: pass
    while cid in vc_active:
        await asyncio.sleep(2.5)
        if cid not in vc_active: break
        try: await sync_vc_participants(cid, first_scan=False)
        except Exception as e:
            if FloodWait is not None and isinstance(e, FloodWait): await asyncio.sleep(getattr(e, "value", 5) + 1); continue
            if "GROUPCALL" in str(e).upper(): vc_call_refs.pop(cid, None)
            await asyncio.sleep(1.5)

@app.on_raw_update(group=-2)
async def on_raw_vc(_, update, users, chats):
    try:
        if isinstance(update, raw_tp.UpdateGroupCallParticipants):
            cid = call_id_to_chat.get(getattr(getattr(update, "call", None), "id", None))
            if not cid or cid not in vc_active: return
            for p in (getattr(update, "participants", None) or []):
                if getattr(p, "is_self", False): continue
                pid, pname, is_user = extract_vc_peer(p.peer, users or {}, chats or {})
                if pid is None or pid == MY_USER_ID or pid == cid: continue
                if getattr(p, "left", False):
                    known_vc_members[cid].discard(pid); vc_state[cid].pop(pid, None)
                    if pid == OWNER_ID: owner_left_vc[cid] = True
                    mark_screens_dirty()
                else:
                    vc_state[cid][pid] = {"muted": bool(getattr(p, "muted", False)), "active": getattr(p, "active_date", 0) or 0}
                    if pname: vc_names[cid][pid] = clean_name(pname)
                if getattr(p, "left", False): pass
                elif (pid not in known_vc_members[cid]) or getattr(p, "just_joined", False):
                    known_vc_members[cid].add(pid); mark_screens_dirty()
                    if not pname:
                        pname = await resolve_peer_name(pid, is_user)
                        if not pname: continue
                        vc_names[cid][pid] = pname
                    handle_vc_member_joined(cid, pid, pname)
    except Exception: pass

@app.on_message((filters.group | filters.channel) & ~filters.bot, group=-1)
async def capture_tg_screen(_, m):
    try:
        cid = m.chat.id
        if cid not in vc_active: return
        raw_t = (m.text or m.caption or "").strip()
        if not raw_t: raw_t = "[Photo]" if m.photo else ("[Video]" if m.video else ("[Sticker]" if m.sticker else ("[Audio]" if (m.voice or m.audio) else ("[File]" if m.document else ""))))
        if not raw_t: return
        u = m.from_user
        who = "Deep (Boss)" if (u and u.id == OWNER_ID) else (_clean_ui(u.first_name) if u else (_clean_ui(getattr(m.sender_chat, "title", "")) or "Channel"))
        live_tg_bubbles[cid].append((who[:16] or "User", (_clean_ui(raw_t) or "[Media]")[:40], datetime.now().strftime("%H:%M"), bool(m.outgoing)))
        screen_dirty[cid] = True
        screen_events.append(('cmd', f"{who[:14]}: {(_clean_ui(raw_t) or '[Media]')[:44]}"))
    except Exception: pass

# ==================== PURE DIRECT VOICE WORKERS (ZERO AI) ====================
async def prep_worker(cid):
    pq, oq = prep_queues[cid], play_queues[cid]
    while True:
        prio, _, itype, uname, payload, is_owner, uid = await pq.get()
        is_wel = (itype == "welcome_batch")
        try:
            t0, vkey = time.monotonic(), group_voices.get(cid, "1")
            if (cid in speak_off_groups) or (cid not in vc_active) or video_playing[cid]:
                if is_wel: welcome_in_progress[cid] = False
                continue
            if itype == "boss_vc_join":
                reply, used = BOSS_VC_FALLBACKS[next(boss_vc_seq) % len(BOSS_VC_FALLBACKS)], "boss-rejoin"
            elif is_wel:
                names_csv = ", ".join(nm for _, nm in payload) if isinstance(payload, list) else uname
                place = "वेलकम टू द जॉर्ड लाइव" if cid == JOD_LIVE_CHAT_ID else "वेलकम टू द जीसी"
                reply, used = f"हेलो {names_csv}, {place}!", ("jod-live" if cid == JOD_LIVE_CHAT_ID else "gc-welcome")
            else:
                reply, used = payload, "direct"
            out_f, dur, v_eng = await synth(reply, vkey, next(slot_counter) % 32)
            await oq.put((prio, next(pq_seq), itype, out_f, dur, reply, int((time.monotonic() - t0) * 1000), used, v_eng, uid, payload))
        except ContentBlocked as cb:
            log("🚫 Blocked", str(cb), "y")
            if is_wel: welcome_in_progress[cid] = False
        except QuotaExhausted:
            if time.monotonic() - last_quota_notice["t"] > 45.0:
                last_quota_notice["t"] = time.monotonic()
                log("⏳ Quota", "ElevenLabs व Gemini TTS कोटा पूरा है।", "y")
            if is_wel: welcome_in_progress[cid] = False
        except Exception as e:
            log("◈", f"Prep Notice: {str(e)[:100]}", "y")
            if is_wel: welcome_in_progress[cid] = False
        finally: pq.task_done()

async def play_worker(cid):
    oq = play_queues[cid]
    while True:
        _, _, itype, out_f, dur, reply, prep_ms, used, v_eng, uid, payload = await oq.get()
        is_wel, mux_mp4 = (itype == "welcome_batch"), None
        try:
            if (cid in speak_off_groups) or (cid not in vc_active) or video_playing[cid]: continue
            bot_speaking[cid] = True; mark_screens_dirty(); music_hold(cid)
            if screen_sharing[cid]:
                mux_mp4 = os.path.join(TMP_DIR, f"scr_spk_{cid}_{int(time.time()*1000)}.mp4")
                await build_bot_screen_mp4(cid, mux_mp4, audio_wav=out_f)
                await play_file(cid, MediaStream(mux_mp4, audio_parameters=AudioQuality.STUDIO, video_parameters=VideoParameters(width=SCR_W, height=SCR_H, frame_rate=SCR_FPS)))
            else:
                await play_audio_studio(cid, out_f)
            if is_wel and isinstance(payload, list):
                for b_pid, b_name in payload: mark_user_welcomed(cid, b_pid, b_name)
            log("⚡ VC Speak", f"[{prep_ms}ms | {used} | {v_eng}] → {reply}", "g")
            await asyncio.sleep(dur + 0.20)
        except NoVC: vc_active.discard(cid); video_playing[cid] = False; screen_sharing[cid] = False
        except Exception as e: log("◈", f"Play Notice: {str(e)[:100]}", "y")
        finally:
            rm(out_f); rm(mux_mp4); bot_speaking[cid] = False; mark_screens_dirty()
            if cid in music and oq.empty(): asyncio.create_task(music_resume(cid))
            if screen_sharing[cid] and cid in screen_resume_ev:
                screen_resume_ev[cid].set()
            if is_wel: welcome_in_progress[cid] = False
            oq.task_done()

def ensure_worker(cid):
    if cid not in prep_queues:
        prep_queues[cid], play_queues[cid] = asyncio.PriorityQueue(maxsize=24), asyncio.PriorityQueue(maxsize=24)
        prep_workers[cid], play_workers[cid] = asyncio.create_task(prep_worker(cid)), asyncio.create_task(play_worker(cid))

def enqueue(cid, itype, msg, uname, payload, prio=1, is_owner=False, uid=0):
    ensure_worker(cid); pq = prep_queues[cid]
    if pq.full(): return False
    pq.put_nowait((prio, next(pq_seq), itype, uname, payload, is_owner, uid)); return True

# ==================== DM AUTO-LINK ====================
@app.on_message(filters.private & ~filters.me & ~filters.bot)
async def on_dm(_, m):
    try:
        if not m.from_user or m.from_user.id == 777000: return
        uid, txt = m.from_user.id, (m.text or m.caption or "").strip()
        if txt.startswith(("/", "!")) or not dm_enabled: return
        now = time.monotonic()
        if now - dm_cooldowns.get(uid, 0.0) < 2.0: return
        dm_cooldowns[uid] = now
        live_dm_feed.append((_clean_ui(m.from_user.first_name or "User") or "User", _clean_ui(txt) or "[Media]", datetime.now().strftime("%H:%M")))
        mark_screens_dirty()
        await safe_reply(m, DM_LINK_MSG, plain=True)
    except Exception: pass

@app.on_message((filters.group | filters.channel | filters.private) & filters.command("dm", prefixes=PFX))
async def cmd_dm(_, m):
    global dm_enabled
    if not is_owner_msg(m): return
    arg = m.command[1].strip().lower() if len(m.command) > 1 else ""
    dm_enabled = True if arg in ("on", "1", "start") else (False if arg in ("off", "0", "stop") else not dm_enabled)
    mark_screens_dirty(); await safe_reply(m, f"💠 **DM Links:** `{'🟢 ON' if dm_enabled else '🔴 OFF'}`")

@app.on_message((filters.group | filters.channel | filters.private) & filters.command("resetdm", prefixes=PFX))
async def cmd_resetdm(_, m):
    if is_owner_msg(m): dm_cooldowns.clear(); live_dm_feed.clear(); mark_screens_dirty(); await safe_reply(m, "🛡️ **DM Cooldowns Cleared.**")

# ==================== VC & SCREEN SHARE COMMANDS ====================
async def _rel(cid, d, out_f=None):
    await asyncio.sleep(d); rm(out_f); bot_speaking[cid] = False

@app.on_message((filters.group | filters.channel) & filters.command("joinvc", prefixes=PFX))
async def cmd_joinvc(_, m):
    global last_vc_chat_id
    if not is_owner_msg(m): return
    cid, out_f = m.chat.id, None
    title = getattr(m.chat, "title", None) or str(cid); vc_titles[cid] = title
    log("⚙️ Cmd", f"[{title}] /joinvc", "c")
    try:
        ensure_worker(cid)
        if cid in video_stop_ev: video_stop_ev[cid].set()
        if cid in screen_stop_ev: screen_stop_ev[cid].set()
        video_playing[cid] = False; screen_sharing[cid] = False; welcome_in_progress[cid] = False
        owner_left_vc[cid] = False; known_vc_members[cid].clear(); welcome_pending[cid].clear()
        for t in (welcome_sched_tasks.pop(cid, None), vc_poll_tasks.pop(cid, None)):
            if t and not t.done(): t.cancel()
        old_c = vc_call_refs.pop(cid, None)
        if old_c: call_id_to_chat.pop(old_c.id, None)
        drain_queue(prep_queues.get(cid)); drain_queue(play_queues.get(cid))
        vkey, dur = group_voices.get(cid, "1"), 0.35
        if cid not in speak_off_groups:
            try: out_f, dur = await get_join_greet_wav(vkey)
            except Exception: out_f = ensure_silence_wav()
        else: out_f = ensure_silence_wav()
        bot_speaking[cid] = True; await play_audio_studio(cid, out_f)
        vc_active.add(cid); last_vc_chat_id = cid
        vc_poll_tasks[cid] = asyncio.create_task(vc_poll_loop(cid, wait_intro=dur + 0.5))
        asyncio.create_task(prewarm_leave_wav(vkey))
        asyncio.create_task(_rel(cid, dur + 0.3, out_f))
        log("⚡", f"VC Active in '{title}'", "g")
        await safe_reply(m, f"⚡ **Active!**\n🎙️ **Voice:** `{VOICES[vkey][0]}`\n👑 **Boss:** **{DEVELOPER_NAME}** (`{OWNER_ID}`)")
    except NoVC: bot_speaking[cid] = False; rm(out_f); await safe_reply(m, "◈ **No active VC found!** Start VC first.")
    except Exception as e: bot_speaking[cid] = False; rm(out_f); await safe_reply(m, f"◈ Error: `{e}`")

# ==================== MUSIC (screen share ke SAATH bhi chalta hai) ====================
# Screen ki ek chhoti 12s loop clip ko bina re-encode (-c:v copy) gaane ke saath jodte hain => 1-2s me ready, lag nahi.
# Bot bolta (welcome/TTS) hai to gaana ruk jata hai, bolne ke baad wahin se wapas chalu.
music, music_q = {}, defaultdict(list)

async def media_dur(path):
    try:
        p = await asyncio.create_subprocess_exec("ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
        o, _ = await asyncio.wait_for(p.communicate(), timeout=15)
        return float(o.decode().strip() or 0)
    except Exception: return 0.0

async def fetch_music(query: str):
    import hashlib
    base = os.path.join(CACHE_DIR, "mus_" + hashlib.md5(query.encode()).hexdigest()[:12]); out = base + ".mp3"
    if not os.path.exists(out):
        src_ = query if re.match(r"https?://", query) else f"ytsearch1:{query}"
        p = await asyncio.create_subprocess_exec(sys.executable, "-m", "yt_dlp", "-x", "--audio-format", "mp3", "--audio-quality", "0", "--no-playlist", "--no-warnings",
                                                 "-o", base + ".%(ext)s", "--print", "title", "--no-simulate", src_, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
        o, e = await asyncio.wait_for(p.communicate(), timeout=240)
        if p.returncode != 0 or not os.path.exists(out): raise RuntimeError((e or b"").decode(errors="ignore").strip()[-110:] or "download failed")
        ttl = (o.decode(errors="ignore").strip().splitlines() or [query])[-1][:60]
        try: open(base + ".txt", "w", encoding="utf-8").write(ttl)
        except Exception: pass
    try: ttl = open(base + ".txt", encoding="utf-8").read().strip() or query
    except Exception: ttl = query[:60]
    return out, ttl

def music_pos(m): return m["pos"] if m.get("paused") else m["offset"] + (time.monotonic() - m["start"])

async def _ff(*a):
    p = await asyncio.create_subprocess_exec("ffmpeg", "-y", "-loglevel", "error", *a, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE)
    _, e = await asyncio.wait_for(p.communicate(), timeout=120)
    if p.returncode != 0: raise RuntimeError((e or b"").decode(errors="ignore").strip()[-110:])

async def music_stream_file(cid, path, pos, dur):
    tag = f"{cid}_{int(time.time()*1000)}"
    if screen_sharing[cid]:
        png, loopf, out = (os.path.join(TMP_DIR, f"{n}_{tag}.{x}") for n, x in (("musscr", "png"), ("musloop", "mp4"), ("musmux", "mp4")))
        await asyncio.to_thread(render_bot_screen, cid, screen_cfg.get(cid, "synthwave"), png)
        await _ff("-loop", "1", "-framerate", str(SCR_FPS), "-i", png, "-t", "12", "-vf", f"scale={SCR_W}:{SCR_H}:flags=lanczos,format=yuv420p", "-r", str(SCR_FPS),
                  "-c:v", "libx264", "-preset", "veryfast", "-tune", "stillimage", "-crf", "19", "-g", str(SCR_FPS * 2), "-pix_fmt", "yuv420p", loopf)
        await _ff("-stream_loop", "-1", "-i", loopf, "-ss", f"{pos:.2f}", "-i", path, "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
                  "-t", f"{max(dur - pos, 1):.2f}", "-movflags", "+faststart", out)
        rm(png); rm(loopf); return out
    if pos < 1: return path
    out = os.path.join(TMP_DIR, f"musaud_{tag}.m4a")
    await _ff("-ss", f"{pos:.2f}", "-i", path, "-c:a", "aac", "-b:a", "192k", out); return out

async def music_play(cid, pos=0.0):
    m = music.get(cid)
    if not m: return
    m["gen"] += 1; gen = m["gen"]
    try:
        f = await music_stream_file(cid, m["path"], pos, m["dur"])
        if music.get(cid) is not m or m["gen"] != gen: (f != m["path"]) and rm(f); return
        if f.endswith(".mp4"):
            st = MediaStream(f, audio_parameters=AudioQuality.STUDIO, video_parameters=VideoParameters(width=SCR_W, height=SCR_H, frame_rate=SCR_FPS))
        else:
            st = MediaStream(f, audio_parameters=AudioQuality.STUDIO, video_flags=MediaStream.Flags.IGNORE)
        await play_file(cid, st)
    except NoVC: music.pop(cid, None); return
    except Exception as e: log("◈ Music Err", str(e)[:100], "red"); return
    old = m.get("tmp"); m["tmp"] = f if f != m["path"] else None
    if old and old != m["tmp"]: rm(old)
    m.update(offset=pos, start=time.monotonic(), paused=False)
    vc_active.add(cid); asyncio.create_task(music_watch(cid, m, gen))

async def music_watch(cid, m, gen):
    while music.get(cid) is m and m["gen"] == gen and not m.get("paused"):
        left = m["dur"] - music_pos(m)
        if left <= 0.5: return await music_next(cid)
        await asyncio.sleep(min(left, 2.0))

async def music_next(cid):
    m = music.pop(cid, None)
    if m: m["gen"] += 1; rm(m.get("tmp"))
    if music_q[cid]:
        music[cid] = music_q[cid].pop(0); await music_play(cid, 0.0)
    else:
        log("🎵", "Queue khatam.", "y")
        if screen_sharing[cid] and cid in screen_resume_ev: screen_resume_ev[cid].set()

def music_hold(cid):
    m = music.get(cid)
    if m and not m.get("paused"): m["pos"] = music_pos(m); m["paused"] = True; m["gen"] += 1

async def music_resume(cid):
    m = music.get(cid)
    if not m or not m.get("paused"): return
    if m["pos"] >= m["dur"] - 0.5: return await music_next(cid)
    await music_play(cid, m["pos"])

async def music_stop(cid):
    m = music.pop(cid, None); music_q[cid].clear()
    if m: m["gen"] += 1; rm(m.get("tmp"))

@app.on_message((filters.group | filters.channel) & filters.command(["play", "music", "song"], prefixes=PFX))
async def cmd_play(_, m):
    if not is_owner_msg(m): return
    cid, rep_ = m.chat.id, m.reply_to_message
    q = " ".join(m.command[1:]).strip()
    if video_playing[cid]: return await safe_reply(m, "◈ Pehle video band karo: `/stopvideo`")
    aud = rep_ and (rep_.audio or rep_.voice or (rep_.document and str(getattr(rep_.document, "mime_type", "")).startswith("audio")))
    if rep_ and not q and not aud: return await safe_reply(m, "◈ Ye audio nahi hai. Video ke liye `/vplay`; gaane ke liye `/play naam` ya audio pe reply.")
    if not q and not aud: return await safe_reply(m, "◈ Use: `/play gaane ka naam / link` ya kisi audio pe reply karke `/play`")
    try:
        await safe_reply(m, "🎵 Dhoondh raha hoon / download..." if q else "🎵 Audio download...")
        if q: path, title = await fetch_music(q)
        else:
            mm = rep_.audio or rep_.voice or rep_.document
            path = os.path.join(CACHE_DIR, f"mus_tg_{mm.file_unique_id}.bin")
            if not os.path.exists(path):
                dl = await rep_.download(file_name=path)
                if dl and os.path.abspath(dl) != os.path.abspath(path): os.replace(dl, path)
            title = (getattr(mm, "title", None) or getattr(mm, "file_name", None) or "Audio")[:60]
        dur = await media_dur(path)
        if dur < 1: raise RuntimeError("audio read nahi hua")
    except Exception as e: return await safe_reply(m, f"◈ Music Error: `{str(e)[:120]}`")
    item = dict(path=path, title=title, dur=dur, gen=0, paused=False, offset=0.0, start=time.monotonic(), pos=0.0, tmp=None)
    if cid in music:
        music_q[cid].append(item); return await safe_reply(m, f"➕ Queue #{len(music_q[cid])}: **{title}**")
    music[cid] = item; vc_titles[cid] = getattr(m.chat, "title", None) or str(cid)
    log("🎵", f"Playing: {title}", "g")
    await music_play(cid, 0.0)
    if cid in music:
        await safe_reply(m, f"🎵 **Now Playing:** {title} · `{int(dur//60)}:{int(dur%60):02d}`" + ("\n❖ Screen share ke saath chal raha hai" if screen_sharing[cid] else ""))
    else: await safe_reply(m, "◈ **No active VC found!** Pehle VC start karo.")

@app.on_message((filters.group | filters.channel) & filters.command(["skip", "next"], prefixes=PFX))
async def cmd_skip(_, m):
    if not is_owner_msg(m): return
    if m.chat.id not in music: return await safe_reply(m, "◈ Koi gaana nahi chal raha.")
    await safe_reply(m, "⏭️ Skip"); await music_next(m.chat.id)

@app.on_message((filters.group | filters.channel) & filters.command(["stopmusic", "stopsong"], prefixes=PFX))
async def cmd_stopmusic(_, m):
    if not is_owner_msg(m): return
    cid = m.chat.id; await music_stop(cid)
    if screen_sharing[cid] and cid in screen_resume_ev: screen_resume_ev[cid].set()
    else:
        try: await play_audio_studio(cid, ensure_silence_wav())
        except Exception: pass
    await safe_reply(m, "⏹️ **Music Stopped.**")

SYNTH_CMDS, RGB_CMDS = {"synthscreen", "screen1", "synth"}, {"rgbscreen", "screen2", "rgb"}
SCREEN_CMDS = ["screenshare", "share", "screen"] + sorted(SYNTH_CMDS | RGB_CMDS)

def parse_screen_cmd(name: str, args):
    name = (name or "").lower().lstrip("/!")
    low = [a.lower() for a in args]
    theme = "synthwave" if name in SYNTH_CMDS else ("rgb" if name in RGB_CMDS else "synthwave")
    if name not in SYNTH_CMDS | RGB_CMDS:
        if any(a in ("rgb", "2") for a in low): theme = "rgb"
    res = "720" if any(a in ("720", "720p") for a in low) else "1080"
    return theme, res

async def run_screenshare(cid: int, reply_msg=None, theme: str = "synthwave", res: str = "1080"):
    global last_vc_chat_id, SCR_W, SCR_H, SCR_FPS
    if Image is None or VCScreen is None: return await safe_reply(reply_msg, "◈ vc_ui.py / Pillow missing — `pip install pillow`.")
    SCR_W, SCR_H, SCR_FPS = SCR_PRESETS.get(res, SCR_PRESETS["1080"])
    screen_cfg[cid] = theme
    if cid in video_stop_ev: video_stop_ev[cid].set()
    if cid in screen_stop_ev: screen_stop_ev[cid].set()
    video_playing[cid] = False
    ev = screen_stop_ev[cid] = asyncio.Event()
    res_ev = screen_resume_ev[cid] = asyncio.Event()
    screen_sharing[cid] = True; screen_dirty[cid] = False

    os_screens = []
    if MediaDevices is not None:
        try: os_screens = MediaDevices.screen_devices() or []
        except Exception: pass
    if os_screens:
        try:
            await play_file(cid, MediaStream(os_screens[0], audio_flags=MediaStream.Flags.IGNORE, video_parameters=VideoParameters(width=1280, height=720, frame_rate=24)))
            vc_active.add(cid); last_vc_chat_id = cid
            await safe_reply(reply_msg, "🖥️ **Live OS Screen Share Started!**\n❖ Stop: `/stopscreen`")
            await ev.wait(); return
        except Exception: pass

    scr_a, scr_b, use_a = os.path.join(TMP_DIR, f"screen_a_{cid}.mp4"), os.path.join(TMP_DIR, f"screen_b_{cid}.mp4"), True
    try:
        cur_mp4 = scr_a
        t_b = time.monotonic()
        await build_bot_screen_mp4(cid, cur_mp4)
        await play_file(cid, MediaStream(cur_mp4, audio_flags=MediaStream.Flags.IGNORE, video_parameters=VideoParameters(width=SCR_W, height=SCR_H, frame_rate=SCR_FPS)))
        vc_active.add(cid); last_vc_chat_id = cid
        log("🖥️", f"{THEME_NAMES.get(theme, theme)} Screen {SCR_W}x{SCR_H} Active (first frame {time.monotonic() - t_b:.1f}s)", "g")
        if cid in music: asyncio.create_task(music_play(cid, music_pos(music[cid]) if not music[cid].get('paused') else music[cid]['pos']))
        await safe_reply(reply_msg, f"🖥️ **{THEME_NAMES.get(theme, theme)} Screen Started** · `{SCR_W}x{SCR_H}`\n❖ Switch: `/play` · `/skip` · `/stopmusic` · `/synthscreen` · `/rgbscreen` · Stop: `/stopscreen`")

        last_push, last_sig, last_ping = time.monotonic(), screen_sig(cid), 0.0
        while not ev.is_set():
            try:
                await asyncio.wait_for(res_ev.wait(), timeout=1.0)
                res_ev.clear(); need_update = True
            except asyncio.TimeoutError:
                now = time.monotonic(); sig = screen_sig(cid)
                need_update = (sig != last_sig and now - last_push >= SCR_MIN_GAP) or (now - last_push >= SCR_FILE_SEC - 15)
            if ev.is_set(): break
            if need_update and (not bot_speaking[cid]) and (cid not in music):
                last_sig = screen_sig(cid)
                if time.monotonic() - last_ping > 30:
                    last_ping = time.monotonic()
                    try:
                        _t0 = time.monotonic(); await app.get_me(); net_latency["ms"] = int((time.monotonic() - _t0) * 1000)
                    except Exception: pass
                nxt_mp4 = scr_b if use_a else scr_a
                use_a = not use_a
                await build_bot_screen_mp4(cid, nxt_mp4)
                if ev.is_set(): break
                if not bot_speaking[cid]:
                    await play_file(cid, MediaStream(nxt_mp4, audio_flags=MediaStream.Flags.IGNORE, video_parameters=VideoParameters(width=SCR_W, height=SCR_H, frame_rate=SCR_FPS)))
                    cur_mp4 = nxt_mp4
                    last_push = time.monotonic()
    except NoVC: await safe_reply(reply_msg, "◈ **No active VC found!** Start VC first.")
    except Exception as e: log("◈ Screen Err", f"{e}", "red"); await safe_reply(reply_msg, f"◈ Screen Share Error: `{e}`")
    finally:
        if screen_stop_ev.get(cid) is ev: screen_sharing[cid] = False
        rm(scr_a); rm(scr_b)

@app.on_message((filters.group | filters.channel) & filters.command(SCREEN_CMDS, prefixes=PFX))
async def cmd_screenshare(_, m):
    if not is_owner_msg(m): return
    cid = m.chat.id; vc_titles[cid] = getattr(m.chat, "title", None) or str(cid)
    theme, res = parse_screen_cmd(m.command[0], m.command[1:])
    log("⚙️ Cmd", f"[{vc_titles[cid]}] /{m.command[0]} → {theme} {res}p", "c")
    asyncio.create_task(run_screenshare(cid, m, theme, res))

@app.on_message((filters.group | filters.channel) & filters.command(["stopscreen", "stopshare"], prefixes=PFX))
async def cmd_stopscreen(_, m):
    if not is_owner_msg(m): return
    cid = m.chat.id
    if cid in screen_stop_ev: screen_stop_ev[cid].set()
    if cid in screen_resume_ev: screen_resume_ev[cid].set()
    screen_sharing[cid] = False
    try:
        if cid in music: await music_play(cid, music_pos(music[cid]) if not music[cid].get('paused') else music[cid]['pos'])
        else: await play_audio_studio(cid, ensure_silence_wav())
    except Exception: pass
    log("🖥️", "Screen Share Stopped.", "y"); await safe_reply(m, "⏹️ **Screen Share Stopped.**")

@app.on_message((filters.group | filters.channel) & filters.command("vplay", prefixes=PFX))
async def cmd_vplay(_, m):
    global last_vc_chat_id
    if not is_owner_msg(m): return
    cid, rep = m.chat.id, m.reply_to_message
    await music_stop(cid)
    args = m.command[1:] if len(m.command) > 1 else []
    # मोबाइल Termux पर WebRTC ब्लर/लैग रोकने के लिए डिफ़ॉल्ट 720p 30fps (चाहें तो /vplay 1080 या /vplay 60 लिखें)
    max_side, max_fps = 1920, 30   # <=1080p H.264 ho to bina re-encode, original file seedha chalti hai
    for a in args:
        al = a.lower()
        if al in ("1080", "1080p", "fhd"): max_side = 1920
        elif al in ("60", "60fps"): max_fps = 60
        elif al in ("480", "480p", "sd"): max_side = 854
        elif al in ("720", "720p", "hd"): max_side = 1280
    if not rep or not (rep.video or rep.animation or (rep.document and (rep.document.mime_type or "").startswith("video/"))):
        return await safe_reply(m, "🎬 Reply to a **video** with `/vplay` (720p 30fps best for mobile, or `/vplay 1080`).")
    vpath, norm_path, ev = os.path.join(TMP_DIR, f"vid_{cid}_{int(time.time())}.mp4"), None, None
    try:
        if cid in screen_stop_ev: screen_stop_ev[cid].set()
        if cid in screen_resume_ev: screen_resume_ev[cid].set()
        screen_sharing[cid] = False
        media_ = rep.video or rep.animation or rep.document
        cached = os.path.join(CACHE_DIR, f"vid_{getattr(media_, 'file_unique_id', None) or int(time.time())}.mp4")
        if os.path.exists(cached) and os.path.getsize(cached) > 1024:
            dl_path = cached; await safe_reply(m, "❖ **Cached video, instant start!**")
        else:
            await safe_reply(m, "❖ **Downloading video...**")
            dl_path = await rep.download(file_name=cached)
            if dl_path and os.path.abspath(dl_path) != os.path.abspath(cached) and os.path.exists(dl_path):
                try: os.replace(dl_path, cached); dl_path = cached
                except Exception: pass
            prune_video_cache()
        if not dl_path or not os.path.exists(dl_path) or os.path.getsize(dl_path) < 1024: return await safe_reply(m, "◈ **Download failed.**")
        vpath = dl_path
        w, h, orig_fps, dur, has_aud, vcodec, pix_fmt = await probe_video(vpath)
        play_path, tw, th, tfps, has_aud, is_reenc = await prepare_webrtc_video(vpath, w, h, orig_fps, max_side, max_fps, vcodec, pix_fmt, has_aud)
        if is_reenc: norm_path = play_path
        mb = os.path.getsize(play_path) / (1024 * 1024)
        kwargs = {"audio_parameters": AudioQuality.STUDIO, "video_parameters": VideoParameters(width=tw, height=th, frame_rate=tfps)}
        if not has_aud: kwargs["audio_flags"] = MediaStream.Flags.IGNORE
        if cid in video_stop_ev: video_stop_ev[cid].set()
        ev = video_stop_ev[cid] = asyncio.Event(); video_playing[cid] = True
        await play_file(cid, MediaStream(play_path, **kwargs))
        vc_active.add(cid); last_vc_chat_id = cid
        await safe_reply(m, f"🎬 **Streaming:** `{tw}x{th}` @ `{tfps} FPS` (`{mb:.1f} MB`)\n❖ Stop: `/stopv`")
        try: await asyncio.wait_for(ev.wait(), timeout=(dur + 1.5 if dur > 0 else 7200.0))
        except asyncio.TimeoutError: pass
    except NoVC: await safe_reply(m, "◈ **No active VC found!**")
    except Exception as e: await safe_reply(m, f"◈ Error: `{e}`")
    finally:
        if ev is not None and video_stop_ev.get(cid) is ev: video_playing[cid] = False
        rm(vpath); rm(norm_path)

@app.on_message((filters.group | filters.channel) & filters.command(["stopv", "stopvideo"], prefixes=PFX))
async def cmd_stopv(_, m):
    if not is_owner_msg(m): return
    cid, out_f = m.chat.id, None
    if cid in video_stop_ev: video_stop_ev[cid].set()
    if cid in screen_stop_ev: screen_stop_ev[cid].set()
    if cid in screen_resume_ev: screen_resume_ev[cid].set()
    video_playing[cid] = False; screen_sharing[cid] = False
    try:
        out_f, dur, _ = await synth("वीडियो बंद कर दिया भाई!", group_voices.get(cid, "1"), 91)
        bot_speaking[cid] = True; await play_audio_studio(cid, out_f); asyncio.create_task(_rel(cid, dur + 0.25, out_f))
    except Exception:
        rm(out_f)
        try: await play_audio_studio(cid, ensure_silence_wav())
        except Exception: pass
        bot_speaking[cid] = False
    await safe_reply(m, "⏹️ **Video / Screen Stopped.**")

@app.on_message((filters.group | filters.channel) & filters.command("leavevc", prefixes=PFX))
async def cmd_leavevc(_, m):
    if not is_owner_msg(m): return
    cid = m.chat.id
    log("⚙️ Cmd", f"[{getattr(m.chat, 'title', cid)}] /leavevc", "c")
    if cid in video_stop_ev: video_stop_ev[cid].set()
    if cid in screen_stop_ev: screen_stop_ev[cid].set()
    if cid in screen_resume_ev: screen_resume_ev[cid].set()
    video_playing[cid] = False; screen_sharing[cid] = False; welcome_in_progress[cid] = False
    welcome_pending[cid].clear()
    for t in (welcome_sched_tasks.pop(cid, None), vc_poll_tasks.pop(cid, None)):
        if t and not t.done(): t.cancel()
    old_c = vc_call_refs.pop(cid, None)
    if old_c: call_id_to_chat.pop(old_c.id, None)
    drain_queue(prep_queues.get(cid)); drain_queue(play_queues.get(cid))
    if (cid in vc_active) and (cid not in speak_off_groups):
        try: out_f, dur = await get_leave_wav(group_voices.get(cid, "1")); bot_speaking[cid] = True; await play_audio_studio(cid, out_f); await asyncio.sleep(dur + 0.30)
        except Exception: pass
        finally: bot_speaking[cid] = False
    vc_active.discard(cid); owner_left_vc[cid] = False; known_vc_members[cid].clear()
    try: await call_py.leave_call(cid)
    except Exception: pass
    await safe_reply(m, "🔌 **I left the VC.**")

@app.on_message((filters.group | filters.channel) & filters.command("tts", prefixes=PFX))
async def cmd_tts(_, m):
    global tts_mode
    if not is_owner_msg(m): return
    arg = m.command[1].strip().lower() if len(m.command) > 1 else ""
    if arg in ("gemini", "g"): tts_mode = "gemini"
    elif arg in ("eleven", "11", "el"): tts_mode = "eleven"
    elif arg in ("auto", "a"): tts_mode = "auto"
    else: tts_mode = "gemini" if tts_mode == "auto" else "auto"
    mark_screens_dirty()
    await safe_reply(m, f"🎙️ **TTS Engine:** `{tts_mode.upper()}` (`auto = ElevenLabs + Gemini Backup`)")

@app.on_message((filters.group | filters.channel) & filters.command("resetwelcome", prefixes=PFX))
async def cmd_resetwelcome(_, m):
    if is_owner_msg(m): welcomed_db.pop(str(m.chat.id), None); save_welcomed_db(); mark_screens_dirty(); await safe_reply(m, "🛡️ **Welcomed List Cleared.**")

@app.on_message((filters.group | filters.channel) & filters.command("speak", prefixes=PFX))
async def cmd_speak(_, m):
    if not is_owner_msg(m): return
    cid = m.chat.id
    if cid in speak_off_groups: speak_off_groups.discard(cid); await safe_reply(m, "🔊 **Voice:** `🟢 ON`")
    else: speak_off_groups.add(cid); await safe_reply(m, "🔇 **Voice:** `🔴 OFF`")
    mark_screens_dirty()

@app.on_message((filters.group | filters.channel) & filters.command("voice", prefixes=PFX))
async def cmd_voice(_, m):
    if not is_owner_msg(m): return
    cid, arg = m.chat.id, (m.command[1].strip() if len(m.command) > 1 else "")
    nxt = arg if arg in ("1", "2") else ("2" if group_voices.get(cid, "1") == "1" else "1")
    group_voices[cid] = nxt; mark_screens_dirty()
    await safe_reply(m, f"🎙️ **Voice:** `{nxt}. {VOICES[nxt][0]}`")

@app.on_message((filters.group | filters.channel) & filters.command("say", prefixes=PFX))
async def cmd_say(_, m):
    if not is_owner_msg(m): return
    parts = (m.text or m.caption or "").strip().split(None, 1)
    if len(parts) >= 2: enqueue(m.chat.id, "direct_speak", m, "Say", parts[1], prio=0, is_owner=True)

@app.on_message((filters.group | filters.channel) & filters.command("reset", prefixes=PFX))
async def cmd_reset(_, m):
    if not is_owner_msg(m): return
    cid = m.chat.id; welcome_in_progress[cid] = False; welcome_pending[cid].clear()
    wt = welcome_sched_tasks.pop(cid, None)
    if wt and not wt.done(): wt.cancel()
    drain_queue(prep_queues.get(cid)); drain_queue(play_queues.get(cid))
    await safe_reply(m, "🛡️ **Queue Cleared.**")

@app.on_message((filters.group | filters.channel) & filters.command("dev", prefixes=PFX))
async def cmd_dev(_, m):
    if is_owner_msg(m): await safe_reply(m, f"👑 **Boss:** {DEVELOPER_NAME} (`{OWNER_ID}`)")

@app.on_message((filters.group | filters.channel) & filters.command("help", prefixes=PFX))
async def cmd_help(_, m):
    if is_owner_msg(m): await safe_reply(m, "⚙️ **Commands:** `/joinvc` · `/leavevc` · `/say <text>` · `/play` · `/skip` · `/stopmusic` · `/synthscreen` · `/rgbscreen` · `/screenshare [rgb] [720]` · `/stopscreen` · `/vplay` · `/stopv` · `/tts auto|gemini|eleven` · `/voice 1|2` · `/resetwelcome` · `/speak` · `/dm` · `/resetdm` · `/status` · `/reset` · `/dev`")

@app.on_message((filters.group | filters.channel) & filters.command("status", prefixes=PFX))
async def cmd_status(_, m):
    if not is_owner_msg(m): return
    await ensure_ready(); cid = m.chat.id
    lines = [
        f"❖ **VC:** `{'🟢 Active' if cid in vc_active else '🔴 Off'}` | **Members:** `{len(known_vc_members[cid])}` | **Saved:** `{len(welcomed_db.get(str(cid), {}))}`",
        f"❖ **Screen:** `{scr_label(cid) if screen_sharing[cid] else '🔴 Off'}` | **TTS:** `{tts_mode}` · **11Labs:** `{'🟢' if key('ELEVENLABS_API_KEY') else '🔴'}` · **Gemini:** `{len(valid_gem_keys())} keys`",
        f"👑 **Boss:** `{OWNER_ID}` | 🎙️ **Voice:** `{VOICES[group_voices.get(cid, '1')][0]}`",
    ]
    await safe_reply(m, "\n".join(lines))

def handle_termux_input(txt: str):
    global dm_enabled, tts_mode
    low = txt.lower().strip()
    if low in ("/dm off", "dm off"): dm_enabled = False; log("💠", "DM Links: OFF", "y"); return
    if low in ("/dm on", "dm on"): dm_enabled = True; log("💠", "DM Links: ON", "g"); return
    if low in ("/tts gemini", "tts gemini"): tts_mode = "gemini"; mark_screens_dirty(); log("🎙️", "TTS: Gemini First", "y"); return
    if low in ("/tts eleven", "tts eleven"): tts_mode = "eleven"; mark_screens_dirty(); log("🎙️", "TTS: ElevenLabs Only", "g"); return
    if low in ("/tts auto", "tts auto"): tts_mode = "auto"; mark_screens_dirty(); log("🎙️", "TTS: Auto (ElevenLabs + Gemini)", "g"); return
    if low in ("/resetdm", "resetdm"): dm_cooldowns.clear(); live_dm_feed.clear(); mark_screens_dirty(); log("🛡️", "DM Cleared.", "g"); return
    if not vc_active: log("◈", "No active VC! Run /joinvc first.", "y"); return
    cid = last_vc_chat_id if last_vc_chat_id in vc_active else next(iter(vc_active))
    _w = low.split()
    if _w and _w[0].lstrip("/!") in SCREEN_CMDS:
        _th, _rs = parse_screen_cmd(_w[0], _w[1:]); asyncio.create_task(run_screenshare(cid, None, _th, _rs)); return
    if low in ("/stopscreen", "/stopshare", "stopscreen"):
        if cid in screen_stop_ev: screen_stop_ev[cid].set()
        if cid in screen_resume_ev: screen_resume_ev[cid].set()
        screen_sharing[cid] = False
        log("🖥️", "Screen Share Stopped.", "y"); return
    log("🎙️ Direct Speak", f"{txt}", "c")
    enqueue(cid, "direct_speak", None, "Termux", txt, prio=0, is_owner=True)

def console_input_loop(loop):
    while True:
        try:
            line = sys.stdin.readline()
            if line == "": break
            txt = line.strip()
            if txt: loop.call_soon_threadsafe(handle_termux_input, txt)
        except Exception: break

if __name__ == "__main__":
    log("🚀", f"JOD LIVE Bot Starting (Owner: {OWNER_ID})", "g")
    call_py.start()
    main_loop = getattr(app, "loop", None) or asyncio.get_event_loop()
    asyncio.run_coroutine_threadsafe(ensure_ready(), main_loop)
    threading.Thread(target=console_input_loop, args=(main_loop,), daemon=True).start()
    log("✦", "Ready!", "g")
    idle()
EOF
python vc_bot.py

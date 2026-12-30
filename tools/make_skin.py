"""Duskz skin: an etched blue-black circuit board lying on dark wood; bare copper line work, a fan of touch strips
falling left to right, engraved discs, pale square keys and small black knobs. All drawn here.
    python tools/make_skin.py [build/params.json] [skins]
Writes skins/ (TUI.json, Q-Links.json, PNGs), docs/skin-preview/ and build/tile_art.png. Needs Pillow and NumPy."""
import json
import math
import os
import re
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

here = Path(__file__).resolve().parent
root = here.parent
sdk = Path(os.getenv("MPC_SDK", here.parents[2]))
sys.path.insert(0, str(sdk / "tools"))
sys.path.insert(0, str(here))
from gen_ui import Obj, obj, entry, component_definition as comp, action, button_data, knob_filmstrip_data, \
    overlay_component, knob_overlay_data, menu_overlay_data, dump_json
import gc_mark

W, H, FRAMES, SWEEP = 1280, 628, 101, 270
params_path = Path(sys.argv[1] if len(sys.argv) > 1 else root / "build/params.json")
out = Path(sys.argv[2] if len(sys.argv) > 2 else root / "skins")
preview = root / "docs/skin-preview"
out.mkdir(parents=True, exist_ok=True)
preview.mkdir(parents=True, exist_ok=True)
P = json.loads(params_path.read_text(encoding="utf8"))["params"]
ID = {p["name"]: p["index"] for p in P}
INK, DIM, VALUE = (236, 240, 244), (168, 182, 198), (232, 196, 140)
COPPER, COPPER_HI, BOARD = (196, 164, 118), (236, 212, 166), (10, 22, 38)
LIT = (216, 120, 255)


def font(size, weight="Bold"):
    weight = "Regular" if weight == "SemiBold" else weight
    return ImageFont.truetype(str(here / "fonts" / ("TitilliumWeb-%s.ttf" % weight)), int(size))


def handle(i):
    return "Parameter %d" % i


def rect(*v):
    return " ".join(str(int(round(x))) for x in v)


def argb(c):
    return "ff%02x%02x%02x" % tuple(c[:3])


assets, defs, tabs, links, touch = {}, {}, [], [], []
defs["knob overlay"] = overlay_component("KnobOverlay", knob_overlay_data(False), "ff081628")
defs["bipolar overlay"] = overlay_component("KnobOverlay", knob_overlay_data(True), "ff081628")
defs["menu overlay"] = overlay_component("MenuOverlay", menu_overlay_data(), "ff081628")


def asset(name, make):
    if name not in assets:
        assets[name] = make()
    return name


def norm(i):
    return float(P[i]["default"])


# ---- artwork -----------------------------------------------------------------------------------------------------------
S = 3                                             # supersampling for the line work


def noise(rng, h, w, sy, sx):
    """smooth noise stretched sx/sy times"""
    a = rng.random((max(2, h // sy + 2), max(2, w // sx + 2)))
    return np.asarray(Image.fromarray((a * 255).astype(np.uint8)).resize((w, h), Image.BICUBIC), float) / 255.0 - 0.5


def wood():
    """dark, scratched table wood, grain running across"""
    rng = np.random.default_rng(11)
    g = noise(rng, H, W, 3, 180) * 46 + noise(rng, H, W, 14, 300) * 40 + noise(rng, H, W, 1, 26) * 22 + noise(rng, H, W, 80, 90) * 24
    a = np.array((92, 49, 33))[None, None, :] + g[:, :, None] * np.array((1.0, 0.66, 0.5))
    im = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8)).convert("RGBA")
    d = ImageDraw.Draw(im)
    for _ in range(420):
        x, y = rng.uniform(0, W), rng.uniform(0, H)
        d.line((x, y, x + rng.uniform(-26, 26), y + rng.uniform(-3, 3)), fill=(170, 122, 96, int(rng.uniform(40, 120))), width=1)
    return im


def mask_poly(pts):
    m = Image.new("L", (W * S, H * S))
    ImageDraw.Draw(m).polygon([(x * S, y * S) for x, y in pts], fill=255)
    return m.resize((W, H), Image.LANCZOS)


def laminate(seed):
    """the blue-black solder mask: fine grain, light falling from the upper left"""
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:H, 0:W]
    light = 7.0 - 11.0 * (xx / W * 0.5 + yy / H * 0.7)
    a = np.array(BOARD)[None, None, :] + (rng.normal(0, 1.5, (H, W)) + light)[:, :, None] * np.array((0.6, 0.9, 1.1))
    return Image.fromarray(np.clip(a, 0, 255).astype(np.uint8)).convert("RGBA")


def lay_board(im, pts, seed, edge=(150, 160, 160)):
    """one board on top of what is there: shadow, laminate, pale cut edge"""
    m = mask_poly(pts)
    sh = Image.new("L", (W, H))
    sh.paste(m, (5, 9))
    sh = sh.filter(ImageFilter.GaussianBlur(8))
    shadow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    shadow.putalpha(sh.point(lambda v: v * 190 // 255))
    im.alpha_composite(shadow)
    im.paste(laminate(seed), (0, 0), m)
    lay = Image.new("RGBA", (W * S, H * S))
    d = ImageDraw.Draw(lay)
    p = [(x * S, y * S) for x, y in pts]
    d.line(p + [p[0], p[1]], fill=edge + (230,), width=int(2.2 * S), joint="curve")
    im.alpha_composite(lay.resize((W, H), Image.LANCZOS))


def edge_y(e, x):
    """y of the upper board's lower edge at x; e = polyline, left to right"""
    for (x0, y0), (x1, y1) in zip(e, e[1:]):
        if x0 <= x <= x1:
            return y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    return e[-1][1]


class Ink:
    """supersampled layer for copper and white line work"""

    def __init__(self, w=W, h=H):
        self.im = Image.new("RGBA", (w * S, h * S))
        self.d = ImageDraw.Draw(self.im)

    def poly(self, pts, fill):
        self.d.polygon([(x * S, y * S) for x, y in pts], fill=fill)

    def line(self, pts, fill, width):
        p = [(x * S, y * S) for x, y in pts]
        self.d.line(p, fill=fill, width=int(width * S), joint="curve")

    def circle(self, x, y, r, fill=None, outline=None, width=1):
        self.d.ellipse(((x - r) * S, (y - r) * S, (x + r) * S, (y + r) * S), fill=fill, outline=outline, width=int(width * S))

    def done(self):
        return self.im.resize((self.im.width // S, self.im.height // S), Image.LANCZOS)


def copper_at(t):
    """bare copper with a slow sheen along the board"""
    k = 0.5 + 0.5 * math.sin(t * 7.0 + 0.6)
    return tuple(int(a + (b - a) * k * 0.7) for a, b in zip(COPPER, COPPER_HI)) + (255,)


def curve(pts, n=16):
    """Catmull-Rom through the points"""
    p = [pts[0]] + list(pts) + [pts[-1]]
    out_ = []
    for i in range(1, len(p) - 2):
        for k in range(n):
            t = k / n
            out_.append(tuple(0.5 * (2 * p[i][j] + (p[i + 1][j] - p[i - 1][j]) * t
                                     + (2 * p[i - 1][j] - 5 * p[i][j] + 4 * p[i + 1][j] - p[i + 2][j]) * t * t
                                     + (3 * p[i][j] - p[i - 1][j] - 3 * p[i + 1][j] + p[i + 2][j]) * t ** 3) for j in (0, 1)))
    out_.append(pts[-1])
    return out_


STRIPS = 8


def strips(edge, x0, x1, b0, b1):
    """the eight touch contacts: (tap rectangle, the copper bars inside it), falling left to right"""
    rng = np.random.default_rng(5)
    pitch = (x1 - x0) / STRIPS
    cuts = [int(round(x0 + k * pitch)) for k in range(STRIPS + 1)]
    result = []
    for k in range(STRIPS):
        xa, xb = cuts[k], cuts[k + 1]
        foot = b0 + (b1 - b0) * k / (STRIPS - 1)
        y = int(edge_y(edge, (xa + xb) / 2)) + 6
        bars = []
        for n in range(4):
            x = xa + 6 + n * (pitch - 17) / 3
            slope = (edge_y(edge, x + 5) - edge_y(edge, x)) / 5.0
            top, end = edge_y(edge, x) + 15, foot - 4 - float(rng.uniform(0, 12))
            if end - top > 10:
                bars.append([(x, top), (x + 5, top + slope * 5), (x + 5, end), (x, end)])
        result.append(((xa, y, xb - xa, int(foot) - y), bars))
    return result


def fan(ink, edge, x0, x1, b0, b1):
    for k, (_, bars) in enumerate(strips(edge, x0, x1, b0, b1)):
        for pts in bars:
            ink.poly(pts, copper_at(k / STRIPS))


def strip_lit(box, bars):
    """a held contact: its bars in violet light"""
    x, y, w, h = box
    ink = Ink()
    for pts in bars:
        ink.poly(pts, (250, 214, 255, 255))
    lit = ink.done().crop((x, y, x + w, y + h))
    glow = Image.new("RGBA", lit.size, (176, 56, 236, 0))
    glow.putalpha(lit.getchannel("A").filter(ImageFilter.MaxFilter(7)).filter(ImageFilter.GaussianBlur(4)))
    glow.alpha_composite(lit)
    return glow


def shard(ink, x, y, w, h, lean, col=None):
    ink.poly([(x, y), (x + w, y), (x + w + lean, y + h), (x + lean, y + h)], col or copper_at(x / W))


def screw(ink, x, y, r=8):
    ink.circle(x, y, r + 3, fill=(150, 160, 162, 255))
    ink.circle(x, y, r + 1.6, fill=(4, 6, 9, 255))
    ink.circle(x, y, r - 0.5, fill=(26, 29, 34, 255))
    ink.circle(x - 1.5, y - 1.8, r * 0.45, fill=(52, 57, 66, 255))
    ink.line([(x - r * 0.55, y + r * 0.3), (x + r * 0.55, y - r * 0.3)], (3, 4, 6, 255), 2.2)
    ink.line([(x - r * 0.3, y - r * 0.55), (x + r * 0.3, y + r * 0.55)], (3, 4, 6, 255), 2.2)


BX0, BY0, BX1, BY1 = 36, 22, 1244, 606
BOTTOM = 602


def chassis(edge_pts, fan_to, b0, b1, comb=True):
    """wood, lower board, upper board cut on the diagonal, the fan, shards and screws"""
    im = wood()
    lay_board(im, [(BX0 - 14, 110), (700, 110), (700, BY1), (BX0 - 14, BY1)], 3, (120, 128, 128))
    ink = Ink()
    fan(ink, edge_pts, 54, fan_to, b0, b1)
    im.alpha_composite(ink.done())
    up = [(BX0, BY0), (BX1, BY0), (BX1, BOTTOM)] + list(reversed(edge_pts))
    lay_board(im, up, 7)
    ink = Ink()
    for x, w, h, lean in ((76, 26, 10, 8), (456, 34, 8, 6), (512, 14, 12, -6),
                          (900, 30, 9, 7), (1088, 8, 20, 8), (1150, 40, 8, 9)):
        shard(ink, x, BY0 + 2, w, h, lean)
    # copper chips riding on the diagonal cut
    rng = np.random.default_rng(9)
    for x in (60, 108, 124, 236, 318, 332, 430):
        if x < fan_to - 20:
            y = edge_y(edge_pts, x)
            slope = (edge_y(edge_pts, x + 12) - y) / 12.0
            up_, ln = float(rng.uniform(9, 24)), float(rng.uniform(5, 14))
            ink.poly([(x, y - up_), (x + ln, y - up_ + slope * ln), (x + ln, y + slope * ln - 4), (x, y - 4)], copper_at(x / W))
    for x, y in ((BX0 + 15, BY0 + 15), (BX1 - 13, BY0 + 14), (BX1 - 13, BOTTOM - 14), (BX0 + 2, BY1 - 14)):
        screw(ink, x, y, 7)
    im.alpha_composite(ink.done())
    return im


def comb_and_traces(pg, edge_pts, x, y_top, teal=True):
    """the little teal comb at the foot of the diagonal and the copper traces rising from it"""
    ink = Ink()
    for k in range(10):
        xx = x + k * 8.6
        top = y_top + (0, 6, 30, 44, 40, 66, 60, 86, 100, 92)[k]
        bot = edge_y(edge_pts, xx) - 12
        if bot - top > 8:
            ink.line([(xx, top), (xx, bot)], (96, 170, 180, 255), 3.6)
    for k in range(3):
        xa = x + 98 + k * 10
        yb = edge_y(edge_pts, xa) - 16
        ya = yb - 150 - 34 * k
        ink.line([(xa, yb), (xa, ya + 40)], copper_at(0.2 + 0.2 * k), 4.6)
        ink.line(curve([(xa, ya + 40), (xa - 4, ya + 4), (xa - 22 - 2 * k, ya - 36), (xa - 20 - k, ya - 70)]), copper_at(0.3), 2.2)
    xa = x + 96
    yb = edge_y(edge_pts, xa + 14) - 6
    ink.poly([(xa - 8, yb), (xa + 8, yb - 24), (xa + 26, yb - 22), (xa + 38, yb - 6)], copper_at(0.5))
    ink.circle(x + 40, edge_y(edge_pts, x + 40) - 8, 5.5, fill=(2, 4, 8, 255), outline=(170, 178, 180, 255), width=2)
    pg.bg.alpha_composite(ink.done())


# ---- knob, keys, pads ---------------------------------------------------------------------------------------------------
KNOB = 72


def knob_strip(size):
    """a small black rubber knob with a white pointer on a white collar arc, as printed on the board"""
    s = 4
    n = size * s
    base = Image.new("RGBA", (n, n))
    d = ImageDraw.Draw(base)
    d.arc((2 * s, 2 * s, n - 2 * s, n - 2 * s), 128, 52, fill=(214, 222, 230, 255), width=int(2.4 * s))
    sh = Image.new("L", (n, n))
    ImageDraw.Draw(sh).ellipse((n * 0.17, n * 0.21, n * 0.91, n * 0.95), fill=200)
    shadow = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    shadow.putalpha(sh.filter(ImageFilter.GaussianBlur(3 * s)))
    base.alpha_composite(shadow)
    d = ImageDraw.Draw(base)
    r = n * 0.375
    c = n / 2
    d.ellipse((c - r, c - r, c + r, c + r), fill=(5, 6, 8, 255), outline=(66, 72, 84, 255), width=int(1.3 * s))
    for k in range(40):
        a = k * math.pi / 20
        d.line((c + math.sin(a) * r * 0.82, c - math.cos(a) * r * 0.82, c + math.sin(a) * r * 0.97, c - math.cos(a) * r * 0.97),
               fill=(34, 37, 44, 255), width=int(1.6 * s))
    r2 = r * 0.76
    d.ellipse((c - r2, c - r2, c + r2, c + r2), fill=(22, 25, 31, 255))
    gl = Image.new("RGBA", (n, n))
    ImageDraw.Draw(gl).ellipse((c - r2 * 0.75, c - r2 * 0.85, c + r2 * 0.25, c - r2 * 0.05), fill=(150, 164, 190, 80))
    base.alpha_composite(gl.filter(ImageFilter.GaussianBlur(3 * s)))
    strip = Image.new("RGBA", (size, size * FRAMES))
    for f in range(FRAMES):
        a = math.radians(-SWEEP / 2 + SWEEP * f / (FRAMES - 1))
        fr = base.copy()
        ImageDraw.Draw(fr).line((c + math.sin(a) * r * 0.12, c - math.cos(a) * r * 0.12,
                                 c + math.sin(a) * r * 0.98, c - math.cos(a) * r * 0.98), fill=(250, 250, 250, 255), width=int(size * 0.075 * s))
        strip.paste(fr.resize((size, size), Image.LANCZOS), (0, f * size))
    return strip


assets["knob.png"] = knob_strip(KNOB)


def key_image(w, h, text, on, cap=84):
    """a pale square keycap on the board, its lamp at the side, white capitals under it"""
    s = 3
    im = Image.new("RGBA", (w * s, h * s))
    cx, top = w * s / 2, 8 * s
    k = cap * s
    x0 = cx - k / 2
    halo = Image.new("RGBA", im.size)
    hd = ImageDraw.Draw(halo)
    hd.rounded_rectangle((x0 + 4 * s, top + 8 * s, x0 + k + 5 * s, top + k + 7 * s), 8 * s, fill=(0, 0, 0, 210))
    halo = halo.filter(ImageFilter.GaussianBlur(4 * s))
    im.alpha_composite(halo)
    if on:
        glow = Image.new("RGBA", im.size)
        ImageDraw.Draw(glow).rounded_rectangle((x0 - 5 * s, top - 5 * s, x0 + k + 5 * s, top + k + 5 * s), 13 * s, fill=(90, 196, 255, 230))
        im.alpha_composite(glow.filter(ImageFilter.GaussianBlur(5 * s)))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((x0, top, x0 + k, top + k), 8 * s, fill=(132, 190, 232, 255) if on else (158, 164, 168, 255),
                        outline=(3, 5, 9, 255), width=2 * s)
    face = (214, 240, 255) if on else (232, 232, 224)
    d.rounded_rectangle((x0 + 9 * s, top + 6 * s, x0 + k - 9 * s, top + k - 14 * s), 9 * s, fill=face + (255,))
    d.line((x0 + 14 * s, top + 8 * s, x0 + k - 14 * s, top + 8 * s), fill=(255, 255, 255, 255), width=2 * s)
    lx = x0 - 17 * s
    if lx > 6 * s:
        ly = top + 18 * s
        if on:
            g = Image.new("RGBA", im.size)
            ImageDraw.Draw(g).ellipse((lx - 13 * s, ly - 13 * s, lx + 13 * s, ly + 13 * s), fill=(70, 180, 255, 220))
            im.alpha_composite(g.filter(ImageFilter.GaussianBlur(5 * s)))
            d = ImageDraw.Draw(im)
        d.ellipse((lx - 7 * s, ly - 7 * s, lx + 7 * s, ly + 7 * s), fill=(170, 232, 255, 255) if on else (44, 70, 84, 255),
                  outline=(150, 160, 170, 255), width=s)
    d.text((cx, top + k + 18 * s), text, font=font(22 * s), fill=(190, 232, 255) if on else INK, anchor="mm")
    return im.resize((w, h), Image.LANCZOS)


def pad_image(w, h, name, on):
    """an engraved touch disc: copper bars inside a thin ring, its name on a plate across it; lit violet when on"""
    s = 3
    im = Image.new("RGBA", (w * s, h * s))
    cx, cy, r = w * s / 2, h * s / 2, (h / 2 - 3) * s
    bars = Image.new("L", im.size)
    bd = ImageDraw.Draw(bars)
    x, k = cx - r + 9 * s, 0
    while x < cx + r - 7 * s:
        hh = math.sqrt(max(0.0, (r - 5 * s) ** 2 - (x - cx) ** 2))
        bd.line((x, cy - hh, x, cy + hh), fill=255, width=int((3.8 if on else 2.3) * s))
        x += 7.4 * s
    if on:
        g = Image.new("RGBA", im.size)
        gd = ImageDraw.Draw(g)
        gd.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(176, 56, 236, 200))
        im.alpha_composite(g.filter(ImageFilter.GaussianBlur(3 * s)))
        im.paste(Image.new("RGBA", im.size, (250, 214, 255, 255)), (0, 0), bars)
    else:
        ImageDraw.Draw(im).ellipse((cx - r, cy - r, cx + r, cy + r), fill=(5, 12, 22, 255))
        sheen = np.linspace(0, 1, h * s)[:, None, None]
        col = np.array(COPPER_HI) * (1 - sheen) + np.array(COPPER) * sheen * 0.92
        rgb = Image.fromarray(np.repeat(col, w * s, 1).astype(np.uint8)).convert("RGBA")
        im.paste(rgb, (0, 0), bars)
    d = ImageDraw.Draw(im)
    d.ellipse((cx - r, cy - r, cx + r, cy + r), outline=((255, 236, 255, 255) if on else COPPER + (255,)), width=int((3.5 if on else 1.6) * s))
    for dy in (-r, r):
        d.ellipse((cx - 4 * s, cy + dy - 4 * s, cx + 4 * s, cy + dy + 4 * s), fill=(240, 232, 220, 255))
    pw = font(26 * s, "Black").getlength(name) / 2 + 12 * s
    d.rounded_rectangle((cx - pw, cy - 20 * s, cx + pw, cy + 20 * s), 6 * s, fill=(255, 244, 255, 255) if on else (6, 14, 26, 255),
                        outline=(236, 240, 244, 255), width=int(1.4 * s))
    d.text((cx, cy - s), name, font=font(26 * s, "Black"), fill=(40, 6, 60) if on else INK, anchor="mm")
    return im.resize((w, h), Image.LANCZOS)


# ---- page building -----------------------------------------------------------------------------------------------------
# four Q-Link slots on the right of the board; four cells each
SLOT_X = (552, 722, 892, 1062)
SW = 156
TOP, PITCH, CH = 66, 132, 132


class Page:
    def __init__(self, name, edge_pts, fan_to, b0, b1):
        self.name = name
        self.edge = edge_pts
        self.strip_area = (edge_pts, 54, fan_to, b0, b1)
        self.bg = chassis(edge_pts, fan_to, b0, b1)
        self.fg = Image.new("RGBA", (W, H))
        self.kids, self.groups, self.boxes, self.slots = [], [], [], {}

    def text(self, x, y, s, size, col=INK, anchor="mm", weight="SemiBold"):
        ImageDraw.Draw(self.bg).text((x, y), s, font=font(size, weight), fill=col, anchor=anchor)

    def slot(self, s, title, n=4, squiggle=True):
        """engraved hairline frame and title for one Q-Link column, a white signal line snaking between its knobs"""
        x = SLOT_X[s]
        y1 = TOP + PITCH * (n - 1) + CH
        ink = Ink()
        tw = font(22, "Bold").getlength(title)
        a, b = x + SW / 2 - tw / 2 - 10, x + SW / 2 + tw / 2 + 10
        col = (112, 130, 148, 255)
        r = 14
        ink.line([(a, 48), (x + r, 48), (x, 48 + r), (x, y1 - r + 2), (x + r, y1 + 2), (x + SW - r, y1 + 2), (x + SW, y1 - r + 2),
                  (x + SW, 48 + r), (x + SW - r, 48), (b, 48)], col, 1.4)
        ink.circle(a, 48, 2.6, fill=(226, 232, 238, 255))
        ink.circle(b, 48, 2.6, fill=(226, 232, 238, 255))
        self.bg.alpha_composite(ink.done())
        self.text(x + SW / 2, 47, title, 22, INK, "mm")
        self.squiggle = squiggle

    def wave(self, s, col):
        """the white line that ties a column's knobs together, alternately left and right of them"""
        x = SLOT_X[s] + SW / 2
        ink = Ink()
        for r in range(len(col) - 1):
            y = TOP + r * PITCH + 36
            sgn = -1 if r % 2 == 0 else 1
            pts = curve([(x + sgn * 38, y + 5), (x + sgn * 60, y + 26), (x + sgn * 50, y + 70), (x + sgn * 67, y + 105), (x + sgn * 38, y + PITCH - 5)], 12)
            ink.line(pts, (218, 226, 234, 255), 2.0)
        lay = ink.done()
        # the wire stops short of the words: clear it round every label and the widest value it can show
        cut = ImageDraw.Draw(lay)
        for r, (pname, label) in enumerate(col):
            i, y = ID[pname], TOP + r * PITCH
            wide = max(list(P[i]["choices"] or []) + [shown(i), "100 %", "888 ms"], key=font(22.4).getlength)
            for half, mid in ((font(22, "Regular").getlength(label) / 2, y + 84), (font(22.4).getlength(wide) / 2, y + CH - 17)):
                cut.rectangle((x - half - 12, mid - 18, x + half + 12, mid + 18), fill=(0, 0, 0, 0))
        self.bg.alpha_composite(lay)

    def place(self, name, key, i, x, y, w, h, accepts="Yes", invalid="Hide"):
        self.kids.append(entry(name, key, obj(("version", 1), ("handleName", "Data")), rect(x, y, w, h), accepts, invalid, "Always",
                               remap=[("Data", handle(i))]))

    def knob(self, pname, label, x, y, w=SW, h=CH):
        i = ID[pname]
        menu = P[i]["kind"] == "choice"
        over = "menu overlay" if menu else ("bipolar overlay" if pname in ("Index", "Speed", "Travel") else "knob overlay")
        key = "knob %d %d %s" % (w, h, over)
        if key not in defs:
            acts = [action("Mouse Down", "Q-Link", "Data", ""), action("Double Click", "Show Overlay", "Data", over),
                    action("Enter Pressed", "Show Overlay", "Data", over)]
            defs[key] = comp(acts, [
                entry("focus", "Focus", obj(("version", 1), ("backgroundColour", "12ffffff"), ("outlineColour", "ffecd4a6"),
                      ("backgroundInset", 1.), ("outlineThickness", 2.)), rect(4, 0, w - 8, h), "No", "Show", "WhenFocussed"),
                entry("knob", "Knob", knob_filmstrip_data("knob.png", FRAMES), rect((w - KNOB) // 2, 0, KNOB, KNOB), "No", "Show", "Always"),
                entry("value", "Label", obj(("version", 1), ("textStyle", obj(("version", 1), ("font", obj(("version", 1), ("name", "Titillium Web"),
                      ("style", "SemiBold"), ("height", 34.0))), ("colour", argb(VALUE)), ("justification", "horizontallyCentred verticallyCentred"),
                      ("case", "Original"))), ("type", "Value"), ("handleName", "Data")), rect(0, h - 34, w, 34), "No", "Show", "Always")], "00000000")
        self.place(P[i]["name"], key, i, x, y, w, h)
        touch.append((self.name, pname, x, y, w, h))
        self.text(x + w / 2, y + 84, label, 22)
        fr = assets["knob.png"].crop((0, int(round(norm(i) * 100)) * KNOB, KNOB, (int(round(norm(i) * 100)) + 1) * KNOB))
        self.fg.alpha_composite(fr, (x + (w - KNOB) // 2, y))
        ImageDraw.Draw(self.fg).text((x + w / 2, y + h - 17), shown(i), font=font(22.4), fill=VALUE, anchor="mm")

    def dial_ring(self, x, y, count):
        """the ring of copper dashes printed round a stepped knob"""
        ink = Ink()
        cx, cy = x + SW / 2, y + KNOB / 2
        for k in range(count):
            a = math.radians(-135 + 270 * k / (count - 1))
            if abs(a) < 0.6:             # open at the top, clear of the value above
                continue
            ink.line([(cx + math.sin(a) * 39, cy - math.cos(a) * 39), (cx + math.sin(a) * 45, cy - math.cos(a) * 45)], copper_at(k / count), 4.4)
        self.bg.alpha_composite(ink.done())

    def column(self, s, title, col, wave=True):
        """A Q-Link column of up to four knobs: [(param, label), ...]."""
        x = SLOT_X[s]
        self.slot(s, title, len(col))
        if wave:
            self.wave(s, col)
        ids = []
        for r, (pname, label) in enumerate(col):
            self.knob(pname, label, x, TOP + r * PITCH)
            ids.append(ID[pname])
        self.groups.append(ids)
        self.boxes.append(rect(x - 3, TOP - 3, SW + 6, PITCH * (len(col) - 1) + CH + 4))

    def toggle(self, pname, stem, text, x, y, w, h, make):
        i = ID[pname]
        off = asset("%s_off.png" % stem, lambda: make(w, h, text, False))
        on = asset("%s_on.png" % stem, lambda: make(w, h, text, True))
        self.kids.append(entry(pname, "Button", button_data(on, off, 1, 1), rect(x, y, w, h), "Yes", "Hide", "Always",
                               remap=[("Data", handle(i))]))
        touch.append((self.name, pname, x, y, w, h))
        self.fg.alpha_composite(assets[on if norm(i) >= 0.5 else off], (x, y))

    def toggles(self, s, title, items, make, first=()):
        """a Q-Link column of knobs (first) and then latching keys or pads"""
        x = SLOT_X[s]
        self.slot(s, title, len(items) + len(first))
        ids, r = [], 0
        for pname, label in first:
            self.knob(pname, label, x, TOP + r * PITCH)
            ids.append(ID[pname])
            r += 1
        for pname, text in items:
            stem = ("pad_" if make is pad_image else "k_") + re.sub(r"\W+", "_", pname)
            self.toggle(pname, stem, text, x + 6, TOP + r * PITCH, SW - 12, CH, make)
            ids.append(ID[pname])
            r += 1
        self.groups.append(ids)
        self.boxes.append(rect(x - 3, TOP - 3, SW + 6, PITCH * (r - 1) + CH + 4))

    def value_text(self, pname, x, y, w, h, size):
        key = "text %d %d %d" % (w, h, size)
        if key not in defs:
            defs[key] = comp([], [entry("value", "Label", obj(("version", 1), ("textStyle", obj(("version", 1), ("font", obj(("version", 1),
                        ("name", "Titillium Web"), ("style", "SemiBold"), ("height", float(size)))), ("colour", argb(VALUE)),
                        ("justification", "horizontallyCentred verticallyCentred"), ("case", "Original"))), ("type", "Value"),
                        ("handleName", "Data")), rect(0, 0, w, h), "No", "Show", "Always")], "00000000", ignore_mouse=True)
        self.place(pname + " text", key, ID[pname], x, y, w, h, "No", "Show")
        ImageDraw.Draw(self.fg).text((x + w / 2, y + h / 2), shown(ID[pname]), font=font(size / 1.52), fill=VALUE, anchor="mm")

    def splice(self, x, y, w):
        """a small dark window: which splice the looper is on"""
        ink = Ink()
        ink.line([(x, y + 8), (x + 8, y), (x + w - 8, y), (x + w, y + 8), (x + w, y + 70), (x + w - 8, y + 78), (x + 8, y + 78),
                  (x, y + 70), (x, y + 8)], (112, 130, 148, 255), 1.4)
        self.bg.alpha_composite(ink.done())
        self.text(x + 14, y + 18, "SPLICE", 20, DIM, "lm")
        self.value_text("Loop", x + 6, y + 32, w - 12, 42, 36)

    def title(self, sub):
        """the name in white at the lower left, under the strips, and the mark where a maker's badge sits"""
        for text, size, y in (("DUSKZ", 48, 547), (sub, 22, 581)):
            f = font(size, "Regular")
            t = Image.new("RGBA", (int(f.getlength(text)) + 24, 64))
            ImageDraw.Draw(t).text((2, 32), text, font=f, fill=INK, anchor="lm")
            t = t.transform(t.size, Image.AFFINE, (1, 0.2, -6, 0, 1, 0), Image.BICUBIC)
            self.bg.alpha_composite(t, (56, y - 32))
        gc_mark.stamp(self.bg, 394, 34, 108, (232, 240, 248, 255))

    def finish(self, fn, sub):
        num = len(tabs)
        for k, (box, bars) in enumerate(strips(*self.strip_area)):
            x, y, w, h = box
            stem = "strip_%d_%d_%d" % (self.strip_area[2], k, w)
            self.toggle("Strip %d" % (k + 1), stem, "", x, y, w, h,
                        lambda w, h, t, on: strip_lit(box, bars) if on else Image.new("RGBA", (w, h)))
        file = "page_%d.png" % num
        assets[file] = self.bg.convert("RGB")
        tabs.append(obj(("version", 1), ("tabName", self.name), ("fnKeyIndex", fn), ("fnKeySubIndex", sub),
                        ("componentDefinition", comp([], self.kids, "ff081628", bg_image=file)), ("qlinkBoundsData", self.boxes)))
        q = {13 + c - 4 * r: v for c, col in enumerate(self.groups) for r, v in enumerate(col)}
        qm = Obj(("Q-Link %d" % n, q.get(n, -1)) for n in range(1, 17))
        links.append((obj(("Tab", fn + 1), ("SubTab", sub + 1), ("Bank Direction", "Column"), ("Q-Links", qm)), qm))
        im = self.bg.copy()
        im.alpha_composite(self.fg)
        im.convert("RGB").save(preview / ("%02d-%s.png" % (num + 1, self.name)))
        d = ImageDraw.Draw(im)
        for b in self.boxes:
            x, y, w, h = map(int, b.split())
            d.rounded_rectangle((x, y, x + w, y + h), 6, outline=(60, 255, 120), width=2)
        im.convert("RGB").save(preview / ("%02d-%s (Q-Link frames).png" % (num + 1, self.name)))


def shown(i):
    return P[i]["display"] or "-"


# the upper board's lower edge: a straight diagonal that rounds off into the board's foot, left of the Q-Link columns
CUT = [(BX0, 140), (430, 482), (468, 515), (502, 546), (528, 578), (546, 594), (600, BOTTOM), (BX1, BOTTOM)]


def jacks(pg, *items):
    """black plugs in the top edge, their leads running off across the wood, a tiny white legend beside each"""
    ink = Ink()
    for x, lean, name, side in items:
        ink.line(curve([(x, 30), (x + lean * 0.2, 14), (x + lean, -14)]), (8, 8, 9, 255), 11)
        ink.line([(x, 30), (x + lean * 0.14, 16)], (30, 32, 36, 255), 20)
        ink.circle(x, 39, 15, fill=(6, 7, 9, 255), outline=(92, 98, 108, 255), width=2)
        ink.circle(x - 4, 34, 5, fill=(48, 53, 62, 255))
    pg.bg.alpha_composite(ink.done())
    for x, lean, name, side in items:
        pg.text(x + 22 * side, 46, name, 20, INK, "lm" if side > 0 else "rm")


def print_art(pg, edge, fm=True, second=True):
    """the white signal lines and via dots in the upper left"""
    ink = Ink()
    white = (218, 226, 234, 255)
    ink.line(curve([(62, 134), (66, 100), (82, 82), (112, 86), (134, 108), (162, 112), (182, 94)]), white, 2.0)
    if second:
        ink.line(curve([(196, 134), (216, 154), (246, 150), (262, 132), (292, 128), (316, 144), (350, 142), (366, 122)]), white, 2.0)
    for x, y in ((62, 134), (182, 94)) + (((196, 134), (366, 122)) if second else ()):
        ink.circle(x, y, 4, outline=white, width=1.6)
    if fm:
        ink.line(curve([(512, 96), (532, 120), (500, 170), (524, 230), (516, 262)]), white, 2.0)
        ink.circle(516, 262, 4, outline=white, width=1.6)
    pg.bg.alpha_composite(ink.done())


# ---- PLAY ----------------------------------------------------------------------------------------------------------------
pg = Page("PLAY", CUT, 500, 508, 588)
comb_and_traces(pg, CUT, 318, 262)
pg.title("LOOPING VOICE")
print_art(pg, CUT)
jacks(pg, (96, -30, "OUTPUT", 1), (530, 22, "", 1))
pg.splice(200, 34, 176)
pg.toggles(0, "TOUCH", [("Swell", "SWELL"), ("Stac", "STAC"), ("Drive", "DRIVE"), ("Invert", "INVERT")], pad_image)
pg.column(1, "WAVE", [("Volume", "LEVEL"), ("Edge", "EDGE"), ("Orbit", "ORBIT"), ("Flux", "FLUX")])
pg.column(2, "SPACE", [("Echo Time", "TIME"), ("Repeat", "REPEAT"), ("Echo Mix", "ECHO MIX"), ("Space Mix", "SPACE MIX")])
pg.toggles(3, "SAMPLER", [("Record", "RECORD"), ("Overdub", "OVERDUB"), ("Loop Play", "PLAY")], key_image, first=[("Blend", "BLEND")])
pg.finish(0, 0)

# ---- VOICE ---------------------------------------------------------------------------------------------------------------
pg = Page("VOICE", CUT, 500, 508, 588)
comb_and_traces(pg, CUT, 318, 262)
pg.title("LOOPING VOICE")
print_art(pg, CUT)
jacks(pg, (96, -30, "OUTPUT", 1), (530, 22, "", 1))
pg.column(0, "WAVE", [("Edge", "EDGE"), ("Orbit", "ORBIT"), ("Flux", "FLUX"), ("Orbit Mode", "ORBIT MODE")])
pg.column(1, "SHAPE", [("Attack", "ATTACK"), ("Release", "RELEASE"), ("Cycle", "CYCLE"), ("Bend Range", "BEND")])
pg.column(2, "STAC", [("Stac Rate", "RATE"), ("Stac Sync", "SYNC"), ("Stac Blend", "BLEND"), ("Drive Amt", "DRIVE AMT")])
pg.column(3, "PLAYING", [("Drift Width", "DRIFT WIDTH"), ("Velocity", "VELOCITY"), ("Press To", "PRESS TO"), ("Wheel To", "WHEEL TO")])
pg.finish(1, 0)

# ---- SPACE ---------------------------------------------------------------------------------------------------------------
WIDE = [(BX0, 140), (600, 498), (640, 528), (672, 558), (696, 584), (714, 596), (760, BOTTOM), (BX1, BOTTOM)]
pg = Page("SPACE", WIDE, 670, 508, 588)
comb_and_traces(pg, WIDE, 500, 270)
pg.title("LOOPING VOICE")
print_art(pg, WIDE, False)
jacks(pg, (96, -30, "OUTPUT", 1), (530, 22, "", 1))
pg.column(1, "ECHO", [("Echo Time", "TIME"), ("Repeat", "REPEAT"), ("Echo Mix", "MIX"), ("Echo Sync", "SYNC")])
pg.column(2, "SPACE", [("Form", "FORM"), ("Sustain", "SUSTAIN"), ("Walls", "WALLS"), ("Space Mix", "MIX")])
pg.column(3, "OUTPUT", [("Routing", "ROUTING"), ("Width", "WIDTH"), ("Volume", "LEVEL")])
pg.finish(2, 0)

# ---- LOOP ----------------------------------------------------------------------------------------------------------------
pg = Page("LOOP", CUT, 500, 508, 588)
comb_and_traces(pg, CUT, 318, 262)
pg.title("LOOPING VOICE")
print_art(pg, CUT, False, False)
jacks(pg, (96, -30, "OUTPUT", 1), (530, 22, "", 1))
pg.splice(200, 34, 176)
# the two clears are one-shot keys: pale, under the splice window, no Q-Link
pg.toggle("Clear Splice", "c_Clear_Splice", "CLEAR SPLICE", 180, 116, 156, 112, lambda w, h, t, on: key_image(w, h, t, on, 64))
pg.toggle("Clear All", "c_Clear_All", "CLEAR ALL", 352, 116, 132, 112, lambda w, h, t, on: key_image(w, h, t, on, 64))
pg.text(196, 248, "loops are not saved", 20, DIM, "lm")
pg.column(0, "SAMPLER", [("Scroll", "SCROLL"), ("Start", "START"), ("End", "END"), ("Blend", "BLEND")])
pg.column(1, "SPEED", [("Speed", "SPEED"), ("Travel", "TRAVEL"), ("Routing", "ROUTING")])
pg.toggles(2, "RECORD", [("Record", "RECORD"), ("Overdub", "OVERDUB"), ("Loop Play", "PLAY")], key_image)
pg.dial_ring(SLOT_X[3], TOP, 12)
pg.dial_ring(SLOT_X[3], TOP + PITCH, 11)
pg.column(3, "TUNING", [("Root", "ROOT"), ("Scale", "SCALE"), ("Index", "INDEX"), ("Glide", "GLIDE")], wave=False)
pg.finish(3, 0)

# ---- checks and files --------------------------------------------------------------------------------------------------
for a in range(len(touch)):
    pa, na, ax, ay, aw, ah = touch[a]
    assert aw >= 48 and ah >= 48, ("small", touch[a])
    for b in range(a + 1, len(touch)):
        pb, nb, bx, by, bw, bh = touch[b]
        if pa == pb and ax < bx + bw and bx < ax + aw and ay < by + bh and by < ay + ah:
            sys.exit("touch areas overlap on %s: %s / %s" % (pa, na, nb))
placed = {n for _, n, *_ in touch}
missing = [p["name"] for p in P if p["name"] not in placed and p["name"] != "Loop"]
assert not missing, "not on any page: %s" % missing
for name, im in assets.items():
    im.save(out / name, optimize=True)
strings = [obj(("key", handle(p["index"])), ("value", p["choices"])) for p in P if p["kind"] == "choice" and p["choices"]]
info = obj(("version", 1), ("type", "CompleteDescription"))
tui = obj(("version", 1), ("componentDefinitions", obj(("version", 2), ("importFiles", []), ("localComponentDefinitions",
          [obj(("key", k), ("value", v)) for k, v in defs.items()]))), ("replacementStrings", strings), ("info", info), ("tabs", tabs))
q = obj(("version", 4), ("info", info), ("Screen Mode Q-Links", obj(("version", 4), ("map", [a for a, _ in links]))),
        ("Program Mode Q-Links", links[0][1]))
for fn, data in (("TUI", obj(("pageData", tui))), ("Q-Links", q)):
    (out / (fn + ".json")).write_text(dump_json(data) + "\n", encoding="utf8")

# the Sounds tile: a close cut of the board: the diagonal, the fan and three keys' worth of copper discs
BOARD, COPPER, COPPER_HI = (20, 62, 124), (255, 190, 104), (255, 226, 160)      # brighter, to stand out as a tile
art = chassis([(14, 70), (640, 440), (700, 480), (800, 500), (1266, 505)], 694, 560, 600).crop((0, 40, 1080, 480))
ink = Ink(1080, 440)
for k in range(3):
    ink.circle(790 + 0 * k, 90 + 130 * k, 58, outline=COPPER + (255,), width=3)
    for x in range(742, 842, 11):
        hh = math.sqrt(max(0, 52 ** 2 - (x - 790) ** 2))
        ink.line([(x, 90 + 130 * k - hh), (x, 90 + 130 * k + hh)], copper_at(k / 3), 4.5)
art.alpha_composite(ink.done())
for k in range(2):
    art.alpha_composite(key_image(150, 134, "", False), (900, 80 + 170 * k))
(root / "build").mkdir(exist_ok=True)
art.resize((540, 220), Image.LANCZOS).convert("RGB").save(root / "build/tile_art.png")
print("skin: %d pages, %d images" % (len(tabs), len(assets)))

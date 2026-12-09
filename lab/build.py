#!/usr/bin/env python3
"""Draws the animated SVGs behind the profile README.

    pip install fonttools brotli
    python lab/build.py

All wording lives in lab/profile.json. Every SVG in assets/ is rebuilt from
it. Each file embeds only the letters it uses from the fonts in lab/fonts, so
GitHub shows the same lettering on every computer. GitHub does not run
scripts inside README images, so every animation is CSS or SVG animation.
"""
import base64
import html
import io
import json
import math
import random
from collections import defaultdict
from pathlib import Path

from fontTools import subset
from fontTools.ttLib import TTFont

ROOT = Path(__file__).resolve().parent.parent
LAB = ROOT / "lab"
OUT = ROOT / "assets"

W = 840            # width of every full-width card
BAR = 56           # height taken by a section title bar
GAP = 20           # space between a title bar and its card

INK = "#e8eef6"
DIM = "#6b7d93"
FAINT = "#46586e"
EDGE = "#1c2b40"
COLORS = {
    "cyan": "#22d3ee", "teal": "#2dd4bf", "violet": "#a78bfa", "amber": "#fbbf24",
    "rose": "#fb7185", "blue": "#7c9cff", "lime": "#a3e635", "slate": "#8794a8",
}

FONT_FILES = {
    ("display", 700): "SpaceGrotesk-Bold.woff2",
    ("sans", 400): "Inter-Regular.woff2",
    ("sans", 500): "Inter-Medium.woff2",
    ("sans", 600): "Inter-SemiBold.woff2",
    ("mono", 400): "JetBrainsMonoNL-Regular.woff2",
    ("mono", 500): "JetBrainsMonoNL-Medium.woff2",
    ("mono", 700): "JetBrainsMonoNL-Bold.woff2",
}
DEFAULT_WEIGHT = {"display": 700, "sans": 400, "mono": 400}
STACKS = {
    "display": "'DN Display','Space Grotesk','Segoe UI',sans-serif",
    "sans": "'DN Sans',Inter,'Segoe UI',Roboto,sans-serif",
    "mono": "'DN Mono','JetBrains Mono',ui-monospace,Menlo,Consolas,monospace",
}


# ---------------------------------------------------------------- helpers

def num(v):
    """Short number for SVG attributes."""
    if isinstance(v, int):
        return str(v)
    s = f"{v:.2f}".rstrip("0").rstrip(".")
    return "0" if s in ("", "-0") else s


def esc(s):
    return html.escape(s, quote=False)


def alpha(color, a):
    h = color.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    return f"rgba({r},{g},{b},{num(a)})"


def keyframes(name, period, frames):
    """frames are (seconds, css) pairs on one clock that repeats every `period` seconds."""
    body = "".join(f"{100 * min(max(t, 0), period) / period:.3f}%{{{css}}}" for t, css in frames)
    return f"@keyframes {name}{{{body}}}"


def polygon_points(cx, cy, r, sides=6, start=90):
    pts = []
    for i in range(sides):
        a = math.radians(start + i * 360 / sides)
        pts.append(f"{num(cx + r * math.cos(a))},{num(cy - r * math.sin(a))}")
    return " ".join(pts)


class Face:
    """One font file: measures text and cuts subsets to embed."""

    def __init__(self, path):
        self.path = path
        font = TTFont(path)
        self.cmap = font.getBestCmap()
        self.advance = {name: adv for name, (adv, _lsb) in font["hmtx"].metrics.items()}
        self.upm = font["head"].unitsPerEm

    def width(self, text, size, spacing=0.0):
        units = sum(self.advance.get(self.cmap.get(ord(ch), ".notdef"), self.upm // 2) for ch in text)
        return units * size / self.upm + spacing * len(text)

    def embed(self, chars):
        opts = subset.Options()
        opts.flavor = "woff2"
        opts.layout_features = ["kern"]
        opts.name_IDs = [0, 1, 2, 13, 14]
        opts.hinting = False
        opts.notdef_outline = True
        font = TTFont(self.path, recalcTimestamp=False)   # same input, same bytes: no needless git diffs
        cutter = subset.Subsetter(opts)
        cutter.populate(unicodes={ord(c) for c in chars} | {0x20})
        cutter.subset(font)
        buf = io.BytesIO()
        font.flavor = "woff2"
        font.save(buf)
        return base64.b64encode(buf.getvalue()).decode("ascii")


FACES = {key: Face(LAB / "fonts" / name) for key, name in FONT_FILES.items()}


class Canvas:
    """Collects the markup, defs, CSS and letters of one SVG file."""

    def __init__(self, width, height, title, desc=""):
        self.width, self.height = width, height
        self.title, self.desc = title, desc
        self.parts, self.defs, self.rules = [], {}, {}
        self.used = defaultdict(set)

    def add(self, *markup):
        self.parts.extend(markup)

    def define(self, key, markup):
        self.defs.setdefault(key, markup)

    def css(self, rule, key=None):
        self.rules.setdefault(key or rule, rule)

    def measure(self, text, fam="sans", size=14, weight=None, spacing=0.0):
        return FACES[(fam, weight or DEFAULT_WEIGHT[fam])].width(text, size, spacing)

    def fit(self, text, fam, size, weight, max_width, spacing=0.0):
        """Largest size up to `size` at which `text` fits in `max_width`."""
        while size > 6 and self.measure(text, fam, size, weight, spacing) > max_width:
            size -= 0.25
        return size

    def text(self, x, y, text, fam="sans", size=14, weight=None, fill=INK, anchor=None,
             spacing=None, cls=None, attrs=""):
        weight = weight or DEFAULT_WEIGHT[fam]
        self.used[(fam, weight)].update(text)
        a = [f'x="{num(x)}"', f'y="{num(y)}"', f'class="f-{fam}{" " + cls if cls else ""}"',
             f'font-size="{num(size)}"']
        if weight != 400:
            a.append(f'font-weight="{weight}"')
        if fill:
            a.append(f'fill="{fill}"')
        if anchor:
            a.append(f'text-anchor="{anchor}"')
        if spacing:
            a.append(f'letter-spacing="{num(spacing)}"')
        if attrs:
            a.append(attrs)
        return f'<text {" ".join(a)}>{esc(text)}</text>'

    def span(self, text, fam, weight=None, **attrs):
        weight = weight or DEFAULT_WEIGHT[fam]
        self.used[(fam, weight)].update(text)
        extra = "".join(f' {k.replace("_", "-")}="{num(v) if isinstance(v, (int, float)) else v}"'
                        for k, v in attrs.items())
        return f"<tspan{extra}>{esc(text)}</tspan>"

    def render(self):
        rules = []
        for (fam, weight), chars in sorted(self.used.items()):
            data = FACES[(fam, weight)].embed(chars)
            rules.append(f"@font-face{{font-family:'DN {fam.capitalize()}';font-weight:{weight};"
                         f"src:url(data:font/woff2;base64,{data}) format('woff2')}}")
        rules += [f".f-{fam}{{font-family:{STACKS[fam]}}}" for fam in sorted({f for f, _ in self.used})]
        rules += list(self.rules.values())
        rules.append("@media (prefers-reduced-motion:reduce){*{animation:none!important}}")
        head = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{num(self.width)}" height="{num(self.height)}" '
                f'viewBox="0 0 {num(self.width)} {num(self.height)}" role="img" aria-labelledby="title desc">\n'
                f'<title id="title">{esc(self.title)}</title>\n<desc id="desc">{esc(self.desc)}</desc>\n')
        style = "<style>\n" + "\n".join(rules) + "\n</style>\n"
        defs = "<defs>\n" + "\n".join(self.defs.values()) + "\n</defs>\n"
        return head + style + defs + "\n".join(self.parts) + "\n</svg>\n"


# ---------------------------------------------------------- shared pieces

def base_defs(cv):
    cv.define("cardbg", '<linearGradient id="cardbg" x1="0" y1="0" x2="0" y2="1">'
              '<stop offset="0" stop-color="#0f1a2d"/><stop offset="1" stop-color="#0a1221"/></linearGradient>')
    cv.define("glow", '<filter id="glow" x="-60%" y="-60%" width="220%" height="220%">'
              '<feGaussianBlur stdDeviation="2.4" result="b"/><feMerge><feMergeNode in="b"/>'
              '<feMergeNode in="SourceGraphic"/></feMerge></filter>')
    cv.define("soft", '<filter id="soft" x="-30%" y="-30%" width="160%" height="160%">'
              '<feGaussianBlur stdDeviation="3"/></filter>')


def card(cv, x, y, w, h, r=16, stroke=EDGE, stroke_opacity=1.0, fill="url(#cardbg)"):
    base_defs(cv)
    return (f'<rect x="{num(x)}" y="{num(y)}" width="{num(w)}" height="{num(h)}" rx="{num(r)}" fill="{fill}" '
            f'stroke="{stroke}" stroke-opacity="{num(stroke_opacity)}" stroke-width="1.2"/>')


def section_bar(cv, sec, delay=0.0):
    """Title bar with a hexagon badge, number, title, tag and a light that sweeps along it."""
    base_defs(cv)
    cyan = COLORS["cyan"]
    cv.define("barbg", '<linearGradient id="barbg" x1="0" y1="0" x2="0" y2="1">'
              '<stop offset="0" stop-color="#101c30"/><stop offset="1" stop-color="#0b1322"/></linearGradient>')
    cv.define("sweep", '<linearGradient id="sweep" x1="0" x2="1"><stop offset="0" stop-color="#22d3ee" stop-opacity="0"/>'
              '<stop offset=".6" stop-color="#22d3ee"/><stop offset="1" stop-color="#a5f3fc" stop-opacity="0"/>'
              '</linearGradient>')
    cv.css(".spin{transform-box:fill-box;transform-origin:center;animation:spin 9s linear infinite}"
           "@keyframes spin{to{transform:rotate(360deg)}}", "spin")
    travel = W - 36 - 150
    cv.css(".sweep{animation:sweep 6s cubic-bezier(.45,.05,.55,.95) infinite both}"
           f"@keyframes sweep{{0%{{transform:translateX(0);opacity:0}}12%{{opacity:1}}85%{{opacity:1}}"
           f"100%{{transform:translateX({travel}px);opacity:0}}}}", "sweep")
    h, cy = 54, 28
    cv.add(f'<rect x="1" y="1" width="{W - 2}" height="{h}" rx="12" fill="url(#barbg)" stroke="{EDGE}" stroke-width="1.2"/>',
           f'<polygon points="{polygon_points(34, cy, 11.5)}" fill="{alpha(cyan, .08)}" stroke="{cyan}" '
           'stroke-width="1.6" stroke-linejoin="round"/>',
           f'<circle class="spin" cx="34" cy="{cy}" r="4.8" fill="none" stroke="{cyan}" stroke-width="1.3" '
           'stroke-dasharray="2.5 2"/>',
           cv.text(57, cy + 4.4, sec["number"], "mono", 12.5, 500, cyan, spacing=1),
           cv.text(87, cy + 7.4, sec["title"], "display", 21, 700, "#eef3f8", spacing=1.3),
           cv.text(W - 24, cy + 4.2, sec["tag"], "mono", 12, 400, DIM, anchor="end"),
           f'<line x1="18" y1="{h - 1}" x2="{W - 18}" y2="{h - 1}" stroke="#16263a"/>',
           f'<rect class="sweep" x="18" y="{num(h - 2.2)}" width="150" height="2.4" rx="1.2" fill="url(#sweep)" '
           f'style="animation-delay:{num(delay)}s"/>')
    return BAR + GAP


def text_swap(cv, x, y, s, fam, size, weight, fill, anchor="start"):
    """Text that may contain the two-way arrow, which none of the fonts draw, so it is drawn here."""
    if "⇄" not in s:
        return cv.text(x, y, s, fam, size, weight, fill, anchor=anchor)
    left, right = s.split("⇄", 1)
    box = size * 1.05
    wl, wr = cv.measure(left, fam, size, weight), cv.measure(right, fam, size, weight)
    lead = wr - cv.measure(right.lstrip(), fam, size, weight)   # SVG drops leading spaces, so move the text instead
    start = x - (wl + box + wr) / 2 if anchor == "middle" else (x - (wl + box + wr) if anchor == "end" else x)
    gx, gw, my = start + wl + size * .12, box - size * .24, y - size * .33
    a, hd = size * .17, size * .17
    d = (f"M{num(gx)} {num(my - a)}H{num(gx + gw)}M{num(gx + gw - hd)} {num(my - a - hd)}L{num(gx + gw)} {num(my - a)}"
         f"L{num(gx + gw - hd)} {num(my - a + hd)}M{num(gx + gw)} {num(my + a)}H{num(gx)}M{num(gx + hd)} {num(my + a - hd)}"
         f"L{num(gx)} {num(my + a)}L{num(gx + hd)} {num(my + a + hd)}")
    return (cv.text(start, y, left, fam, size, weight, fill)
            + f'<path d="{d}" fill="none" stroke="{fill}" stroke-width="{num(size * .08)}" stroke-linecap="round" '
              'stroke-linejoin="round"/>'
            + cv.text(start + wl + box + lead, y, right.lstrip(), fam, size, weight, fill))


# ------------------------------------------------------------------ header

def draw_caffeine(cv, cx, cy, b):
    """Caffeine, drawn the way the preview shows it, with atoms that pop in and bonds that draw."""
    def at(ox, oy, ang, r):
        a = math.radians(ang)
        return (ox + r * math.cos(a), oy - r * math.sin(a))

    C6, N1, C2, N3, C4, C5 = (at(cx, cy, a, b) for a in (90, 150, 210, 270, 330, 30))
    apothem = b / (2 * math.tan(math.radians(36)))
    r5 = b / (2 * math.sin(math.radians(36)))
    pc = (cx + b * math.cos(math.radians(30)) + apothem, cy)
    N7, C8, N9 = (at(*pc, a, r5) for a in (72, 0, -72))
    O6, Me1, O2 = at(*C6, 90, b * .9), at(*N1, 150, b * .88), at(*C2, 210, b * .9)
    Me3, Me7 = at(*N3, 270, b * .88), at(*N7, 72, b * .88)
    atoms = [("O", O6), ("N", N1), ("O", O2), ("N", N3), ("N", N7), ("N", N9), ("Me", Me1), ("Me", Me3), ("Me", Me7)]
    radius = {pt: (9.5 if kind == "Me" else 10.5) for kind, pt in atoms}
    bonds = [(C6, N1, 1, None), (N1, C2, 1, None), (C2, N3, 1, None), (N3, C4, 1, None), (C4, C5, 2, (cx, cy)),
             (C5, C6, 1, None), (C5, N7, 1, None), (N7, C8, 1, None), (C8, N9, 2, pc), (N9, C4, 1, None),
             (C6, O6, 3, None), (C2, O2, 3, None), (N1, Me1, 1, None), (N3, Me3, 1, None), (N7, Me7, 1, None)]

    def trim(p, q):
        dx, dy = q[0] - p[0], q[1] - p[1]
        length = math.hypot(dx, dy)
        ux, uy = dx / length, dy / length
        rp, rq = radius.get(p, -1) + 1.5, radius.get(q, -1) + 1.5
        return (p[0] + ux * rp, p[1] + uy * rp), (q[0] - ux * rq, q[1] - uy * rq), (ux, uy)

    def seg(a, c, delay, extra=""):
        return (f'<path class="bd" d="M{num(a[0])} {num(a[1])}L{num(c[0])} {num(c[1])}" pathLength="1" '
                f'style="animation-delay:{num(delay)}s"{extra}/>')

    cv.css(".bd{stroke-dasharray:1;animation:bd .5s ease-out both}"
           "@keyframes bd{from{stroke-dashoffset:1}to{stroke-dashoffset:0}}"
           ".atom{transform-box:fill-box;transform-origin:center;animation:pop .55s cubic-bezier(.2,.9,.3,1.3) both}"
           "@keyframes pop{from{opacity:0;transform:scale(.2)}to{opacity:1;transform:scale(1)}}"
           ".halo{animation:halo 3.4s ease-in-out infinite}@keyframes halo{0%,100%{opacity:.25}50%{opacity:.9}}"
           ".float{animation:float 7s ease-in-out infinite alternate}"
           "@keyframes float{from{transform:translateY(-3px)}to{transform:translateY(4px)}}"
           f".sway{{transform-origin:{num(pc[0] - 20)}px {num(cy)}px;animation:sway 12s ease-in-out infinite alternate}}"
           "@keyframes sway{from{transform:rotate(-3.5deg)}to{transform:rotate(3.5deg)}}")
    cv.define("haloN", '<radialGradient id="haloN"><stop offset="0" stop-color="#60a5fa" stop-opacity=".6"/>'
              '<stop offset="1" stop-color="#60a5fa" stop-opacity="0"/></radialGradient>')
    cv.define("haloO", '<radialGradient id="haloO"><stop offset="0" stop-color="#fb7185" stop-opacity=".6"/>'
              '<stop offset="1" stop-color="#fb7185" stop-opacity="0"/></radialGradient>')

    lines = []
    for i, (p, q, kind, centre) in enumerate(bonds):
        a, c, (ux, uy) = trim(p, q)
        delay = .35 + i * .07
        if kind == 3:
            ox, oy = -uy * 2.6, ux * 2.6
            for s in (-1, 1):
                lines.append(seg((a[0] + s * ox, a[1] + s * oy), (c[0] + s * ox, c[1] + s * oy), delay))
            continue
        lines.append(seg(a, c, delay))
        if kind == 2:
            mx, my = (a[0] + c[0]) / 2, (a[1] + c[1]) / 2
            vx, vy = centre[0] - mx, centre[1] - my
            vl = math.hypot(vx, vy)
            ox, oy = vx / vl * 5.4, vy / vl * 5.4
            a2 = (a[0] + (c[0] - a[0]) * .2 + ox, a[1] + (c[1] - a[1]) * .2 + oy)
            c2 = (c[0] - (c[0] - a[0]) * .2 + ox, c[1] - (c[1] - a[1]) * .2 + oy)
            lines.append(seg(a2, c2, delay + .15, ' stroke-width="1.6"'))

    out = ['<g class="float"><g class="sway">',
           '<g fill="none" stroke="#67e8f9" stroke-width="2.1" stroke-linecap="round" filter="url(#glow)">',
           *lines, '</g>']
    for j, pt in enumerate([C6, C2, C4, C5, C8]):
        out.append(f'<circle class="atom" cx="{num(pt[0])}" cy="{num(pt[1])}" r="2.6" fill="#67e8f9" '
                   f'style="animation-delay:{num(.5 + j * .1)}s"/>')
    for j, (kind, (x, y)) in enumerate(atoms):
        delay = num(.25 + j * .09)
        if kind == "Me":
            out.append(f'<g class="atom" style="animation-delay:{delay}s">'
                       f'<circle cx="{num(x)}" cy="{num(y)}" r="9.5" fill="#0c1627" stroke="#5b6b80" stroke-width="1.3"/>'
                       + cv.text(x, y + 3, "Me", "sans", 8.6, 600, "#9fb0c3", anchor="middle") + '</g>')
        else:
            ring, letter = ("#60a5fa", "#cfe3ff") if kind == "N" else ("#fb7185", "#ffd1d8")
            out.append(f'<g class="atom" style="animation-delay:{delay}s">'
                       f'<circle class="halo" cx="{num(x)}" cy="{num(y)}" r="18" fill="url(#halo{kind})" '
                       f'style="animation-delay:{num(-j * .6)}s"/>'
                       f'<circle cx="{num(x)}" cy="{num(y)}" r="10.5" fill="#0c1627" stroke="{ring}" stroke-width="1.7"/>'
                       + cv.text(x, y + 4.3, kind, "display", 12, 700, letter, anchor="middle") + '</g>')
    out.append('</g></g>')
    return out


def build_header(p):
    hd = p["header"]
    H = 286
    cv = Canvas(W, H, hd["name"], " / ".join(hd["taglines"]))
    base_defs(cv)
    cyan, teal = COLORS["cyan"], COLORS["teal"]
    cv.define("hdrclip", f'<clipPath id="hdrclip"><rect x="1" y="1" width="{W - 2}" height="{H - 2}" rx="18"/></clipPath>')
    cv.define("grid", '<pattern id="grid" width="24" height="24" patternUnits="userSpaceOnUse">'
              '<path d="M24 0H0V24" fill="none" stroke="#7dd3fc" stroke-opacity=".07"/></pattern>')
    cv.define("gridmask", '<linearGradient id="gridfade" x1="0" x2="1"><stop offset=".3" stop-color="#fff" stop-opacity="0"/>'
              f'<stop offset=".78" stop-color="#fff"/></linearGradient><mask id="gridmask"><rect width="{W}" height="{H}" '
              'fill="url(#gridfade)"/></mask>')
    cv.define("hdrglow", '<radialGradient id="hdrglow" cx="700" cy="120" r="260" gradientUnits="userSpaceOnUse">'
              '<stop offset="0" stop-color="#22d3ee" stop-opacity=".2"/><stop offset=".5" stop-color="#22d3ee" '
              'stop-opacity=".06"/><stop offset="1" stop-color="#22d3ee" stop-opacity="0"/></radialGradient>')
    cv.define("specfill", '<linearGradient id="specfill" x1="0" y1="0" x2="0" y2="1"><stop offset="0" '
              'stop-color="#22d3ee" stop-opacity=".22"/><stop offset="1" stop-color="#22d3ee" stop-opacity="0"/></linearGradient>')
    cv.define("scanfill", '<linearGradient id="scanfill" x1="0" x2="1"><stop offset="0" stop-color="#22d3ee" '
              'stop-opacity="0"/><stop offset="1" stop-color="#22d3ee" stop-opacity=".45"/></linearGradient>')

    # floating specks of light on the right
    rng = random.Random(11)
    specks = []
    while len(specks) < 26:
        x, y = rng.uniform(520, 828), rng.uniform(14, 232)
        if 140 < y < 215 and x < 560:
            continue
        r = rng.choice([.8, 1, 1.2, 1.5, 1.8])
        c = rng.choice(["#22d3ee"] * 4 + ["#2dd4bf"] * 2 + ["#fbbf24", "#a78bfa", "#a3e635"])
        specks.append(f'<circle cx="{num(x)}" cy="{num(y)}" r="{r}" fill="{c}" style="animation:{rng.choice(["d1", "d2", "d3"])} '
                      f'{num(rng.uniform(5, 10))}s ease-in-out {num(-rng.uniform(0, 10))}s infinite alternate"/>')
    cv.css("@keyframes d1{from{transform:translate(0,0);opacity:.15}to{transform:translate(-9px,-12px);opacity:.9}}"
           "@keyframes d2{from{transform:translate(0,0);opacity:.85}to{transform:translate(7px,-8px);opacity:.2}}"
           "@keyframes d3{from{transform:translate(0,0);opacity:.3}to{transform:translate(-5px,9px);opacity:.8}}")

    # NMR-style spectrum along the bottom
    peaks = [(9.6, .30), (9.05, .55), (8.4, .95), (7.85, .40), (7.25, .70), (6.6, .25), (6.0, .82), (5.35, .45),
             (4.7, .66), (4.1, .30), (3.45, .86), (2.8, .42), (2.1, 1.0), (1.45, .52), (0.8, .34)]
    base, amp, x0, x1 = 254.0, 33.0, 56.0, 760.0

    def ppm_x(ppm):
        return x0 + (10 - ppm) / 10 * (x1 - x0)

    pts = [(xi, base - amp * sum(h / (1 + ((xi - ppm_x(pp)) / 5.6) ** 2) for pp, h in peaks))
           for xi in range(18, W - 17, 2)]
    d = "M" + "L".join(f"{xi} {num(y)}" for xi, y in pts)
    length = math.ceil(sum(math.dist(pts[i], pts[i + 1]) for i in range(len(pts) - 1)))
    area = d + f"L{pts[-1][0]} {num(base)}L{pts[0][0]} {num(base)}Z"
    cv.css(f".spec{{stroke-dasharray:{length};animation:spec 2.8s cubic-bezier(.35,.6,.25,1) .3s both}}"
           f"@keyframes spec{{from{{stroke-dashoffset:{length}}}to{{stroke-dashoffset:0}}}}"
           ".specfill{animation:fade 1.2s ease 2.2s both}@keyframes fade{from{opacity:0}to{opacity:1}}"
           ".scan{animation:scan 6.5s linear 1s infinite both}"
           f"@keyframes scan{{from{{transform:translateX(0)}}to{{transform:translateX({W + 40}px)}}}}")

    cv.add(f'<rect x="1" y="1" width="{W - 2}" height="{H - 2}" rx="18" fill="url(#cardbg)"/>',
           '<g clip-path="url(#hdrclip)">',
           f'<rect width="{W}" height="{H}" fill="url(#grid)" mask="url(#gridmask)"/>',
           f'<rect width="{W}" height="{H}" fill="url(#hdrglow)"/>',
           *specks,
           f'<path class="specfill" d="{area}" fill="url(#specfill)"/>',
           f'<path class="spec" d="{d}" fill="none" stroke="{teal}" stroke-width="1.7" stroke-linejoin="round" '
           'filter="url(#glow)"/>',
           '<g class="scan"><rect x="-38" y="210" width="38" height="46" fill="url(#scanfill)"/>'
           '<rect x="-1.5" y="210" width="2" height="46" fill="#a5f3fc"/></g>',
           '</g>',
           f'<rect x="1" y="1" width="{W - 2}" height="{H - 2}" rx="18" fill="none" stroke="{EDGE}" stroke-width="1.2"/>')
    for v in (10, 8, 6, 4, 2, 0):
        cv.add(cv.text(ppm_x(v), 276, str(v), "mono", 10.5, 400, FAINT, anchor="middle"))
    cv.add(cv.text(W - 22, 276, "δ ppm", "mono", 10.5, 400, FAINT, anchor="end"))

    # prompt, name, underline
    prompt = f"$ {hd['prompt']}"
    pw = cv.measure(prompt, "mono", 14.5, 500)
    cv.css(".blink{animation:blink 1.1s steps(1) infinite}@keyframes blink{50%{opacity:0}}", "blink")
    cv.add(cv.text(44, 58, prompt, "mono", 14.5, 500, teal),
           f'<rect class="blink" x="{num(44 + pw + 2)}" y="46" width="8.5" height="15" rx="1" fill="{teal}"/>')
    nsize = cv.fit(hd["name"], "display", 46, 700, 520, -0.4)
    nw = cv.measure(hd["name"], "display", nsize, 700, -0.4)
    cv.define("namegrad", f'<linearGradient id="namegrad" gradientUnits="userSpaceOnUse" x1="44" y1="0" '
              f'x2="{num(44 + nw)}" y2="0"><stop offset="0" stop-color="#ffffff"/><stop offset=".38" '
              'stop-color="#f1fbff"/><stop offset="1" stop-color="#9ae6f4"/></linearGradient>')
    cv.define("ulgrad", '<linearGradient id="ulgrad" x1="0" x2="1"><stop offset="0" stop-color="#22d3ee"/>'
              '<stop offset="1" stop-color="#a78bfa"/></linearGradient>')
    cv.css(".ul{transform-origin:44px 137px;animation:grow 1s cubic-bezier(.2,.8,.2,1) .5s both}"
           "@keyframes grow{from{transform:scaleX(0)}to{transform:scaleX(1)}}")
    cv.add(cv.text(44, 121, hd["name"], "display", nsize, 700, "url(#namegrad)", spacing=-0.4),
           '<rect class="ul" x="44" y="135" width="100" height="3.6" rx="1.8" fill="url(#ulgrad)"/>')

    # rotating taglines: each shows for four seconds, then slides up and fades into the next
    lines = hd["taglines"]
    n = len(lines)
    tsize = min(cv.fit(t, "sans", 19.5, 400, 515) for t in lines)
    if n > 1:
        period = 4.0 * n
        cv.css(keyframes("tl", period, [(0, "opacity:1;transform:translateY(0)"), (3.4, "opacity:1;transform:translateY(0)"),
                                       (4.0, "opacity:0;transform:translateY(-8px)"),
                                       (period - .66, "opacity:0;transform:translateY(8px)"),
                                       (period, "opacity:1;transform:translateY(0)")]))
        cv.css(f".tl{{animation:tl {num(period)}s ease-in-out infinite}}")
    for i, line in enumerate(lines):
        if n > 1:
            style = "" if i == 0 else f' style="opacity:0;animation-delay:{num(-(4.0 * n - 4.0 * i))}s"'
            cv.add(cv.text(44, 173, line, "sans", tsize, 400, "#d4dfea", cls="tl", attrs=style.strip()))
        else:
            cv.add(cv.text(44, 173, line, "sans", tsize, 400, "#d4dfea"))
    cv.add(cv.text(44, 205, hd["hashtags"], "mono", 12, 400, "#5b6e86"))

    cv.add(*draw_caffeine(cv, 676, 120, 38))
    cv.add(cv.text(W - 26, 40, hd["formula"], "mono", 11, 400, "#5f7389", anchor="end"))
    return cv


# ------------------------------------------------------------------ links

def build_link(link):
    col = COLORS[link["color"]]
    BW, BH = 266, 70
    cv = Canvas(BW, BH, f'{link["label"]}: {link["note"]}')
    cv.define("btnbg", '<linearGradient id="btnbg" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#111e33"/>'
              '<stop offset="1" stop-color="#0a1321"/></linearGradient>')
    cv.define("btnglow", '<filter id="btnglow" x="-10%" y="-30%" width="120%" height="160%">'
              '<feGaussianBlur stdDeviation="2"/></filter>')
    cv.css(".spin{transform-box:fill-box;transform-origin:center;animation:spin 10s linear infinite}"
           "@keyframes spin{to{transform:rotate(360deg)}}"
           ".nudge{animation:nudge 2.4s ease-in-out infinite}"
           "@keyframes nudge{0%,100%{transform:translateX(0)}50%{transform:translateX(4px)}}")
    x0, y0, w, h = 5, 5, 256, 60
    icx, icy = x0 + 31, y0 + h / 2
    cv.add(f'<rect x="{x0}" y="{y0}" width="{w}" height="{h}" rx="30" fill="none" stroke="{col}" stroke-opacity=".5" '
           'stroke-width="3" filter="url(#btnglow)"/>',
           f'<rect x="{x0}" y="{y0}" width="{w}" height="{h}" rx="30" fill="url(#btnbg)" stroke="{col}" stroke-width="1.4"/>',
           f'<circle class="spin" cx="{icx}" cy="{icy}" r="21.5" fill="none" stroke="{col}" stroke-opacity=".45" '
           'stroke-width="1.2" stroke-dasharray="3 4"/>',
           f'<circle cx="{icx}" cy="{icy}" r="16.5" fill="{alpha(col, .13)}" stroke="{col}" stroke-width="1.5"/>')
    if link["icon"] == "arrow":
        cv.add(f'<path d="M{icx - 5} {icy + 5}L{icx + 5} {icy - 5}M{icx - 1} {icy - 5}H{icx + 5}V{icy + 1}" fill="none" '
               f'stroke="{col}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>')
    elif link["icon"] == "in":
        cv.add(cv.text(icx, icy + 5.2, "in", "display", 15, 700, col, anchor="middle"))
    else:
        cv.add(cv.text(icx, icy + 6, "@", "display", 18, 700, col, anchor="middle"))
    ax = x0 + w - 42
    cv.add(cv.text(x0 + 62, y0 + 27, link["label"], "display", 17.5, 700, "#eef3f8"),
           cv.text(x0 + 62, y0 + 44, link["note"], "mono", 11, 400, "#8597ab"),
           f'<path class="nudge" d="M{ax} {icy}h14M{ax + 8} {icy - 6}l6 6-6 6" fill="none" stroke="{col}" '
           'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/>')
    return cv


# ------------------------------------------------------------- lab report

def build_lab_report(p, sec):
    lr = p["lab_report"]
    size, lh, x0 = 16, 26, 36
    cw = FACES[("mono", 400)].width("0", size)
    KEY, STR, PUN, BRK, CMD, PROMPT = "#7dd3fc", "#fbbf24", "#8796ab", "#cbd5e1", INK, "#a3e635"

    lines = [[("$ ", PROMPT), (lr["command"], CMD)], [("{", BRK)]]
    fields = lr["fields"]
    keyw = max(len(k) for k, _ in fields) + 3
    for i, (k, v) in enumerate(fields):
        toks = [("  ", None), (f'"{k}":', KEY), (" " * (keyw - len(k) - 2), None)]
        if isinstance(v, list):
            toks.append(("[", BRK))
            for j, item in enumerate(v):
                if j:
                    toks.append((", ", PUN))
                toks.append((f'"{item}"', STR))
            toks.append(("]", BRK))
        else:
            toks.append((f'"{v}"', STR))
        if i < len(fields) - 1:
            toks.append((",", PUN))
        lines.append(toks)
    lines += [[("}", BRK)], [("$ ", PROMPT)]]

    ty = BAR + GAP
    first = ty + 36 + 36
    th = 36 + 36 + (len(lines) - 1) * lh + 26
    H = ty + th + 2
    cv = Canvas(W, H, "Lab report", "python whoami.py: " + "; ".join(
        f"{k}: {', '.join(v) if isinstance(v, list) else v}" for k, v in fields))
    section_bar(cv, sec, delay=0)

    # typing timeline: the command at typing speed, then the output line by line
    T = 22.0
    rng = random.Random(5)
    reveal = [[(0.0, 0)] for _ in lines]
    reveal[0] = [(0.0, 2)]
    cursor = [(0.0, 2, 0)]
    t = .9
    for k in range(1, len(lr["command"]) + 1):
        reveal[0].append((t, 2 + k))
        cursor.append((t, 2 + k, 0))
        t += 1 / 13 + rng.uniform(-.02, .03)
    t += .45
    for li in range(1, len(lines) - 1):
        for k in range(1, sum(len(s) for s, _ in lines[li]) + 1):
            reveal[li].append((t, k))
            cursor.append((t, k, li))
            t += 1 / 40
        t += .12
    last = len(lines) - 1
    reveal[last].append((t, 2))
    cursor.append((t, 2, last))
    typing_end = t
    assert typing_end < T - 4, "lab report text is too long for the typing loop"

    def smil(attr, values, times, mode="discrete"):
        kt = ";".join(f"{x / T:.4f}" for x in times)
        vs = ";".join(num(v) for v in values)
        return (f'<animate attributeName="{attr}" dur="{num(T)}s" repeatCount="indefinite" calcMode="{mode}" '
                f'keyTimes="{kt}" values="{vs}"/>')

    cv.add(f'<rect x="1" y="{ty}" width="{W - 2}" height="{th}" rx="14" fill="#0a1220"/>',
           f'<path d="M1 {ty + 14}a14 14 0 0 1 14 -14H{W - 15}a14 14 0 0 1 14 14V{ty + 36}H1Z" fill="#0e1a2c"/>',
           f'<line x1="1" y1="{ty + 36}" x2="{W - 1}" y2="{ty + 36}" stroke="#172639"/>',
           f'<rect x="1" y="{ty}" width="{W - 2}" height="{th}" rx="14" fill="none" stroke="{EDGE}" stroke-width="1.2"/>',
           f'<circle cx="26" cy="{ty + 18}" r="5.5" fill="#f87171"/>',
           f'<circle cx="45" cy="{ty + 18}" r="5.5" fill="#fbbf24"/>',
           f'<circle cx="64" cy="{ty + 18}" r="5.5" fill="#a3e635"/>',
           cv.text(W / 2, ty + 22, lr["window_title"], "mono", 11.5, 400, "#6f8298", anchor="middle"))

    body = ['<g>', f'<animate attributeName="opacity" dur="{num(T)}s" repeatCount="indefinite" values="1;1;0;0" '
                   f'keyTimes="0;{(T - .8) / T:.4f};{(T - .25) / T:.4f};1"/>']
    for li, line in enumerate(lines):
        y = first + li * lh
        full = sum(len(s) for s, _ in line) * cw
        widths = [cols * cw + (.5 if cols else 0) for _, cols in reveal[li]]
        cv.define(f"ln{li}", f'<clipPath id="ln{li}"><rect x="{x0 - 1}" y="{y - 19}" height="{lh}" '
                             f'width="{num(full + 1.5)}">{smil("width", widths, [a for a, _ in reveal[li]])}</rect></clipPath>')
        spans, col = [], 0
        for s, color in line:
            if color and s.strip():
                spans.append(cv.span(s, "mono", 400, x=num(x0 + col * cw), fill=color))
            col += len(s)
        body.append(f'<g clip-path="url(#ln{li})"><text class="f-mono" y="{y}" font-size="{size}" '
                    f'xml:space="preserve">{"".join(spans)}</text></g>')

    blink_t, blink_v = [0.0, .45], [1, 0]
    tb, v = .9, 1
    blink_t.append(tb)
    blink_v.append(v)
    tb, v = typing_end + .5, 0
    while tb < T - .05:
        blink_t.append(tb)
        blink_v.append(v)
        v, tb = 1 - v, tb + .55
    end_x, end_y = x0 + 2 * cw, first + last * lh - 15
    body.append(f'<rect x="{num(end_x)}" y="{end_y}" width="{num(cw)}" height="19" rx="1" fill="#2dd4bf">'
                + smil("x", [x0 + c * cw for _, c, _ in cursor], [a for a, _, _ in cursor])
                + smil("y", [first + li * lh - 15 for _, _, li in cursor], [a for a, _, _ in cursor])
                + smil("opacity", blink_v, blink_t) + '</rect>')
    body.append('</g>')
    cv.add(*body)
    return cv


# ---------------------------------------------------------- project cards

def visual_regression(cv, tx, ty, tw, th, col):
    """Points land one by one, then a fitted line is drawn through them."""
    P, amber = 10.0, COLORS["amber"]
    ox, oy, ex, top = tx + 28, ty + 122, tx + tw - 16, ty + 18
    out = [f'<path d="M{ox} {top}V{oy}H{ex}" fill="none" stroke="#2a3b52" stroke-width="1.2"/>']
    rng = random.Random(3)
    n = 22
    for i in range(n):
        x = ox + 10 + i * (ex - ox - 22) / (n - 1)
        y = oy - 10 - (x - ox) * .56 + rng.uniform(-9, 9)
        t_in, t_out = .25 + i * .08, 8.3 + i * .03
        cv.css(keyframes(f"pt{i}", P, [(0, "opacity:0;transform:scale(.2)"), (t_in, "opacity:0;transform:scale(.2)"),
                                       (t_in + .18, "opacity:1;transform:scale(1.4)"), (t_in + .36, "opacity:1;transform:scale(1)"),
                                       (t_out, "opacity:1;transform:scale(1)"), (t_out + .4, "opacity:0;transform:scale(.6)"),
                                       (P, "opacity:0;transform:scale(.6)")]))
        out.append(f'<circle cx="{num(x)}" cy="{num(y)}" r="3.2" fill="{col}" '
                   f'style="transform-box:fill-box;transform-origin:center;animation:pt{i} {num(P)}s ease-out infinite"/>')
    lx0, lx1 = ox + 6, ex - 4
    ly0, ly1 = oy - 14, oy - 14 - (lx1 - lx0) * .56
    cv.css(keyframes("fit", P, [(0, "stroke-dashoffset:1;opacity:1"), (2.3, "stroke-dashoffset:1;opacity:1"),
                                (3.2, "stroke-dashoffset:0;opacity:1"), (8.2, "stroke-dashoffset:0;opacity:1"),
                                (8.7, "stroke-dashoffset:0;opacity:0"), (P, "stroke-dashoffset:1;opacity:0")]))
    cv.css(keyframes("lbl", P, [(0, "opacity:0"), (3.0, "opacity:0"), (3.4, "opacity:1"), (8.2, "opacity:1"),
                                (8.6, "opacity:0"), (P, "opacity:0")]))
    out.append(f'<path d="M{num(lx0)} {num(ly0)}L{num(lx1)} {num(ly1)}" pathLength="1" fill="none" stroke="{amber}" '
               f'stroke-width="2.2" stroke-linecap="round" filter="url(#glow)" '
               f'style="stroke-dasharray:1;animation:fit {num(P)}s ease-in-out infinite"/>')
    out.append(cv.text(ox + 8, ty + 32, "ŷ = f(x)", "mono", 11, 500, amber, attrs=f'style="animation:lbl {num(P)}s ease infinite"'))
    return out


def visual_docking(cv, tx, ty, tw, th, col):
    """Three ligands drop into three pockets, glow, and get ranked."""
    P, amber = 8.0, COLORS["amber"]
    cv.define("ligglow", f'<radialGradient id="ligglow"><stop offset="0" stop-color="{amber}" stop-opacity=".6"/>'
              f'<stop offset="1" stop-color="{amber}" stop-opacity="0"/></radialGradient>')
    xs, by = [tx + 50, tx + 100, tx + 150], ty + 98
    out = []
    for x in xs:
        out.append(f'<ellipse cx="{x}" cy="{by + 3}" rx="21" ry="7" fill="{alpha(col, .14)}"/>')
        out.append(f'<path d="M{x - 17} {by - 26}C{x - 17} {by - 4} {x - 9} {by + 4} {x} {by + 4}C{x + 9} {by + 4} '
                   f'{x + 17} {by - 4} {x + 17} {by - 26}" fill="none" stroke="{col}" stroke-width="3" stroke-linecap="round"/>')
    for i, x in enumerate(xs):
        t0, cy = .4 + i * 1.0, by - 10
        cv.css(keyframes(f"hl{i}", P, [(0, "opacity:0"), (t0 + .6, "opacity:0"), (t0 + .75, "opacity:1"),
                                       (t0 + 1.2, "opacity:.55"), (7.0, "opacity:.55"), (7.5, "opacity:0"), (P, "opacity:0")]))
        up, spun = "translateY(-62px) rotate(-120deg)", "translateY(0) rotate(0deg)"
        cv.css(keyframes(f"lg{i}", P, [
            (0, f"opacity:0;transform:{up}"),
            (t0, f"opacity:0;transform:{up}"),
            (t0 + .15, "opacity:1;transform:translateY(-58px) rotate(-110deg);animation-timing-function:cubic-bezier(.55,0,.9,.45)"),
            (t0 + .62, f"opacity:1;transform:{spun};animation-timing-function:ease-out"),
            (t0 + .75, "opacity:1;transform:translateY(-4px) rotate(0deg);animation-timing-function:ease-in"),
            (t0 + .88, f"opacity:1;transform:{spun}"),
            (7.0, f"opacity:1;transform:{spun}"),
            (7.5, f"opacity:0;transform:{spun}"),
            (P, f"opacity:0;transform:{up}")]))
        t_rank = 3.5 + i * .2
        cv.css(keyframes(f"rk{i}", P, [(0, "opacity:0"), (t_rank, "opacity:0"), (t_rank + .3, "opacity:1"),
                                       (7.0, "opacity:1"), (7.5, "opacity:0"), (P, "opacity:0")]))
        out.append(f'<circle cx="{x}" cy="{cy}" r="18" fill="url(#ligglow)" style="animation:hl{i} {num(P)}s ease-out infinite"/>')
        out.append(f'<g style="transform-box:fill-box;transform-origin:center;animation:lg{i} {num(P)}s linear infinite">'
                   f'<polygon points="{polygon_points(x, cy, 8.5)}" fill="{alpha(amber, .25)}" stroke="{amber}" '
                   f'stroke-width="2" stroke-linejoin="round"/><circle cx="{x}" cy="{cy}" r="2.2" fill="{amber}"/></g>')
        out.append(cv.text(x, by + 22, f"#{i + 1}", "mono", 10.5, 500, "#c4b5fd", anchor="middle",
                           attrs=f'style="animation:rk{i} {num(P)}s ease infinite"'))
    return out


def visual_chip(cv, tx, ty, tw, th, col):
    """The pins light up around a chip until every part checks out."""
    P = 6.5
    cx, cy = tx + tw / 2, ty + 66
    side = {"top": COLORS["lime"], "right": COLORS["teal"], "bottom": COLORS["cyan"], "left": COLORS["amber"]}
    n, gap, length, off = 6, 8, 9, 33
    pins = []
    for k in range(n):
        x = cx - (n - 1) * gap / 2 + k * gap
        pins.append((x, cy - off - length, x, cy - off, "top"))
    for k in range(n):
        y = cy - (n - 1) * gap / 2 + k * gap
        pins.append((cx + off, y, cx + off + length, y, "right"))
    for k in range(n):
        x = cx + (n - 1) * gap / 2 - k * gap
        pins.append((x, cy + off, x, cy + off + length, "bottom"))
    for k in range(n):
        y = cy + (n - 1) * gap / 2 - k * gap
        pins.append((cx - off - length, y, cx - off, y, "left"))
    out = []
    for j, (a, b, c, d, s) in enumerate(pins):
        t_on, lit, dark = .3 + j * .065, side[s], "#2a3c50"
        cv.css(keyframes(f"pin{j}", P, [(0, f"stroke:{dark}"), (t_on, f"stroke:{dark}"), (t_on + .12, f"stroke:{lit}"),
                                        (5.3, f"stroke:{lit}"), (5.8, f"stroke:{dark}"), (P, f"stroke:{dark}")]))
        out.append(f'<line x1="{num(a)}" y1="{num(b)}" x2="{num(c)}" y2="{num(d)}" stroke="{lit}" stroke-width="2.2" '
                   f'stroke-linecap="round" style="animation:pin{j} {num(P)}s linear infinite"/>')
    cv.css(keyframes("chipglow", P, [(0, "opacity:0"), (2.0, "opacity:0"), (2.3, "opacity:1"), (2.9, "opacity:.45"),
                                     (5.3, "opacity:.45"), (5.8, "opacity:0"), (P, "opacity:0")]))
    out += [f'<rect x="{num(cx - 30)}" y="{num(cy - 30)}" width="60" height="60" rx="8" fill="none" stroke="{col}" '
            f'stroke-width="6" filter="url(#soft)" style="animation:chipglow {num(P)}s ease infinite"/>',
            f'<rect x="{num(cx - 30)}" y="{num(cy - 30)}" width="60" height="60" rx="8" fill="#0b1824" stroke="{col}" stroke-width="2"/>',
            f'<rect x="{num(cx - 17)}" y="{num(cy - 17)}" width="34" height="34" rx="5" fill="{alpha(col, .1)}" stroke="{col}" '
            'stroke-opacity=".6"/>',
            cv.text(cx, cy + 4.4, "GHz", "display", 12.5, 700, col, anchor="middle")]
    return out


def visual_dock(cv, tx, ty, tw, th, col):
    """The Pi 5 tablet slides down into its briefcase dock and the lights come on."""
    P, amber = 6.0, COLORS["amber"]
    bx, by, bw, bh = tx + 40, ty + 104, 120, 24
    cv.css(keyframes("lights", P, [(0, "opacity:.3"), (1.35, "opacity:.3"), (1.5, "opacity:1"), (4.0, "opacity:1"),
                                   (4.2, "opacity:.3"), (P, "opacity:.3")]))
    cv.css(keyframes("tab", P, [(0, "transform:translateY(-18px)"),
                                (.6, "transform:translateY(-18px);animation-timing-function:cubic-bezier(.5,0,.3,1)"),
                                (1.4, "transform:translateY(0)"),
                                (4.0, "transform:translateY(0);animation-timing-function:cubic-bezier(.5,0,.3,1)"),
                                (4.8, "transform:translateY(-18px)"), (P, "transform:translateY(-18px)")]))
    out = [f'<rect x="{bx}" y="{by}" width="{bw}" height="{bh}" rx="7" fill="{alpha(col, .08)}" stroke="{col}" stroke-width="2"/>']
    for lx in (bx + 16, bx + bw - 29):
        out.append(f'<rect x="{lx}" y="{num(by + 9.5)}" width="13" height="5" rx="2" fill="{amber}" filter="url(#glow)" '
                   f'style="animation:lights {num(P)}s linear infinite"/>')
    tw_, th_ = 88, 54
    tbx, tby = tx + tw / 2 - tw_ / 2, by - th_ - 3
    out.append(f'<g style="animation:tab {num(P)}s linear infinite">'
               f'<rect x="{num(tbx)}" y="{num(tby)}" width="{tw_}" height="{th_}" rx="7" fill="#0e1726" stroke="{col}" stroke-width="2"/>'
               + cv.text(tbx + 9, tby + 14, "Pi 5", "mono", 9, 500, col)
               + f'<polygon points="{polygon_points(tbx + tw_ / 2, tby + th_ / 2 + 3, 10)}" fill="none" stroke="{col}" '
                 'stroke-width="1.8" stroke-linejoin="round"/></g>')
    return out


VISUALS = {"regression": visual_regression, "docking": visual_docking, "chip": visual_chip, "dock": visual_dock}


def build_compound(c, index, total):
    col = COLORS[c["color"]]
    H = 196
    cv = Canvas(W, H, c["title"], f'{c["summary"]}. {c["metric"]} {" ".join(c["metric_lines"])}. '
                                  f'Built with {", ".join(c["tags"])}.')
    base_defs(cv)
    cv.define("cardclip", f'<clipPath id="cardclip"><rect x="1" y="1" width="{W - 2}" height="{H - 2}" rx="16"/></clipPath>')
    cv.define("leftglow", f'<radialGradient id="leftglow" cx="0" cy="{H / 2}" r="300" gradientUnits="userSpaceOnUse">'
              f'<stop offset="0" stop-color="{col}" stop-opacity=".14"/><stop offset="1" stop-color="{col}" stop-opacity="0"/>'
              '</radialGradient>')
    cv.add(f'<rect x="1" y="1" width="{W - 2}" height="{H - 2}" rx="16" fill="url(#cardbg)"/>',
           f'<rect x="1" y="1" width="{W - 2}" height="{H - 2}" rx="16" fill="url(#leftglow)"/>',
           f'<rect x="1" y="1" width="{W - 2}" height="{H - 2}" rx="16" fill="none" stroke="{col}" stroke-opacity=".38" '
           'stroke-width="1.2"/>',
           f'<g clip-path="url(#cardclip)"><rect x="-2" y="22" width="7" height="{H - 44}" rx="3" fill="{col}" '
           f'filter="url(#soft)" opacity=".8"/><rect x="0" y="22" width="5" height="{H - 44}" rx="2.5" fill="{col}"/></g>')

    tx, ty, tw, th = 28, 20, 200, 156
    cv.add(f'<rect x="{tx}" y="{ty}" width="{tw}" height="{th}" rx="11" fill="#08101b" stroke="#172438"/>')
    cv.add(*VISUALS[c["visual"]](cv, tx, ty, tw, th, col))
    caption = c["caption"]
    if c["visual"] == "chip":
        P = 6.5
        cv.css(keyframes("cap", P, [(0, "opacity:0"), (2.1, "opacity:0"), (2.4, "opacity:1"), (5.3, "opacity:1"),
                                    (5.7, "opacity:0"), (P, "opacity:0")]))
        cv.add(cv.text(tx + tw / 2, ty + th - 12, caption, "mono", 10.5, 500, COLORS["lime"], anchor="middle",
                       attrs=f'style="animation:cap {P}s ease infinite"'))
    else:
        cv.add(text_swap(cv, tx + tw / 2, ty + th - 12, caption, "mono", 10.5, 400, "#6b7d93", anchor="middle"))

    X = 258
    cv.add(cv.text(X, 58, f"COMPOUND {index:02d} / {total:02d}", "mono", 11, 500, col, spacing=2.2),
           cv.text(X, 96, c["title"], "display", cv.fit(c["title"], "display", 29, 700, 360, -.3), 700, "#f1f5f9", spacing=-.3),
           cv.text(X, 124, c["summary"], "sans", cv.fit(c["summary"], "sans", 14.5, 400, 360), 400, "#94a5b9"))
    x = X
    for tag in c["tags"]:
        w = cv.measure(tag, "mono", 11) + 20
        cv.add(f'<rect x="{num(x)}" y="142" width="{num(w)}" height="25" rx="12.5" fill="{alpha(col, .08)}" '
               f'stroke="{col}" stroke-opacity=".32"/>',
               cv.text(x + 10, 158.3, tag, "mono", 11, 400, "#bccada"))
        x += w + 6
    assert x < 632, f"tags of {c['title']} are too wide"

    RX = 660
    msize = cv.fit(c["metric"], "display", 36, 700, W - RX - 26)
    cv.add(f'<line x1="636" y1="30" x2="636" y2="{H - 30}" stroke="#1d2b3d"/>',
           cv.text(RX, 58, "ASSAY", "mono", 10.5, 500, "#6b7c91", spacing=2),
           cv.text(RX, 106, c["metric"], "display", msize, 700, col, attrs='filter="url(#soft)" opacity=".55"'),
           cv.text(RX, 106, c["metric"], "display", msize, 700, col),
           text_swap(cv, RX, 133, c["metric_lines"][0], "sans", 13, 500, "#cdd8e4"),
           text_swap(cv, RX, 151, c["metric_lines"][1], "sans", 12.5, 400, "#75879c"))
    return cv


def build_compounds_bar(sec):
    cv = Canvas(W, BAR + 2, f'{sec["number"]} {sec["title"].title()}', "Projects")
    section_bar(cv, sec, delay=1.2)
    return cv


# ---------------------------------------------------------- periodic table

def build_skills(p, sec):
    sk = p["skills"]
    groups, elements = sk["groups"], sk["elements"]
    cols, tile, gap = 7, 100, 12
    rows = math.ceil(len(elements) / cols)
    top = BAR + GAP
    gx = (W - (cols * tile + (cols - 1) * gap)) / 2
    gy = top + 26
    legend_y = gy + rows * tile + (rows - 1) * gap + 34
    ch = legend_y + 24 - top
    H = top + ch + 2
    cv = Canvas(W, H, "Periodic table of skills", ", ".join(name for _, name, g in elements if g != "next"))
    section_bar(cv, sec, delay=2.4)
    cv.add(card(cv, 1, top, W - 2, ch))

    P = 9.0
    cv.css(".tile{transform-box:fill-box;transform-origin:center;animation:tileIn .6s cubic-bezier(.2,.9,.3,1.2) both}"
           "@keyframes tileIn{from{opacity:0;transform:translateY(10px) scale(.92)}to{opacity:1;transform:none}}"
           ".march{animation:march 1.6s linear infinite}@keyframes march{to{stroke-dashoffset:-18}}")
    for i, (sym, name, grp) in enumerate(elements):
        r, c = divmod(i, cols)
        x, y = gx + c * (tile + gap), gy + r * (tile + gap)
        nxt = grp == "next"
        col = COLORS["slate"] if nxt else COLORS[groups[grp][1]]
        t_hi = 1.0 + i * .33
        cv.css(keyframes(f"hi{i}", P, [(0, "opacity:0"), (t_hi, "opacity:0"), (t_hi + .15, "opacity:1"),
                                       (t_hi + .7, "opacity:0"), (P, "opacity:0")]))
        g = [f'<g class="tile" style="animation-delay:{num(.05 * i)}s">']
        if nxt:
            g.append(f'<rect class="march" x="{num(x)}" y="{num(y)}" width="{tile}" height="{tile}" rx="10" fill="#0b1422" '
                     f'stroke="{col}" stroke-opacity=".75" stroke-width="1.3" stroke-dasharray="5 4"/>')
        else:
            g.append(f'<rect x="{num(x)}" y="{num(y)}" width="{tile}" height="{tile}" rx="10" fill="#0c1627"/>')
            g.append(f'<rect x="{num(x)}" y="{num(y)}" width="{tile}" height="{tile}" rx="10" fill="{alpha(col, .06)}" '
                     f'stroke="{col}" stroke-opacity=".55" stroke-width="1.3"/>')
            g.append(f'<rect x="{num(x + 13)}" y="{num(y + 4.5)}" width="{tile - 26}" height="3" rx="1.5" fill="{col}"/>')
        g.append(f'<rect x="{num(x)}" y="{num(y)}" width="{tile}" height="{tile}" rx="10" fill="{alpha(col, .16)}" '
                 f'stroke="{col}" stroke-width="1.6" opacity="0" style="animation:hi{i} {num(P)}s ease-out infinite"/>')
        g.append(cv.text(x + 9, y + 21, str(i + 1), "mono", 10.5, 400, "#6c7f95"))
        if nxt:
            g.append(f'<circle cx="{num(x + tile - 13)}" cy="{num(y + 16)}" r="2.6" fill="none" stroke="{col}" stroke-width="1.2"/>')
        else:
            g.append(f'<circle cx="{num(x + tile - 13)}" cy="{num(y + 16)}" r="3" fill="{col}"/>')
        g.append(cv.text(x + tile / 2, y + 64, sym, "display", 38, 700, "#8f9bb0" if nxt else col, anchor="middle"))
        g.append(cv.text(x + tile / 2, y + 86, name, "sans", cv.fit(name, "sans", 12, 500, tile - 12), 500, "#c3d0dd",
                         anchor="middle"))
        g.append('</g>')
        cv.add("".join(g))

    x = gx
    for key, (label, color) in groups.items():
        cv.add(f'<rect x="{num(x)}" y="{num(legend_y - 9.5)}" width="10" height="10" rx="2.5" fill="{COLORS[color]}"/>',
               cv.text(x + 16, legend_y, label, "mono", 11.5, 400, "#8d9db1"))
        x += 16 + cv.measure(label, "mono", 11.5) + 26
    return cv


# --------------------------------------------------------- reaction scheme

def scheme_icon(kind, cx, cy, col):
    if kind == "database":
        return (f'<g fill="none" stroke="{col}" stroke-width="1.8">'
                f'<ellipse cx="{cx}" cy="{cy - 9}" rx="12" ry="4.6" fill="{alpha(col, .15)}"/>'
                f'<path d="M{cx - 12} {cy - 9}V{cy + 9}A12 4.6 0 0 0 {cx + 12} {cy + 9}V{cy - 9}"/>'
                f'<path d="M{cx - 12} {cy}A12 4.6 0 0 0 {cx + 12} {cy}"/></g>')
    if kind == "flask":
        return (f'<g stroke="{col}" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round">'
                f'<path d="M{cx - 5} {cy - 14}H{cx + 5}M{cx - 3.5} {cy - 14}V{cy - 6}L{cx - 12} {cy + 9}'
                f'Q{cx - 13} {cy + 13} {cx - 9} {cy + 13}H{cx + 9}Q{cx + 13} {cy + 13} {cx + 12} {cy + 9}'
                f'L{cx + 3.5} {cy - 6}V{cy - 14}" fill="{alpha(col, .12)}"/>'
                f'<path d="M{num(cx - 9.4)} {num(cy + 4.5)}H{num(cx + 9.4)}L{cx + 12} {cy + 9}Q{cx + 13} {cy + 13} {cx + 9} {cy + 13}'
                f'H{cx - 9}Q{cx - 13} {cy + 13} {cx - 12} {cy + 9}Z" fill="{col}" fill-opacity=".8" stroke="none"/>'
                f'<circle cx="{cx - 2}" cy="{num(cy + 8.5)}" r="1.4" fill="#0c1627" stroke="none"/>'
                f'<circle cx="{num(cx + 3.5)}" cy="{num(cy + 6.8)}" r="1" fill="#0c1627" stroke="none"/></g>')
    if kind == "grid":
        shades = [.95, .55, .75, .35, .6, .9, .4, .8, .3, .7, .95, .5, .65, .4, .85, .6]
        cells = []
        for i, s in enumerate(shades):
            r, c = divmod(i, 4)
            cells.append(f'<rect x="{num(cx - 13 + c * 7)}" y="{num(cy - 13 + r * 7)}" width="5.4" height="5.4" rx="1.2" '
                         f'fill="{col}" fill-opacity="{s}"/>')
        return "".join(cells)
    if kind == "tree":
        top, mids = (cx, cy - 12), [(cx - 9, cy - 1), (cx + 9, cy - 1)]
        leaves = [(cx - 14, cy + 11), (cx - 5, cy + 11), (cx + 5, cy + 11), (cx + 14, cy + 11)]
        edges = [(top, mids[0]), (top, mids[1]), (mids[0], leaves[0]), (mids[0], leaves[1]),
                 (mids[1], leaves[2]), (mids[1], leaves[3])]
        out = [f'<g stroke="{col}" stroke-width="1.4" stroke-opacity=".8">']
        out += [f'<line x1="{a[0]}" y1="{a[1]}" x2="{b[0]}" y2="{b[1]}"/>' for a, b in edges]
        out.append('</g>')
        out += [f'<circle cx="{x}" cy="{y}" r="2.8" fill="{col}"/>' for x, y in [top, *mids, *leaves]]
        return "".join(out)
    heights = [8, 13, 18, 24]
    x = cx - (4 * 5 + 3 * 2.6) / 2
    bars = []
    for h in heights:
        bars.append(f'<rect x="{num(x)}" y="{cy + 12 - h}" width="5" height="{h}" rx="1.2" fill="{col}"/>')
        x += 7.6
    return "".join(bars)


def build_scheme(p, sec):
    sc = p["scheme"]
    top, ch = BAR + GAP, 196
    H = top + ch + 2
    steps = sc["steps"]
    cv = Canvas(W, H, "Reaction scheme", "How I turn data into decisions: " + " then ".join(
        s["label"].replace("|", " ") for s in steps))
    section_bar(cv, sec, delay=3.6)
    cv.add(card(cv, 1, top, W - 2, ch))
    cyan, amber = COLORS["cyan"], COLORS["amber"]
    cv.add(cv.text(32, top + 32, sc["caption"], "mono", 10.5, 500, DIM, spacing=2))

    bw, bh, plus, arrow = 96, 100, 36, 86
    total = len(steps) * bw + plus + (len(steps) - 2) * arrow
    xs = [(W - total) / 2]
    xs.append(xs[0] + bw + plus)
    for _ in range(len(steps) - 2):
        xs.append(xs[-1] + bw + arrow)
    by = top + 50
    P = 1.5 * len(steps)
    cv.css(".flow{animation:flow 1s linear infinite}@keyframes flow{to{stroke-dashoffset:-8}}")

    for k, step in enumerate(steps):
        x, col = xs[k], COLORS[step["color"]]
        a, b = k * 1.5, (k + 1) * 1.5
        if k == 0:
            frames = [(0, "opacity:.5"), (.08, "opacity:1"), (b - .08, "opacity:1"), (b + .08, "opacity:0"),
                      (P - .08, "opacity:0"), (P, "opacity:.5")]
        elif k == len(steps) - 1:
            frames = [(0, "opacity:0"), (a - .08, "opacity:0"), (a + .08, "opacity:1"), (P - .1, "opacity:1"), (P, "opacity:0")]
        else:
            frames = [(0, "opacity:0"), (a - .08, "opacity:0"), (a + .08, "opacity:1"), (b - .08, "opacity:1"),
                      (b + .08, "opacity:0"), (P, "opacity:0")]
        cv.css(keyframes(f"act{k}", P, frames))
        cv.add(f'<rect x="{num(x)}" y="{by}" width="{bw}" height="{bh}" rx="11" fill="#0c1627" stroke="#1f3149" stroke-width="1.2"/>',
               f'<rect x="{num(x)}" y="{by}" width="{bw}" height="{bh}" rx="11" fill="{alpha(cyan, .07)}" stroke="{cyan}" '
               f'stroke-width="1.8" opacity="0" filter="url(#glow)" style="animation:act{k} {num(P)}s linear infinite"/>',
               scheme_icon(step["icon"], x + bw / 2, by + 38, col))
        label = step["label"].split("|")
        if len(label) == 1:
            cv.add(cv.text(x + bw / 2, by + 80, label[0], "sans", 13, 600, "#e3eaf2", anchor="middle"))
        else:
            cv.add(cv.text(x + bw / 2, by + 73, label[0], "sans", 13, 600, "#e3eaf2", anchor="middle"),
                   cv.text(x + bw / 2, by + 89, label[1], "sans", 13, 600, "#e3eaf2", anchor="middle"))

    cv.add(cv.text(xs[0] + bw + plus / 2, by + 57, "+", "sans", 22, 400, DIM, anchor="middle"))
    for j, (above, below) in enumerate(sc["arrows"]):
        a, b, y = xs[j + 1] + bw + 10, xs[j + 2] - 10, by + 50
        t0 = (j + 2) * 1.5 - .9
        dist = b - 8 - a
        cv.css(keyframes(f"dot{j}", P, [(0, "opacity:0;transform:translateX(0)"), (t0, "opacity:0;transform:translateX(0)"),
                                        (t0 + .08, "opacity:1;transform:translateX(0)"),
                                        (t0 + .8, f"opacity:1;transform:translateX({num(dist)}px)"),
                                        (t0 + .9, f"opacity:0;transform:translateX({num(dist)}px)"),
                                        (P, f"opacity:0;transform:translateX({num(dist)}px)")]))
        cv.add(f'<path class="flow" d="M{num(a)} {y}H{num(b - 6)}" fill="none" stroke="#46658a" stroke-width="1.5" '
               'stroke-dasharray="4 4"/>',
               f'<path d="M{num(b - 8)} {y - 4.5}L{num(b)} {y}L{num(b - 8)} {y + 4.5}" fill="none" stroke="#6f8fb4" '
               'stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/>',
               cv.text((a + b) / 2, y - 12, above, "mono", 11, 500, amber, anchor="middle"),
               cv.text((a + b) / 2, y + 22, below, "mono", 10.5, 400, DIM, anchor="middle"),
               f'<circle cx="{num(a)}" cy="{y}" r="3.4" fill="#67e8f9" opacity="0" filter="url(#glow)" '
               f'style="animation:dot{j} {num(P)}s ease-in-out infinite"/>')
    cv.add(cv.text(W - 33, top + ch - 18, sc["yield"], "mono", 11.5, 500, COLORS["lime"], anchor="end"))
    return cv


# ------------------------------------------------------- safety data sheet

def build_sds(p, sec):
    sd = p["sds"]
    top, ch = BAR + GAP, 262
    H = top + ch + 2
    cv = Canvas(W, H, "Safety data sheet", " ".join(f"{a}: {b}." for a, b in sd["rows"]))
    section_bar(cv, sec, delay=4.8)
    amber = COLORS["amber"]
    cv.define("sdsclip", f'<clipPath id="sdsclip"><rect x="1" y="{top}" width="{W - 2}" height="{ch}" rx="16"/></clipPath>')
    cv.css(".stripes{animation:stripes 1.4s linear infinite}@keyframes stripes{to{transform:translateX(24px)}}"
           ".pulse{animation:pulse 2.4s ease-in-out infinite}@keyframes pulse{50%{opacity:.55}}"
           ".nfpa{transform-box:fill-box;transform-origin:center;animation:nfpa 5s ease-in-out infinite}"
           "@keyframes nfpa{50%{transform:scale(1.035)}}"
           ".row{animation:rowIn .6s ease-out both}"
           "@keyframes rowIn{from{opacity:0;transform:translateX(-8px)}to{opacity:1;transform:none}}")
    stripes = "".join(f'<polygon points="{k * 24},{top + 12} {k * 24 + 12},{top} {k * 24 + 24},{top} {k * 24 + 12},{top + 12}" '
                      'fill="#f5c518"/>' for k in range(-2, W // 24 + 3))
    cv.add(f'<rect x="1" y="{top}" width="{W - 2}" height="{ch}" rx="16" fill="url(#cardbg)"/>',
           f'<g clip-path="url(#sdsclip)"><rect x="0" y="{top}" width="{W}" height="12" fill="#0b0f17"/>'
           f'<g class="stripes">{stripes}</g></g>',
           card(cv, 1, top, W - 2, ch, fill="none"),
           cv.text(32, top + 44, sd["id"], "mono", 11, 400, DIM, spacing=1.6),
           cv.text(W - 32, top + 44, sd["signal"], "mono", 11.5, 700, amber, anchor="end", spacing=2, cls="pulse"))

    dcx, dcy, d = 150, top + 146, 34
    cv.define("nfpaglow", '<radialGradient id="nfpaglow"><stop offset="0" stop-color="#fbbf24" stop-opacity=".18"/>'
              '<stop offset="1" stop-color="#fbbf24" stop-opacity="0"/></radialGradient>')
    quads = [("top", 0, -d, "#ef4444", "#ffffff"), ("left", -d, 0, "#3b82f6", "#ffffff"),
             ("right", d, 0, "#facc15", "#1f2937"), ("bottom", 0, d, "#f8fafc", "#111827")]
    g = [f'<circle cx="{dcx}" cy="{dcy}" r="92" fill="url(#nfpaglow)"/>', '<g class="nfpa">']
    for key, ox, oy, fill, ink in quads:
        x, y = dcx + ox, dcy + oy
        g.append(f'<polygon points="{x},{y - d + 2} {x + d - 2},{y} {x},{y + d - 2} {x - d + 2},{y}" fill="{fill}" '
                 'stroke="#0a1221" stroke-width="2.5" stroke-linejoin="round"/>')
        g.append(cv.text(x, y + 8, sd["diamond"][key], "display", 23, 700, ink, anchor="middle"))
    g.append('</g>')
    cv.add(*g, cv.text(dcx, top + 240, sd["caption"], "mono", 10.5, 400, DIM, anchor="middle"))

    lx, vx, y = 296, 392, top + 86
    for i, (label, value) in enumerate(sd["rows"]):
        vsize = cv.fit(value, "sans", 14, 400, W - 32 - vx)
        cv.add(f'<g class="row" style="animation-delay:{num(.3 + i * .12)}s">'
               + cv.text(lx, y, label, "mono", 10.5, 700, amber, spacing=1.6)
               + cv.text(vx, y, value, "sans", vsize, 400, "#d5dfea") + '</g>')
        if i < len(sd["rows"]) - 1:
            cv.add(f'<line x1="{lx}" y1="{y + 11}" x2="{W - 32}" y2="{y + 11}" stroke="#16253a"/>')
        y += 28
    return cv


# ------------------------------------------------------------------ footer

def bezier_y(p0, p1, p2, p3, x):
    lo, hi = 0.0, 1.0
    for _ in range(40):
        t = (lo + hi) / 2
        bx = (1 - t) ** 3 * p0[0] + 3 * (1 - t) ** 2 * t * p1[0] + 3 * (1 - t) * t ** 2 * p2[0] + t ** 3 * p3[0]
        lo, hi = (t, hi) if bx < x else (lo, t)
    t = (lo + hi) / 2
    return (1 - t) ** 3 * p0[1] + 3 * (1 - t) ** 2 * t * p1[1] + 3 * (1 - t) * t ** 2 * p2[1] + t ** 3 * p3[1]


def build_footer(p):
    ft = p["footer"]
    H = 200
    cv = Canvas(W, H, " ".join(ft["title"]), " ".join(ft["text"]))
    cyan, rose, lime = COLORS["cyan"], COLORS["rose"], "#bef264"
    cv.add(card(cv, 1, 1, W - 2, H - 2, r=18))
    w2 = cv.measure(ft["title"][1], "display", 30, 700)
    cv.define("actgrad", f'<linearGradient id="actgrad" gradientUnits="userSpaceOnUse" x1="40" y1="0" x2="{num(40 + w2)}" y2="0">'
              '<stop offset="0" stop-color="#22d3ee"/><stop offset="1" stop-color="#5eead4"/></linearGradient>')
    cv.add(cv.text(40, 82, ft["title"][0], "display", 30, 700, "#f1f5f9"),
           cv.text(40, 118, ft["title"][1], "display", 30, 700, "url(#actgrad)"),
           cv.text(40, 150, ft["text"][0], "sans", 14.5, 400, "#8b9cb1"),
           cv.text(40, 171, ft["text"][1], "sans", 14.5, 400, "#8b9cb1"))

    ax, ay0, ay1, ax1 = 452, 30, 168, 814
    S, E = (466, 152), (800, 156)
    up = [(S, (530, 152), (560, 52), (606, 52)), ((606, 52), (652, 52), (692, 156), E)]
    low = [(S, (530, 152), (562, 110), (606, 110)), ((606, 110), (650, 110), (692, 156), E)]

    def path(segs):
        d = f"M{segs[0][0][0]} {segs[0][0][1]}"
        for _, c1, c2, e in segs:
            d += f"C{c1[0]} {c1[1]} {c2[0]} {c2[1]} {e[0]} {e[1]}"
        return d

    xa = 652
    ya, yb = bezier_y(*up[1], xa), bezier_y(*low[1], xa)
    cv.css(".flow2{animation:flow2 1.2s linear infinite}@keyframes flow2{to{stroke-dashoffset:-11}}")
    cv.add(f'<path d="M{ax} {ay0}V{ay1}H{ax1}" fill="none" stroke="#33475d" stroke-width="1.3"/>',
           cv.text(ax - 8, ay0 + 8, "energy", "mono", 10, 400, DIM, anchor="end"),
           cv.text(ax1, ay1 + 21, "reaction coordinate →", "mono", 10, 400, DIM, anchor="end"),
           f'<path d="{path(up)}" fill="none" stroke="{rose}" stroke-width="2.2" stroke-linecap="round" filter="url(#glow)"/>',
           f'<path class="flow2" d="{path(low)}" fill="none" stroke="{lime}" stroke-width="2" stroke-dasharray="6 5" '
           'stroke-linecap="round"/>',
           cv.text(606, 42, "uncatalyzed", "mono", 10.5, 500, rose, anchor="middle"),
           cv.text(606, 142, "with collaboration", "mono", 10.5, 500, lime, anchor="middle"),
           f'<path d="M{xa} {num(ya + 6)}V{num(yb - 6)}M{xa - 3.5} {num(ya + 10)}L{xa} {num(ya + 6)}L{xa + 3.5} {num(ya + 10)}'
           f'M{xa - 3.5} {num(yb - 10)}L{xa} {num(yb - 6)}L{xa + 3.5} {num(yb - 10)}" fill="none" stroke="#9fb0c4" '
           'stroke-width="1.2" stroke-linecap="round" stroke-linejoin="round"/>',
           cv.text(xa + 7, (ya + yb) / 2 + 3.5, "ΔEa", "mono", 10, 500, "#9fb0c4"),
           f'<circle cx="{S[0]}" cy="{S[1]}" r="3" fill="{cyan}" opacity=".5"/>',
           '<g opacity="0">'
           '<animate attributeName="opacity" values="0;1;1;0;0" keyTimes="0;.06;.8;.88;1" dur="5.5s" repeatCount="indefinite"/>'
           f'<animateMotion dur="5.5s" repeatCount="indefinite" path="{path(low)}" keyPoints="0;0;1;1" '
           'keyTimes="0;.06;.84;1" calcMode="linear"/>'
           f'<circle r="9" fill="none" stroke="{cyan}" stroke-opacity=".45"/>'
           '<circle r="5" fill="#67e8f9" filter="url(#glow)"/></g>')
    return cv


# -------------------------------------------------------------------- main

def main():
    p = json.loads((LAB / "profile.json").read_text(encoding="utf-8"))
    secs = p["sections"]
    jobs = [("header.svg", build_header(p))]
    jobs += [(link["file"], build_link(link)) for link in p["links"]]
    jobs.append((secs["lab_report"]["file"], build_lab_report(p, secs["lab_report"])))
    jobs.append((secs["compounds"]["file"], build_compounds_bar(secs["compounds"])))
    total = len(p["compounds"])
    jobs += [(c["file"], build_compound(c, i + 1, total)) for i, c in enumerate(p["compounds"])]
    jobs.append((secs["skills"]["file"], build_skills(p, secs["skills"])))
    jobs.append((secs["scheme"]["file"], build_scheme(p, secs["scheme"])))
    jobs.append((secs["sds"]["file"], build_sds(p, secs["sds"])))
    jobs.append((p["footer"]["file"], build_footer(p)))

    OUT.mkdir(exist_ok=True)
    for name, cv in jobs:
        svg = cv.render()
        (OUT / name).write_text(svg, encoding="utf-8")
        print(f"  {name:40s} {len(svg.encode()) / 1024:6.1f} KB")


if __name__ == "__main__":
    main()

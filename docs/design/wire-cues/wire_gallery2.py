"""Gallery v2: mapping designs (one per wire, colored by attribute), FlowM's current type cues (× twist), and
proposals for 'and' (half-and-half) and 'or' (alternating), plus a few combinations."""
import os
HERE = os.path.dirname(os.path.abspath(__file__))
import math

OUT = os.path.join(HERE, "wire-gallery-2.svg")
CANVAS = "#f5f7f4"                      # FlowM's light canvas
PAPER, PERSON, ASC = "#2d6e8e", "#a84a6e", "#9a6a12"     # FlowM's --grain-paper, --grain-4, --grain-2
ABSTRACT, F1 = "#6b4fa8", "#c0603a"     # attribute theAbstract (stored); F1's template (virtual)
VIRT = 0.42
WW = 4.4                                # FlowM's wire width (unfired)
COLS, CW = 5, 290

# ---------- geometry ----------
def bez(x, y, n=110, dx=210, dy=26):
    p0, p1, p2, p3 = (x, y), (x + 90, y), (x + dx - 90, y + dy), (x + dx, y + dy)
    pts = []
    for i in range(n + 1):
        t = i / n; u = 1 - t
        px = u**3*p0[0] + 3*u*u*t*p1[0] + 3*u*t*t*p2[0] + t**3*p3[0]
        py = u**3*p0[1] + 3*u*u*t*p1[1] + 3*u*t*t*p2[1] + t**3*p3[1]
        tx = 3*u*u*(p1[0]-p0[0]) + 6*u*t*(p2[0]-p1[0]) + 3*t*t*(p3[0]-p2[0])
        ty = 3*u*u*(p1[1]-p0[1]) + 6*u*t*(p2[1]-p1[1]) + 3*t*t*(p3[1]-p2[1])
        L = math.hypot(tx, ty) or 1
        pts.append((px, py, tx/L, ty/L))
    return pts

def arclen(pts):
    s, out = 0.0, [0.0]
    for i in range(1, len(pts)):
        s += math.hypot(pts[i][0]-pts[i-1][0], pts[i][1]-pts[i-1][1]); out.append(s)
    return out

def P(pts, off=0.0):
    return " ".join(f"{x - ty*off:.1f},{y + tx*off:.1f}" for x, y, tx, ty in pts)

def line(pts, c, w, off=0.0, op=1.0, extra="", cap="round"):
    return (f'<polyline points="{P(pts, off)}" fill="none" stroke="{c}" stroke-width="{w}" stroke-linecap="{cap}" '
            f'stroke-linejoin="round" opacity="{op}" {extra}/>')

def every(pts, step, start=8):
    L = arclen(pts); out, nxt = [], start
    for i, s in enumerate(L):
        if nxt <= s <= L[-1] - 6: out.append(pts[i]); nxt += step
    return out

MASKS = 0
# ---------- type cues (the set wire itself) ----------
def twist(pts, colors, w=WW):
    """FlowM's twistPaths(): k helical strands, back halves first, then front halves over a canvas-colored gap."""
    L = arclen(pts); k = len(colors); amp, period = 5.2, 72
    segs = {(i, f): [] for i in range(k) for f in (0, 1)}
    cur = [None] * k
    for j, (x, y, tx, ty) in enumerate(pts):
        s = L[j]; th = 2 * math.pi * s / period; fade = max(0, min(1, s / 20, (L[-1] - s) / 28))
        for i in range(k):
            ph = 2 * math.pi * i / k; o = amp * math.sin(th + ph) * fade
            q = (x - ty * o, y + tx * o); front = 1 if math.cos(th + ph) >= 0 else 0
            if cur[i] is None or cur[i][0] != front:
                if cur[i] is not None: cur[i][1].append(q)
                cur[i] = (front, [q]); segs[(i, front)].append(cur[i][1])
            else: cur[i][1].append(q)
    pl = lambda ps: " ".join(f"{a:.1f},{b:.1f}" for a, b in ps)
    global MASKS; MASKS += 1; mid = f"tw{MASKS}"
    # the gap is cut out of the back strands with a mask (not painted in canvas color), so a glow under it shows through
    s = f'<mask id="{mid}" maskUnits="userSpaceOnUse"><rect x="-2000" y="-2000" width="6000" height="6000" fill="#fff"/>'
    for i in range(k):
        for ps in segs[(i, 1)]: s += f'<polyline points="{pl(ps)}" fill="none" stroke="#000" stroke-width="{w + 4}"/>'
    s += f'</mask><g mask="url(#{mid})">'
    for i in range(k):
        for ps in segs[(i, 0)]: s += f'<polyline points="{pl(ps)}" fill="none" stroke="{colors[i]}" stroke-width="{w}"/>'
    s += "</g>"
    for i in range(k):
        for ps in segs[(i, 1)]: s += f'<polyline points="{pl(ps)}" fill="none" stroke="{colors[i]}" stroke-width="{w}"/>'
    return s

def split(pts, colors, w=7, seam=False):
    """'and': the wire divided lengthwise, one lane per component."""
    k = len(colors); lane = w / k; s = ""
    for i, c in enumerate(colors):
        off = -w / 2 + lane * (i + 0.5)
        s += line(pts, c, lane - (0.9 if seam else 0) + 0.05, off=off, cap="butt")
    return s

def alternate(pts, colors, seg=12, w=WW, gap=0.0, soft=False):
    """'or': colors take turns along the wire."""
    if soft:            # colors blend into each other
        L = arclen(pts); s = ""
        def mix(a, b, t):
            ha = [int(a[i:i+2], 16) for i in (1, 3, 5)]; hb = [int(b[i:i+2], 16) for i in (1, 3, 5)]
            return "#" + "".join(f"{round(x + (y - x) * t):02x}" for x, y in zip(ha, hb))
        for j in range(1, len(pts)):
            ph = (L[j] / (seg * len(colors))) % 1.0 * len(colors); i = int(ph); t = ph - i
            t = 0.5 - 0.5 * math.cos(math.pi * min(1, max(0, (t - 0.5) * 2 + 0.5)))
            c = mix(colors[i % len(colors)], colors[(i + 1) % len(colors)], t)
            s += line(pts[j-1:j+1], c, w, cap="butt")
        return s
    k = len(colors); s = ""
    for i, c in enumerate(colors):
        dash = f'stroke-dasharray="{seg - gap} {seg * (k - 1) + gap}" stroke-dashoffset="{-seg * i}"'
        s += line(pts, c, w, extra=dash, cap="butt")
    return s

def plain(pts, color=PAPER, w=WW):
    return line(pts, color, w)

# ---------- mapping marks (drawn around a type cue) ----------
def m_core(base, pts, c, v):          return base(pts, 7.5) + line(pts, c, 2.6, op=VIRT if v else 1)
def m_border(base, pts, c, v):        return line(pts, c, WW + 6, op=VIRT if v else 1) + base(pts, WW)
def m_tube(base, pts, c, v):          return line(pts, PAPER, 10) + line(pts, "#fff", 6.4) + line(pts, c, 2.6, op=VIRT if v else 1)
def m_companion(base, pts, c, v):     return base(pts, WW) + line(pts, c, 2, off=8, op=VIRT if v else 1)
def m_rider(base, pts, c, v):
    s = base(pts, WW) + line(pts, c, 3, off=12, op=VIRT if v else 1)
    for p in (pts[0], pts[-1]):
        s += f'<circle cx="{p[0]-p[3]*12:.1f}" cy="{p[1]+p[2]*12:.1f}" r="3.2" fill="#fff" stroke="{c}" stroke-width="1.6" opacity="{VIRT if v else 1}"/>'
    return s
def m_beads(base, pts, c, v):
    s = base(pts, WW)
    for p in every(pts, 22, 12):
        s += f'<circle cx="{p[0]:.1f}" cy="{p[1]:.1f}" r="3.6" fill="{"#fff" if v else c}" stroke="{c}" stroke-width="1.6"/>'
    return s
def m_ticks(base, pts, c, v):
    s = base(pts, WW)
    for p in every(pts, 12, 6):
        nx, ny = -p[3], p[2]
        s += f'<line x1="{p[0]-nx*6:.1f}" y1="{p[1]-ny*6:.1f}" x2="{p[0]+nx*6:.1f}" y2="{p[1]+ny*6:.1f}" stroke="{c}" stroke-width="1.6" opacity="{VIRT if v else 1}"/>'
    return s
def m_chevrons(base, pts, c, v):
    s = base(pts, WW)
    for p in every(pts, 24, 14):
        tx, ty, nx, ny = p[2], p[3], -p[3], p[2]
        a = (p[0]-tx*4+nx*5, p[1]-ty*4+ny*5); b = (p[0]+tx*3, p[1]+ty*3); d = (p[0]-tx*4-nx*5, p[1]-ty*4-ny*5)
        s += f'<polyline points="{a[0]:.1f},{a[1]:.1f} {b[0]:.1f},{b[1]:.1f} {d[0]:.1f},{d[1]:.1f}" fill="none" stroke="{c}" stroke-width="2" stroke-linecap="round" opacity="{VIRT if v else 1}"/>'
    return s
def m_glow(base, pts, c, v):          return line(pts, c, 18, op=0.2 if v else 0.42, extra='filter="url(#blur)"') + base(pts, WW)
def m_edge(base, pts, c, v):          return base(pts, WW + 1.6) + line(pts, c, 2, off=3.4, op=VIRT if v else 1)
def m_rails(base, pts, c, v):         return line(pts, PAPER, 2.4, off=-5) + line(pts, PAPER, 2.4, off=5) + line(pts, c, 4, op=VIRT if v else 1)
def m_sleeves(base, pts, c, v):
    n = len(pts)
    return base(pts, WW) + line(pts[4:16], c, WW + 6, op=VIRT if v else 1) + line(pts[n-17:n-5], c, WW + 6, op=VIRT if v else 1)
def m_ribbon(base, pts, c, v):        return line(pts, c, 9, off=6, op=0.17 if v else 0.36) + base(pts, WW)
def m_dotted(base, pts, c, v):        return base(pts, WW) + line(pts, c, 2.6, off=8, op=VIRT if v else 1, extra='stroke-dasharray="0.1 5"')
def m_wave(base, pts, c, v):
    L = arclen(pts)
    out = [(p[0]-p[3]*(10+2.2*math.sin(L[i]/4)), p[1]+p[2]*(10+2.2*math.sin(L[i]/4))) for i, p in enumerate(pts)]
    return base(pts, WW) + f'<polyline points="{" ".join(f"{x:.1f},{y:.1f}" for x, y in out)}" fill="none" stroke="{c}" stroke-width="1.6" opacity="{VIRT if v else 1}"/>'

MAPS = [  # (original number, name, fn, note)
    (1, "Middle stripe", m_core, "A thin core inside the wire in the attribute's color."),
    (2, "Outer border", m_border, "A casing in the attribute's color around the set wire."),
    (3, "Hollow tube", m_tube, "Outline = the set, core = the attribute."),
    (4, "Companion line", m_companion, "A thinner wire riding beside the main one."),
    (5, "Rider with ports", m_rider, "A companion with its own end ports: tappable on its own."),
    (6, "Beads", m_beads, "Dots along the wire; hollow when virtual."),
    (7, "Railway ticks", m_ticks, "Short cross-ticks along the wire."),
    (8, "Chevrons", m_chevrons, "Arrowheads in the attribute's color; also shows direction."),
    (10, "Glow", m_glow, "A soft halo in the attribute's color. Fainter when virtual."),
    (11, "Edge line", m_edge, "One edge of the wire painted, like a lane marking."),
    (12, "Double rail", m_rails, "The set becomes two rails; the attribute fills the track."),
    (16, "Sleeves", m_sleeves, "Short colored sleeves near both ends, like heat-shrink."),
    (17, "Ribbon", m_ribbon, "A flat translucent band under one side of the wire."),
    (18, "Dotted companion", m_dotted, "Companion as a dotted line (close to existing dash styles)."),
    (19, "Wavy companion", m_wave, "A wavy line beside the wire."),
]

# ---------- drawing helpers ----------
def wrap(t, n=47):
    out, ln = [], ""
    for w in t.split():
        if len(ln) + len(w) + 1 > n: out.append(ln); ln = w
        else: ln = (ln + " " + w).strip()
    return out + [ln]

def esc(t): return t.replace("&", "&amp;").replace("<", "&lt;")

def cell(x, y, h, title, note, rows):
    """rows: list of (label, svg-producing fn(pts))"""
    s = [f'<g transform="translate({x} {y})">',
         f'<rect x="8" y="6" width="{CW-16}" height="{h-12}" rx="10" fill="{CANVAS}" stroke="#dfe3dd"/>',
         f'<text x="22" y="29" font-size="13.5" font-weight="700" fill="#111827">{esc(title)}</text>']
    for k, t in enumerate(wrap(note)[:2]):
        s.append(f'<text x="22" y="{46 + 13*k}" font-size="10.5" fill="#6b7280">{esc(t)}</text>')
    for r, (label, fn) in enumerate(rows):
        yy = 92 + r * 40
        s.append(f'<text x="22" y="{yy - 8}" font-size="9.5" fill="#8a918c">{esc(label)}</text>')
        s.append(fn(bez(40, yy)))
    s.append("</g>")
    return "\n".join(s)

def section(y, title, sub):
    return (f'<text x="18" y="{y}" font-size="17" font-weight="700" fill="#111827">{esc(title)}</text>'
            f'<text x="18" y="{y + 20}" font-size="12" fill="#6b7280">{esc(sub)}</text>')

def chip(x, y, c, label):
    return (f'<rect x="{x}" y="{y-9}" width="14" height="10" rx="2" fill="{c}"/>'
            f'<text x="{x+19}y" y="{y}" font-size="11.5" fill="#374151">{esc(label)}</text>').replace(f'{x+19}y', f'{x+19}')

parts, Y = [], 0
Wd = COLS * CW
# header
parts.append('<text x="18" y="32" font-size="19" font-weight="700" fill="#111827">Wire cues, round 2</text>')
lx = 18
for c, lab in ((PAPER, "Paper"), (PERSON, "Person"), (ASC, "AuthorStatedContribution"), (ABSTRACT, "theAbstract (stored attribute)"), (F1, "F1's template (virtual, by its node)")):
    parts.append(chip(lx, 56, c, lab)); lx += 34 + 7 * len(lab)
Y = 84

# A. mapping designs
parts.append(section(Y + 18, "A. One mapping on a set wire, colored by attribute",
                     "Each cell: plain Set[Paper] · with stored theAbstract · with F1's virtual template (translucent or hollow)."))
Y += 40
CH = 210
for i, (num, name, fn, note) in enumerate(MAPS):
    rows = [("Set[Paper]", lambda p: plain(p)),
            ("+ theAbstract (stored)", lambda p, fn=fn: fn(lambda q, w: plain(q, PAPER, w), p, ABSTRACT, False)),
            ("+ F1 template (virtual)", lambda p, fn=fn: fn(lambda q, w: plain(q, PAPER, w), p, F1, True))]
    parts.append(cell((i % COLS) * CW, Y + (i // COLS) * CH, CH, f"{num}. {name}", note, rows))
Y += math.ceil(len(MAPS) / COLS) * CH + 16

# B. type cues
parts.append(section(Y + 18, "B. What the set is: product, and, or",
                     "The × twist is what FlowM draws today (twistPaths, 2 or 3 strands). 'and' and 'or' are proposals."))
Y += 40
B = [
    ("T × T: twist (current)", "Two strands wound round each other; front halves pass over a canvas gap.",
     [("Paper × Person", lambda p: twist(p, [PAPER, PERSON])),
      ("Paper × Paper", lambda p: twist(p, [PAPER, PAPER])),
      ("Paper × AuthorStatedContribution", lambda p: twist(p, [PAPER, ASC]))]),
    ("T × T × T: three strands (current)", "twistPaths with k = 3: strands a third of a turn apart.",
     [("Paper × Person × ASC", lambda p: twist(p, [PAPER, PERSON, ASC])),
      ("Paper × Paper × Paper", lambda p: twist(p, [PAPER, PAPER, PAPER])),
      ("Person × Person × Paper", lambda p: twist(p, [PERSON, PERSON, PAPER]))]),
    ("T and T: half-and-half", "The wire split lengthwise, one lane per component: an item that is both.",
     [("Paper and Person", lambda p: split(p, [PAPER, PERSON])),
      ("Paper and Person, with a seam", lambda p: split(p, [PAPER, PERSON], seam=True)),
      ("Paper and Person and ASC", lambda p: split(p, [PAPER, PERSON, ASC], w=8.4))]),
    ("T or T: alternating", "Colors take turns along the wire: each item is one or the other.",
     [("Paper or Person, long turns", lambda p: alternate(p, [PAPER, PERSON], seg=14)),
      ("Paper or Person, short turns", lambda p: alternate(p, [PAPER, PERSON], seg=6)),
      ("Paper or Person or ASC", lambda p: alternate(p, [PAPER, PERSON, ASC], seg=10))]),
    ("T or T: softer versions", "Ways to alternate without reading as a dashed wire.",
     [("blended turns", lambda p: alternate(p, [PAPER, PERSON], seg=16, soft=True)),
      ("turns with a hairline between", lambda p: alternate(p, [PAPER, PERSON], seg=14, gap=1.2)),
      ("long turns, wider wire", lambda p: alternate(p, [PAPER, PERSON], seg=22, w=6))]),
]
CHB = 210
for i, (t, n, rows) in enumerate(B):
    parts.append(cell(i * CW, Y, CHB, t, n, rows))
Y += CHB + 16

# C. combinations
parts.append(section(Y + 18, "C. Together: a mapping riding on each kind of set",
                     "Glow (your favorite so far), companion line and outer border, each over a product, an 'and' and an 'or'."))
Y += 40
bases = [("Paper × Person", lambda q, w: twist(q, [PAPER, PERSON], w)),
         ("Paper and Person", lambda q, w: split(q, [PAPER, PERSON], w=max(7, w))),
         ("Paper or Person", lambda q, w: alternate(q, [PAPER, PERSON], seg=14, w=w))]
combos = [("Glow", m_glow), ("Companion line", m_companion), ("Outer border", m_border),
          ("Glow, virtual", m_glow), ("Edge line", m_edge)]
for i, (name, fn) in enumerate(combos):
    v = "virtual" in name
    rows = [(f"{bl} + {'F1 (virtual)' if v else 'theAbstract'}", lambda p, b=b, fn=fn, v=v: fn(b, p, F1 if v else ABSTRACT, v)) for bl, b in bases]
    parts.append(cell(i * CW, Y, CHB, name, "theAbstract riding on each kind of set wire." if not v else "F1's template (virtual) riding on each.", rows))
Y += CHB + 10

svg = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{Wd}" height="{Y}" viewBox="0 0 {Wd} {Y}" font-family="system-ui,-apple-system,Segoe UI,sans-serif">',
       '<defs><filter id="blur" x="-20%" y="-60%" width="140%" height="220%"><feGaussianBlur stdDeviation="3"/></filter></defs>',
       f'<rect width="{Wd}" height="{Y}" fill="#ffffff"/>'] + parts + ["</svg>"]
open(OUT, "w").write("\n".join(svg))
print(Wd, Y)

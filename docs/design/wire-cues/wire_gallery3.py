"""Gallery 3: ideas for the part-whole cue, whole ▹ part (Paper ▹ AuthorStatedContribution)."""
import os
HERE = os.path.dirname(os.path.abspath(__file__))
import math, sys
sys.path.insert(0, HERE)
import wire_gallery2 as g                       # geometry, twist, split, alternate (regenerates gallery 2 harmlessly)

OUT = os.path.join(HERE, "wire-gallery-3.svg")
CANVAS, PAPER, PERSON, ASC = g.CANVAS, g.PAPER, g.PERSON, g.ASC
QUOTE = "#3d7d4a"                               # FlowM's --grain-1, for a third level (VerbatimFromPaper)
WW, COLS, CW = g.WW, 5, 290
line, arclen, every = g.line, g.arclen, g.every

def pl(ps): return " ".join(f"{a:.1f},{b:.1f}" for a, b in ps)

# Each design: fn(pts, cs) where cs = [whole, ..., part] (outermost whole first, the unit of analysis last)
def sheath(pts, cs):
    s = ""
    for i, c in enumerate(cs):
        s += line(pts, c, WW + 2 + 4.5 * (len(cs) - 1 - i))
    return s

def vine(pts, cs):
    """The part runs straight; each whole is a thinner strand wound round it (an asymmetric twist)."""
    s = line(pts, cs[-1], WW + 0.6)
    L = arclen(pts)
    for k, c in enumerate(reversed(cs[:-1])):
        amp, per = 5.5 + 2.5 * k, 26 + 10 * k
        back, front, cur = [], [], None
        for j, (x, y, tx, ty) in enumerate(pts):
            th = 2 * math.pi * L[j] / per; fade = max(0, min(1, L[j] / 14, (L[-1] - L[j]) / 18))
            o = amp * math.sin(th) * fade; q = (x - ty * o, y + tx * o); f = math.cos(th) >= 0
            if cur is None or cur[0] != f:
                if cur: cur[1].append(q)
                cur = (f, [q]); (front if f else back).append(cur[1])
            else: cur[1].append(q)
        s = "".join(f'<polyline points="{pl(b)}" fill="none" stroke="{c}" stroke-width="1.8"/>' for b in back) + s
        s += "".join(f'<polyline points="{pl(f)}" fill="none" stroke="{c}" stroke-width="1.8"/>' for f in front)
    return s

def tether(pts, cs):
    s = line(pts, cs[-1], WW + 0.6)
    for k, c in enumerate(reversed(cs[:-1])):
        s += line(pts, c, 1.4, off=6 + 4 * k)
    return s

GID = [0]
def gradient(pts, cs):
    """Whole at the source, part at the end: the wire reads from whole down to part."""
    GID[0] += 1; gid = f"gr{GID[0]}"
    stops = "".join(f'<stop offset="{i/(len(cs)-1):.2f}" stop-color="{c}"/>' for i, c in enumerate(cs))
    x0, x1 = pts[0][0], pts[-1][0]
    return (f'<linearGradient id="{gid}" gradientUnits="userSpaceOnUse" x1="{x0:.1f}" y1="0" x2="{x1:.1f}" y2="0">{stops}</linearGradient>'
            + line(pts, f"url(#{gid})", WW + 0.6))

def handoff(pts, cs):
    """Each level holds the wire for a stretch, then hands it on at a small knot; the part has the last, longest stretch."""
    n = len(pts); cuts = [0] + [int(n * (0.22 + 0.16 * i)) for i in range(len(cs) - 1)] + [n - 1]
    s = ""
    for i, c in enumerate(cs):
        s += line(pts[cuts[i]:cuts[i + 1] + 1], c, WW + 0.6, cap="butt")
    for i in range(1, len(cs)):
        p = pts[cuts[i]]; s += f'<circle cx="{p[0]:.1f}" cy="{p[1]:.1f}" r="4.2" fill="{cs[i-1]}" stroke="{CANVAS}" stroke-width="1.4"/>'
    return s

def fishbone(pts, cs):
    """The whole is the spine; parts branch off it as ribs, leaning with the flow."""
    s = line(pts, cs[0], 2.6)
    for k, p in enumerate(every(pts, 14, 10)):
        tx, ty, nx, ny = p[2], p[3], -p[3], p[2]
        side = 1 if k % 2 else -1
        e = (p[0] + tx * 5 + nx * 7 * side, p[1] + ty * 5 + ny * 7 * side)
        s += f'<line x1="{p[0]:.1f}" y1="{p[1]:.1f}" x2="{e[0]:.1f}" y2="{e[1]:.1f}" stroke="{cs[1]}" stroke-width="2.4" stroke-linecap="round"/>'
        if len(cs) > 2:
            s += f'<circle cx="{e[0]:.1f}" cy="{e[1]:.1f}" r="2" fill="{cs[2]}"/>'
    return s

def necklace(pts, cs):
    """A thin string (the whole) with the parts threaded on it as pills."""
    s = line(pts, cs[0], 1.6)
    for p in every(pts, 20, 12):
        a = math.degrees(math.atan2(p[3], p[2]))
        s += f'<rect x="{p[0]-6:.1f}" y="{p[1]-3.2:.1f}" width="12" height="6.4" rx="3.2" fill="{cs[1]}" transform="rotate({a:.1f} {p[0]:.1f} {p[1]:.1f})"/>'
        if len(cs) > 2: s += f'<circle cx="{p[0]:.1f}" cy="{p[1]:.1f}" r="1.6" fill="{cs[2]}"/>'
    return s

def ladder(pts, cs):
    s = line(pts, cs[0], 1.8, off=-4.5) + line(pts, cs[0], 1.8, off=4.5)
    for k, p in enumerate(every(pts, 9, 6)):
        nx, ny = -p[3], p[2]; c = cs[1] if len(cs) < 3 or k % 3 else cs[2]
        s += f'<line x1="{p[0]-nx*4.5:.1f}" y1="{p[1]-ny*4.5:.1f}" x2="{p[0]+nx*4.5:.1f}" y2="{p[1]+ny*4.5:.1f}" stroke="{c}" stroke-width="2.2"/>'
    return s

def segmented(pts, cs):
    """The part's wire, divided by small notches in the whole's color, like perforations."""
    s = line(pts, cs[-1], WW + 0.6)
    for k, p in enumerate(every(pts, 18, 12)):
        nx, ny = -p[3], p[2]; c = cs[0] if len(cs) < 3 or k % 2 == 0 else cs[1]
        s += f'<line x1="{p[0]-nx*4.6:.1f}" y1="{p[1]-ny*4.6:.1f}" x2="{p[0]+nx*4.6:.1f}" y2="{p[1]+ny*4.6:.1f}" stroke="{c}" stroke-width="3"/>'
    return s

def shadow(pts, cs):
    """The part rides on top; the whole is its offset shadow underneath (depth = 'inside')."""
    s = ""
    for i, c in enumerate(cs[:-1]):
        d = 3.2 * (len(cs) - 1 - i)
        s += line([(x + d, y + d, tx, ty) for x, y, tx, ty in pts], c, WW + 0.6)
    return s + line(pts, cs[-1], WW + 0.6)

def collars(pts, cs):
    """The part's wire, with rings (collars) of the whole's color around it at intervals."""
    s = line(pts, cs[-1], WW + 0.6)
    for k, p in enumerate(every(pts, 30, 18)):
        seg = [q for q in pts if math.hypot(q[0] - p[0], q[1] - p[1]) < 3.2]
        if len(seg) > 1:
            s += line(seg, cs[0], WW + 4.5, cap="butt")
            if len(cs) > 2: s += line(seg, cs[1], WW + 1.5, cap="butt")
    return s

def peel(pts, cs):
    """Leaves the source as the whole, and the part peels off it and runs beside it as the main strand."""
    n = len(pts); L = arclen(pts); s = ""
    for i, c in enumerate(cs):
        w = WW + 0.6 if i == len(cs) - 1 else 1.8
        off = [(-3.2 * (len(cs) - 1 - i)) * min(1, l / 40) for l in L]
        s += f'<polyline points="{pl([(x - ty * o, y + tx * o) for (x, y, tx, ty), o in zip(pts, off)])}" fill="none" stroke="{c}" stroke-width="{w}" stroke-linecap="round"/>'
    return s

def taper(pts, cs):
    """Wide in the whole's color at the source, narrowing into the part's color."""
    L = arclen(pts); left, right = [], []
    for j, (x, y, tx, ty) in enumerate(pts):
        h = (WW + 7 * (1 - L[j] / L[-1]) ** 1.5 + 0.6) / 2
        left.append((x - ty * h, y + tx * h)); right.append((x + ty * h, y - tx * h))
    poly = pl(left + right[::-1])
    s = f'<polygon points="{poly}" fill="{cs[0]}"/>'
    if len(cs) > 2: s += line(pts[: len(pts) * 2 // 3], cs[1], WW + 1.4)
    return s + line(pts, cs[-1], WW - 0.6)

def inset(pts, cs):
    """A short stub of the whole's color drawn inside the part's wire near the source: the part, begun in the whole."""
    n = len(pts)
    s = line(pts, cs[-1], WW + 2.4)
    for i, c in enumerate(cs[:-1]):
        s += line(pts[2:int(n * (0.42 - 0.12 * i))], c, 2.2 - 0.6 * i)
    return s

def nested_ring(pts, cs):
    """The part's wire, with a 'whole ⊃ part' marker (concentric rings) every so often."""
    s = line(pts, cs[-1], WW + 0.6)
    for p in every(pts, 52, 26):
        for i, c in enumerate(cs):
            r = 6.4 - 2.2 * i
            s += f'<circle cx="{p[0]:.1f}" cy="{p[1]:.1f}" r="{r:.1f}" fill="{c}" stroke="{CANVAS}" stroke-width="1"/>'
    return s

DESIGNS = [
    ("Sheath", sheath, "The whole is a casing; the part is the core. Clashes with the Border and Middle-stripe mapping designs."),
    ("Vine", vine, "The part runs straight; the whole is a thin strand wound round it. An uneven twist, so kin to × but different."),
    ("Tether", tether, "The part's wire, with a hairline of the whole beside it. Clashes with the Companion mapping design."),
    ("Gradient", gradient, "Starts in the whole's color and fades into the part's: reads from the whole down to the part."),
    ("Hand-off", handoff, "The whole holds the wire for a stretch, then hands it to the part at a knot."),
    ("Fishbone", fishbone, "The whole is the spine; the parts branch off it as ribs."),
    ("Necklace", necklace, "A thin string (the whole) with the parts threaded on it as pills."),
    ("Ladder", ladder, "The whole as two rails; the parts are the rungs."),
    ("Perforated", segmented, "The part's wire, divided by notches in the whole's color."),
    ("Shadow", shadow, "The part on top; the whole as its offset shadow beneath."),
    ("Collars", collars, "The part's wire, ringed by collars of the whole's color."),
    ("Peel", peel, "Leaves the source as the whole; the part peels off and runs beside it."),
    ("Taper", taper, "Wide in the whole's color at the source, narrowing into the part."),
    ("Inset start", inset, "The part's wire, with the whole's color drawn inside it near the source only."),
    ("Nested rings", nested_ring, "The part's wire, with concentric 'whole ⊃ part' markers along it."),
]

def wrap(t, n=47):
    out, ln = [], ""
    for w in t.split():
        if len(ln) + len(w) + 1 > n: out.append(ln); ln = w
        else: ln = (ln + " " + w).strip()
    return out + [ln]

def esc(t): return t.replace("&", "&amp;").replace("<", "&lt;")

def cell(x, y, h, title, note, rows, small=None):
    s = [f'<g transform="translate({x} {y})">',
         f'<rect x="8" y="6" width="{CW-16}" height="{h-12}" rx="10" fill="{CANVAS}" stroke="#dfe3dd"/>',
         f'<text x="22" y="29" font-size="13.5" font-weight="700" fill="#111827">{esc(title)}</text>']
    for k, t in enumerate(wrap(note)[:3]):
        s.append(f'<text x="22" y="{46 + 13*k}" font-size="10.5" fill="#6b7280">{esc(t)}</text>')
    for r, (label, fn) in enumerate(rows):
        yy = 104 + r * 40
        s.append(f'<text x="22" y="{yy - 8}" font-size="9.5" fill="#8a918c">{esc(label)}</text>')
        s.append(fn(g.bez(40, yy)))
    if small:            # the same wires at 35%, as when the flow is zoomed out
        yy = 104 + len(rows) * 40
        s.append(f'<text x="22" y="{yy - 8}" font-size="9.5" fill="#8a918c">zoomed out (35%): ▹ · × · plain</text>')
        for k, fn in enumerate(small):
            s.append(f'<g transform="translate({40 + k * 80} {yy}) scale(0.35)">{fn(g.bez(0, 0))}</g>')
    s.append("</g>")
    return "\n".join(s)

parts = []
Wd = COLS * CW
parts.append('<text x="18" y="32" font-size="19" font-weight="700" fill="#111827">The part-whole cue: whole ▹ part</text>')
parts.append('<text x="18" y="52" font-size="12" fill="#6b7280">Each cell: Paper ▹ AuthorStatedContribution · Paper ▹ ASC ▹ Quote (three levels) · then at 35% zoom beside a × twist and a plain wire, to check they stay apart.</text>')
lx = 18
for c, lab in ((PAPER, "Paper (whole)"), (ASC, "AuthorStatedContribution (part)"), (QUOTE, "Quote (part of the part)"), (PERSON, "Person (for the × comparison)")):
    parts.append(f'<rect x="{lx}" y="66" width="14" height="10" rx="2" fill="{c}"/><text x="{lx+19}" y="75" font-size="11.5" fill="#374151">{esc(lab)}</text>')
    lx += 34 + 7 * len(lab)
Y, CH = 92, 210
for i, (name, fn, note) in enumerate(DESIGNS):
    rows = [("Paper ▹ ASC", lambda p, fn=fn: fn(p, [PAPER, ASC])),
            ("Paper ▹ ASC ▹ Quote", lambda p, fn=fn: fn(p, [PAPER, ASC, QUOTE]))]
    small = [lambda p, fn=fn: fn(p, [PAPER, ASC]), lambda p: g.twist(p, [PAPER, PERSON]), lambda p: g.line(p, PAPER, WW)]
    parts.append(cell((i % COLS) * CW, Y + (i // COLS) * CH, CH, f"{i+1}. {name}", note, rows, small))
Y += math.ceil(len(DESIGNS) / COLS) * CH + 10

# reference: the settled cues
parts.append('<text x="18" y="{0}" font-size="15" font-weight="700" fill="#111827">For reference: the settled cues</text>'.format(Y + 18))
Y += 30
ref = [("plain", lambda p: g.line(p, PAPER, WW)), ("T and T (split)", lambda p: g.split(p, [PAPER, PERSON])),
       ("T or T (long turns)", lambda p: g.alternate(p, [PAPER, PERSON], seg=14)), ("T × T (twist)", lambda p: g.twist(p, [PAPER, PERSON])),
       ("T × T × T", lambda p: g.twist(p, [PAPER, PERSON, ASC]))]
for i, (lab, fn) in enumerate(ref):
    parts.append(f'<g transform="translate({i*CW} {Y})"><rect x="8" y="0" width="{CW-16}" height="64" rx="10" fill="{CANVAS}" stroke="#dfe3dd"/>'
                 f'<text x="22" y="20" font-size="11" fill="#374151" font-weight="600">{esc(lab)}</text>{fn(g.bez(40, 32))}</g>')
Y += 76

svg = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{Wd}" height="{Y}" viewBox="0 0 {Wd} {Y}" font-family="system-ui,-apple-system,Segoe UI,sans-serif">',
       f'<rect width="{Wd}" height="{Y}" fill="#ffffff"/>'] + parts + ["</svg>"]
open(OUT, "w").write("\n".join(svg))
print(Wd, Y)

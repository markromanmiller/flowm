"""Grid: the 15 mapping designs (rows) × the settled set cues (columns: plain, and, or, ×, ▹). One wire per cell."""
import os
HERE = os.path.dirname(os.path.abspath(__file__))
import math, sys
sys.path.insert(0, HERE)
import wire_gallery2 as g

OUT = os.path.join(HERE, "wire-grid-2.svg")
CANVAS, PAPER, PERSON, ASC, ATTR = g.CANVAS, g.PAPER, g.PERSON, g.ASC, g.ABSTRACT
WW = g.WW
line = g.line

def shift(pts, o):
    return [(x - ty * o, y + tx * o, tx, ty) for x, y, tx, ty in pts]

def tether(pts, cs, w=WW):
    """▹ as chosen: the part's wire, with a hairline of the whole beside it."""
    return line(pts, cs[-1], w + 0.6) + line(pts, cs[0], 1.4, off=6)

BASES = [
    ("Set[Paper]", lambda q, w: g.line(q, PAPER, w)),
    ("Paper and Person", lambda q, w: g.split(q, [PAPER, PERSON], w=max(7, w))),
    ("Paper or Person", lambda q, w: g.alternate(q, [PAPER, PERSON], seg=14, w=w)),
    ("Paper × Person", lambda q, w: g.twist(q, [PAPER, PERSON], w)),
    ("Paper ▹ ASC", lambda q, w: tether(q, [PAPER, ASC], w)),
]

# The round-2 designs, rewritten so every part of the set wire comes from the base (the tube and rails used to
# hard-code Paper's color).
def m_tube(base, pts, c, v):  return base(pts, 10) + line(pts, "#fff", 6.4) + line(pts, c, 2.6)
def m_rails(base, pts, c, v): return base(shift(pts, -5), 2.4) + base(shift(pts, 5), 2.4) + line(pts, c, 4)

# Ribbon variants (17 is the original: one side, under the wire)
def m_rib_top(base, pts, c, v):   return base(pts, WW) + line(pts, c, 9, off=6, op=0.36)
def m_rib_full(base, pts, c, v):  return line(pts, c, 17, op=0.36) + base(pts, WW)
def m_rib_full_top(base, pts, c, v): return base(pts, WW) + line(pts, c, 17, op=0.3)

MAPS = [(n, name, {3: m_tube, 12: m_rails}.get(n, fn)) for n, name, fn, _ in g.MAPS if n not in (4, 5, 18, 19)]
i17 = next(i for i, m in enumerate(MAPS) if m[0] == 17)
MAPS[i17] = ("17", "Ribbon, one side, under", MAPS[i17][2])
MAPS[i17 + 1:i17 + 1] = [("17b", "Ribbon, one side, on top", m_rib_top),
                         ("17c", "Ribbon, both sides, under", m_rib_full),
                         ("17d", "Ribbon, both sides, on top", m_rib_full_top)]

CW, CH, LW, TOP = 232, 66, 230, 118
Wd, Hd = LW + CW * len(BASES) + 10, TOP + CH * len(MAPS) + 14
def esc(t): return t.replace("&", "&amp;").replace("<", "&lt;")

s = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{Wd}" height="{Hd}" viewBox="0 0 {Wd} {Hd}" font-family="system-ui,-apple-system,Segoe UI,sans-serif">',
     '<defs><filter id="blur" x="-20%" y="-60%" width="140%" height="220%"><feGaussianBlur stdDeviation="3"/></filter></defs>',
     f'<rect width="{Wd}" height="{Hd}" fill="#fff"/>',
     '<text x="18" y="32" font-size="19" font-weight="700" fill="#111827">Mapping designs × set cues</text>',
     '<text x="18" y="52" font-size="12" fill="#6b7280">Rows: how a stored attribute rides on the wire (violet). Columns: what the set is. ▹ is Tether: the part\'s wire with a hairline of the whole.</text>']
lx = 18
for c, lab in ((PAPER, "Paper"), (PERSON, "Person"), (ASC, "AuthorStatedContribution"), (ATTR, "the attribute")):
    s.append(f'<rect x="{lx}" y="64" width="14" height="10" rx="2" fill="{c}"/><text x="{lx+19}" y="73" font-size="11.5" fill="#374151">{esc(lab)}</text>')
    lx += 34 + 7 * len(lab)
for j, (lab, _) in enumerate(BASES):
    s.append(f'<text x="{LW + j*CW + CW/2:.0f}" y="{TOP - 10}" font-size="12.5" font-weight="700" fill="#111827" text-anchor="middle">{esc(lab)}</text>')
for i, (num, name, fn) in enumerate(MAPS):
    y = TOP + i * CH
    s.append(f'<rect x="8" y="{y + 3}" width="{Wd - 16}" height="{CH - 6}" rx="8" fill="{CANVAS if i % 2 == 0 else "#eef1ec"}"/>')
    s.append(f'<text x="22" y="{y + CH/2 + 4:.0f}" font-size="12.5" font-weight="600" fill="#111827">{num}. {esc(name)}</text>')
    for j, (_, base) in enumerate(BASES):
        pts = g.bez(LW + j * CW + 18, y + CH / 2 - 11, dx=CW - 40, dy=22)
        s.append(fn(base, pts, ATTR, False))
s.append("</svg>")
open(OUT, "w").write("\n".join(s))
print(Wd, Hd)

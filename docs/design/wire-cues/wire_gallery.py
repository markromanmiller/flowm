"""Generate a gallery of ways to draw a set wire that carries attribute 'paint' (mappings) beside it."""
import os
HERE = os.path.dirname(os.path.abspath(__file__))
import math

W_CELL, H_CELL, COLS = 290, 250, 5
T = "#3b82f6"          # domain component (Paper)
STR = "#16a34a"        # value type Str
OPT = "#f59e0b"        # value type option item
VIRT = 0.4             # opacity of a virtual (computed) mapping's mark
WW = 5                 # main wire width

def bez(p0, p1, p2, p3, n=90):
    pts = []
    for i in range(n + 1):
        t = i / n; u = 1 - t
        x = u**3*p0[0] + 3*u*u*t*p1[0] + 3*u*t*t*p2[0] + t**3*p3[0]
        y = u**3*p0[1] + 3*u*u*t*p1[1] + 3*u*t*t*p2[1] + t**3*p3[1]
        dx = 3*u*u*(p1[0]-p0[0]) + 6*u*t*(p2[0]-p1[0]) + 3*t*t*(p3[0]-p2[0])
        dy = 3*u*u*(p1[1]-p0[1]) + 6*u*t*(p2[1]-p1[1]) + 3*t*t*(p3[1]-p2[1])
        L = math.hypot(dx, dy) or 1
        pts.append((x, y, dx/L, dy/L))
    return pts

def wire(x, y):
    a, b = (x, y), (x + 210, y + 26)
    return bez(a, (a[0] + 90, a[1]), (b[0] - 90, b[1]), b)

def pl(pts, off=0.0):
    return " ".join(f"{px - ty*off:.1f},{py + tx*off:.1f}" for px, py, tx, ty in pts)

def line(pts, color, w, off=0.0, op=1.0, extra=""):
    return f'<polyline points="{pl(pts, off)}" fill="none" stroke="{color}" stroke-width="{w}" stroke-linecap="round" stroke-linejoin="round" opacity="{op}" {extra}/>'

def main(pts, w=WW, color=T, op=1.0):
    return line(pts, color, w, op=op)

def arclen(pts):
    s, out = 0.0, [0.0]
    for i in range(1, len(pts)):
        s += math.hypot(pts[i][0]-pts[i-1][0], pts[i][1]-pts[i-1][1]); out.append(s)
    return out

def every(pts, step, start=8):
    """Points spaced `step` apart along the curve."""
    L = arclen(pts); out, nxt = [], start
    for i, s in enumerate(L):
        if s >= nxt and s <= L[-1] - 6:
            out.append(pts[i]); nxt += step
    return out

# Each design: f(pts, coats) -> svg, where coats is a list of (color, virtual?)
def d_core(pts, coats):
    s = main(pts, 9 if len(coats) > 1 else 8)
    if len(coats) == 1:
        c, v = coats[0]; s += line(pts, c, 3, op=VIRT if v else 1)
    else:
        for (c, v), o in zip(coats, (-1.8, 1.8)): s += line(pts, c, 2.2, off=o, op=VIRT if v else 1)
    return s

def d_border(pts, coats):
    s = ""
    if coats:
        c, v = coats[0]; s += line(pts, c, WW + 6, op=VIRT if v else 1)
        if len(coats) > 1: s = line(pts, coats[1][0], WW + 11, op=VIRT if coats[1][1] else 1) + s
    return s + main(pts)

def d_tube(pts, coats):
    if not coats: return main(pts)
    s = line(pts, T, 11) + line(pts, "#fff", 7)
    if len(coats) == 1:
        c, v = coats[0]; s += line(pts, c, 3, op=VIRT if v else 1)
    else:
        for (c, v), o in zip(coats, (-1.6, 1.6)): s += line(pts, c, 2, off=o, op=VIRT if v else 1)
    return s

def d_companion(pts, coats, gap=6, w=2):
    s = main(pts)
    for k, (c, v) in enumerate(coats):
        s += line(pts, c, w, off=gap + k * (w + 3), op=VIRT if v else 1)
    return s

def d_rider(pts, coats):
    s = main(pts)
    for k, (c, v) in enumerate(coats):
        o = 11 + k * 7
        s += line(pts, c, 3, off=o, op=VIRT if v else 1)
        a, b = pts[0], pts[-1]
        for p in (a, b):
            s += f'<circle cx="{p[0]-p[3]*o:.1f}" cy="{p[1]+p[2]*o:.1f}" r="3.2" fill="#fff" stroke="{c}" stroke-width="1.6" opacity="{VIRT if v else 1}"/>'
    return s

def d_beads(pts, coats):
    s = main(pts)
    for k, (c, v) in enumerate(coats):
        for p in every(pts, 22, 10 + k * 11):
            s += (f'<circle cx="{p[0]:.1f}" cy="{p[1]:.1f}" r="3.6" fill="{"#fff" if v else c}" stroke="{c}" stroke-width="1.6"/>')
    return s

def d_ticks(pts, coats):
    s = main(pts)
    for k, (c, v) in enumerate(coats):
        for p in every(pts, 12, 6 + k * 6):
            nx, ny = -p[3], p[2]
            s += f'<line x1="{p[0]-nx*6:.1f}" y1="{p[1]-ny*6:.1f}" x2="{p[0]+nx*6:.1f}" y2="{p[1]+ny*6:.1f}" stroke="{c}" stroke-width="1.6" opacity="{VIRT if v else 1}"/>'
    return s

def d_chevrons(pts, coats):
    s = main(pts)
    for k, (c, v) in enumerate(coats):
        for p in every(pts, 24, 14 + k * 12):
            tx, ty, nx, ny = p[2], p[3], -p[3], p[2]
            a = (p[0] - tx*4 + nx*5, p[1] - ty*4 + ny*5); b = (p[0] + tx*3, p[1] + ty*3); d = (p[0] - tx*4 - nx*5, p[1] - ty*4 - ny*5)
            s += f'<polyline points="{a[0]:.1f},{a[1]:.1f} {b[0]:.1f},{b[1]:.1f} {d[0]:.1f},{d[1]:.1f}" fill="none" stroke="{c}" stroke-width="2" stroke-linecap="round" opacity="{VIRT if v else 1}"/>'
    return s

def d_helix(pts, coats):
    s = main(pts)
    for k, (c, v) in enumerate(coats):
        L = arclen(pts); ph = k * math.pi
        out = [(p[0] - p[3] * 5.5 * math.sin(L[i] / 7 + ph), p[1] + p[2] * 5.5 * math.sin(L[i] / 7 + ph)) for i, p in enumerate(pts)]
        s += f'<polyline points="{" ".join(f"{x:.1f},{y:.1f}" for x, y in out)}" fill="none" stroke="{c}" stroke-width="1.8" opacity="{VIRT if v else 1}"/>'
    return s

def d_glow(pts, coats):
    s = ""
    for k, (c, v) in enumerate(coats):
        s += line(pts, c, 16 + 8 * k, op=(0.18 if v else 0.38), extra='filter="url(#blur)"')
    return s + main(pts)

def d_edge(pts, coats):
    s = main(pts, WW + 1)
    for k, (c, v) in enumerate(coats):
        s += line(pts, c, 2, off=(3 if k == 0 else -3), op=VIRT if v else 1)
    return s

def d_rails(pts, coats):
    if not coats: return main(pts)
    s = line(pts, T, 2.4, off=-5) + line(pts, T, 2.4, off=5)
    for k, (c, v) in enumerate(coats):
        s += line(pts, c, 4 if len(coats) == 1 else 2.6, off=(0 if len(coats) == 1 else (-1.7 if k == 0 else 1.7)), op=VIRT if v else 1)
    return s

def d_width(pts, coats):
    w = WW + 4 * len(coats)
    if not coats: return main(pts)
    v = any(vv for _, vv in coats)
    return line(pts, T, w, op=0.5 if v else 1) + line(pts, T, WW)

def d_tag(pts, coats, names=("abstract", "M1")):
    s = main(pts)
    mid = pts[len(pts) // 2]
    xx = mid[0] - 40
    for k, (c, v) in enumerate(coats):
        nm = names[k]; w = 8 + 6.6 * len(nm)
        y = mid[1] - 22
        s += (f'<rect x="{xx:.1f}" y="{y:.1f}" width="{w:.1f}" height="15" rx="7.5" fill="{"#fff" if v else c}" stroke="{c}" stroke-width="1.4" {"stroke-dasharray=\'3 2\'" if v else ""}/>'
              f'<text x="{xx + w/2:.1f}" y="{y + 11:.1f}" font-size="10" text-anchor="middle" fill="{c if v else "#fff"}" font-family="ui-monospace,monospace">{nm}</text>')
        xx += w + 4
    return s

def d_glyph(pts, coats):
    s = main(pts)
    end = pts[-1]
    for k, (c, v) in enumerate(coats):
        g = "Aa" if c == STR else "◆"
        cx, cy = end[0] - 22 - k * 20, end[1] - 13
        s += (f'<rect x="{cx-9}" y="{cy-8}" width="18" height="15" rx="4" fill="{"#fff" if v else c}" stroke="{c}" stroke-width="1.3"/>'
              f'<text x="{cx}" y="{cy+3.5}" font-size="9.5" font-weight="700" text-anchor="middle" fill="{c if v else "#fff"}">{g}</text>')
    return s

def d_sleeve(pts, coats):
    s = main(pts)
    n = len(pts)
    for k, (c, v) in enumerate(coats):
        a = 4 + k * 13; seg = pts[a:a + 10]
        s += line(seg, c, WW + 6, op=VIRT if v else 1)
        seg2 = pts[n - 14 - k * 13: n - 4 - k * 13]
        s += line(seg2, c, WW + 6, op=VIRT if v else 1)
    return s + main(pts, 2, "#fff", 0.0)

def d_ribbon(pts, coats):
    s = ""
    for k, (c, v) in enumerate(coats):
        s += line(pts, c, 9, off=5 + k * 8, op=(0.16 if v else 0.35))
    return s + main(pts)

def d_dotted_companion(pts, coats):
    s = main(pts)
    for k, (c, v) in enumerate(coats):
        s += line(pts, c, 2.6, off=7 + k * 5, op=VIRT if v else 1, extra='stroke-dasharray="0.1 5"')
    return s

def d_shadow(pts, coats):
    s = ""
    for k, (c, v) in enumerate(coats):
        s += line([(x + 3 + 3*k, y + 3 + 3*k, tx, ty) for x, y, tx, ty in pts], c, WW, op=VIRT if v else 1)
    return s + main(pts)

def d_wave(pts, coats):
    s = main(pts)
    for k, (c, v) in enumerate(coats):
        L = arclen(pts); o = 9 + k * 6
        out = [(p[0] - p[3] * (o + 2.2 * math.sin(L[i] / 4)), p[1] + p[2] * (o + 2.2 * math.sin(L[i] / 4))) for i, p in enumerate(pts)]
        s += f'<polyline points="{" ".join(f"{x:.1f},{y:.1f}" for x, y in out)}" fill="none" stroke="{c}" stroke-width="1.6" opacity="{VIRT if v else 1}"/>'
    return s

def d_conductors(pts, coats):
    """A cable: the jacket is T; each coat is a colored conductor; a cut-away end shows them as dots."""
    if not coats: return main(pts)
    w = 10 + 2 * len(coats)
    s = line(pts, T, w) + line(pts, "#dbeafe", w - 4)
    offs = [0] if len(coats) == 1 else [-2.2, 2.2]
    for (c, v), o in zip(coats, offs):
        s += line(pts, c, 2.2, off=o, op=VIRT if v else 1)
    e = pts[-1]
    s += f'<circle cx="{e[0]+8:.1f}" cy="{e[1]:.1f}" r="{w/2+1:.1f}" fill="#fff" stroke="{T}" stroke-width="2"/>'
    for (c, v), o in zip(coats, offs):
        s += f'<circle cx="{e[0]+8:.1f}" cy="{e[1]+o*1.4:.1f}" r="2.4" fill="{c}" opacity="{VIRT if v else 1}"/>'
    return s

DESIGNS = [
    ("Middle stripe", d_core, "A thin core in the value type's color. Virtual: translucent core. Two coats: two cores."),
    ("Outer border", d_border, "Casing in the value type's color; the set stays the blue center. Virtual: translucent casing."),
    ("Hollow tube", d_tube, "Earlier mock: blue outline = T, core = V. Reads as a pipe carrying something."),
    ("Companion line", d_companion, "Your idea: a thinner wire riding beside the main one. Virtual: translucent."),
    ("Rider with ports", d_rider, "A companion set further off with its own little end ports: the 'more accessible' one, tappable on its own."),
    ("Beads", d_beads, "Dots along the wire. Stored: filled; virtual: hollow. Echoes 'balls', though they're not items."),
    ("Railway ticks", d_ticks, "Short cross-ticks. Clear at zoom-out; busy close up."),
    ("Chevrons", d_chevrons, "Arrowheads along the wire, in V's color: also shows direction."),
    ("Helix", d_helix, "A strand wound round the wire. Clashes with the twist planned for ×."),
    ("Glow", d_glow, "A soft halo in V's color. Very ambient; weak for telling Str from options."),
    ("Edge line", d_edge, "One side of the wire painted, like a lane marking. Two coats: both edges."),
    ("Double rail", d_rails, "The set becomes two rails; the coat fills the track between them."),
    ("Width step", d_width, "Painted wires are fatter (a lighter jacket). Says 'more here', not what."),
    ("Name tag", d_tag, "A pill at mid-wire naming the coat. Most explicit and tappable; adds text. Virtual: dashed outline."),
    ("End glyph", d_glyph, "A small type badge near the input port (Aa = Str, ◆ = option). Wire itself unchanged."),
    ("Sleeves", d_sleeve, "Short colored sleeves near both ends, like heat-shrink on a cable."),
    ("Ribbon", d_ribbon, "A flat translucent band under one side of the wire."),
    ("Dotted companion", d_dotted_companion, "Companion as a dotted line. Close to the dashes already used for order/off wires."),
    ("Wavy companion", d_wave, "A wavy line beside the wire: unlike any dash style in use."),
    ("Cable with conductors", d_conductors, "A jacket (T) with colored wires inside; the cut end shows one dot per coat."),
]

ROWS = [("Set[Paper]", []), ("+ theAbstract (stored Str)", [(STR, False)]),
        ("+ template (virtual Str)", [(STR, True)]), ("+ 2 coats: Str, M1 option", [(STR, False), (OPT, False)])]

def cell(i, name, fn, note):
    cx, cy = (i % COLS) * W_CELL, 70 + (i // COLS) * H_CELL
    s = [f'<g transform="translate({cx} {cy})">',
         f'<rect x="8" y="6" width="{W_CELL-16}" height="{H_CELL-12}" rx="10" fill="#fff" stroke="#e5e7eb"/>',
         f'<text x="22" y="30" font-size="13.5" font-weight="700" fill="#111827">{i+1}. {name}</text>']
    words, ln, lines = note.split(), "", []
    for w in words:
        if len(ln) + len(w) > 46: lines.append(ln); ln = w
        else: ln = (ln + " " + w).strip()
    lines.append(ln)
    for k, t in enumerate(lines[:3]):
        s.append(f'<text x="22" y="{47 + 13*k}" font-size="10.5" fill="#6b7280">{t.replace("&", "&amp;")}</text>')
    for r, (label, coats) in enumerate(ROWS):
        y = 100 + r * 37
        s.append(f'<text x="22" y="{y - 6}" font-size="9" fill="#9ca3af">{label}</text>')
        s.append(fn(wire(40, y), coats))
    s.append("</g>")
    return "\n".join(s)

rows_n = math.ceil(len(DESIGNS) / COLS)
Wd, Hd = COLS * W_CELL, 70 + rows_n * H_CELL + 10
out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{Wd}" height="{Hd}" viewBox="0 0 {Wd} {Hd}" font-family="system-ui,-apple-system,Segoe UI,sans-serif">',
       '<defs><filter id="blur" x="-20%" y="-50%" width="140%" height="200%"><feGaussianBlur stdDeviation="3"/></filter></defs>',
       f'<rect width="{Wd}" height="{Hd}" fill="#f6f7f9"/>',
       '<text x="18" y="32" font-size="18" font-weight="700" fill="#111827">Twenty ways to draw a mapping riding on a set wire</text>',
       f'<text x="18" y="54" font-size="12" fill="#6b7280">Blue = the set\'s component (Paper). Green = a Str coat, amber = an option coat. Translucent or hollow = virtual (computed, nothing stored). Each cell, top to bottom: plain set · stored · virtual · two coats.</text>']
out += [cell(i, *d) for i, d in enumerate(DESIGNS)]
out.append("</svg>")
open(os.path.join(HERE, "wire-gallery.svg"), "w").write("\n".join(out))
print(Wd, Hd)

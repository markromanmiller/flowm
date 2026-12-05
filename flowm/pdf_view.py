"""A paper's PDF as page images with quoted passages located on them (the papers library's PDF node).

Poppler does the PDF work, as elsewhere in FlowM: `pdftotext -bbox-layout` gives every word with its box (parsed once
per PDF, kept in cache/pdfview/<id>.json), `pdftoppm` renders a page to PNG (kept in cache/pdfview/<id>/<page>.png).
locate() finds each quote as the best-matching run of words (quotes.norm on both sides): an exact run, else the best
difflib window around runs of the quote's words; the match becomes one rectangle per line, in page fractions.
"""
import difflib, html, json, re, subprocess

from . import config
from .quotes import norm

DPI = 110
WORD = re.compile(r'<word xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)">(.*?)</word>')
PAGE = re.compile(r'<page width="([\d.]+)" height="([\d.]+)">')


def _cache(pid):
    d = config.CACHE / "pdfview"
    d.mkdir(parents=True, exist_ok=True)
    return d


def pdf_path(pid):
    f = config.PDFS / f"{pid}.pdf"
    return f if re.fullmatch(r"[0-9a-f-]{36}", pid or "") and f.exists() else None


def words(pid):
    """{pages: [{w, h}], words: [[page, x0, y0, x1, y1, text], ...]} in reading order, or None without a PDF."""
    f = pdf_path(pid)
    if not f:
        return None
    c = _cache(pid) / f"{pid}.json"
    if c.exists() and c.stat().st_mtime >= f.stat().st_mtime:
        return json.loads(c.read_text())
    out = subprocess.run(["pdftotext", "-bbox-layout", str(f), "-"], capture_output=True, text=True, timeout=120).stdout
    pages, ws = [], []
    for chunk in out.split("<page ")[1:]:
        m = PAGE.match("<page " + chunk)
        if not m:
            continue
        pages.append({"w": float(m.group(1)), "h": float(m.group(2))})
        for x0, y0, x1, y1, t in WORD.findall(chunk):
            ws.append([len(pages) - 1, float(x0), float(y0), float(x1), float(y1), html.unescape(t)])
    d = {"pages": pages, "words": ws}
    c.write_text(json.dumps(d))
    return d


def page_png(pid, page):
    """The PNG of one page (0-based), rendered once."""
    f = pdf_path(pid)
    if not f or page < 0:
        return None
    d = _cache(pid) / pid
    d.mkdir(exist_ok=True)
    png = d / f"{page}.png"
    if not png.exists() or png.stat().st_mtime < f.stat().st_mtime:
        base = d / f"p{page}"
        subprocess.run(["pdftoppm", "-png", "-r", str(DPI), "-f", str(page + 1), "-l", str(page + 1), "-singlefile",
                        str(f), str(base)], capture_output=True, timeout=120)
        made = d / f"p{page}.png"
        if not made.exists():
            return None
        made.replace(png)
    return png.read_bytes()


def _toks(s):
    return [t for t in re.split(r"[^\w]+", norm(s, True)) if t]


def locate(d, quote):
    """{score, rects: [[page, x0, y0, x1, y1] as fractions of the page]} for the best run of words, or None."""
    q = _toks(quote)
    if not q or not d or not d["words"]:
        return None
    flat = []                                   # (token, word index): a PDF word can hold several tokens ("e.g.,")
    for i, w in enumerate(d["words"]):
        for t in _toks(w[5]):
            flat.append((t, i))
    toks = [t for t, _ in flat]
    best, span = 0.0, None
    n = len(q)
    for i in range(len(toks) - n + 1):          # exact run
        if toks[i] == q[0] and toks[i:i + n] == q:
            best, span = 1.0, (i, i + n)
            break
    if not span:                                # windows around 4-token runs of the quote
        k = min(4, n)
        grams = {" ".join(q[j:j + k]): j for j in range(n - k + 1)}
        starts = set()
        for i in range(len(toks) - k + 1):
            j = grams.get(" ".join(toks[i:i + k]))
            if j is not None:
                starts.add(max(0, i - j))
        for s in sorted(starts):
            for e in (s + n - 2, s + n, s + n + 2):
                r = difflib.SequenceMatcher(None, q, toks[s:e], autojunk=False).ratio()
                if r > best:
                    best, span = r, (s, e)
    if not span or best < 0.6:
        return None
    idx = sorted({flat[i][1] for i in range(span[0], min(span[1], len(flat)))})
    lines = {}                                  # one rectangle per line: same page, overlapping vertically
    for i in idx:
        p, x0, y0, x1, y1, _ = d["words"][i]
        key = next((k for k in lines if k[0] == p and abs(k[1] - (y0 + y1) / 2) < (y1 - y0) * 0.6), None)
        if key is None:
            key = (p, (y0 + y1) / 2)
            lines[key] = [x0, y0, x1, y1]
        else:
            b = lines[key]
            lines[key] = [min(b[0], x0), min(b[1], y0), max(b[2], x1), max(b[3], y1)]
    rects = []
    for (p, _), (x0, y0, x1, y1) in sorted(lines.items(), key=lambda kv: (kv[0][0], kv[1][1])):
        W, H = d["pages"][p]["w"], d["pages"][p]["h"]
        rects.append([p, round(x0 / W, 4), round(y0 / H, 4), round(x1 / W, 4), round(y1 / H, 4)])
    return {"score": round(best * 100, 1), "rects": rects}


def view(pid, quotes):
    """{pages: [{w, h}], hits: [{quote, score, rects} or {quote, score: 0}]} for the PDF node, or None without a PDF."""
    d = words(pid)
    if d is None:
        return None
    hits = []
    for q in quotes or []:
        r = locate(d, q)
        hits.append({"quote": q, **(r or {"score": 0, "rects": []})})
    return {"pages": d["pages"], "hits": hits}

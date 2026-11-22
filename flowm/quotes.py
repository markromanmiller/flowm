"""Fuzzy matching of a model's quoted passage against the paper's text (from an earlier quote-matching test).

fuzzy(quote, text) -> (score 0-100, how): 100 for an exact match after normalization; otherwise the best similarity in
windows around the quote's word runs, else a full scan.
"""
import difflib, re, unicodedata

TRANS = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"', "–": "-", "—": "-",
                       "−": "-", "­": "", " ": " "})


def norm(s, lower=False):
    s = unicodedata.normalize("NFKC", s).translate(TRANS)
    s = re.sub(r"(\w)-\s+(\w)", r"\1\2", s)          # line-break hyphenation, in either copy
    s = re.sub(r"\s+", " ", s).strip()
    return s.lower() if lower else s


def strict(q, text):
    return norm(q) in norm(text)


def loose(q, text):
    return norm(q, True) in norm(text, True)


def fuzzy(q, text, n=6):
    """Back-off: exact (100), else best similarity in windows around the quote's n-word runs found in the text, else a
    full scan with difflib's longest-block alignment. Returns (score 0-100, how)."""
    Q, T = norm(q, True), norm(text, True)
    if not Q:
        return 0.0, "empty"
    if Q in T:
        return 100.0, "exact"
    qw, tw = Q.split(), T.split()
    pos = {}
    for i in range(len(tw) - n + 1):
        pos.setdefault(" ".join(tw[i:i + n]), []).append(i)
    hits = sorted({i - j for j in range(max(1, len(qw) - n + 1)) for i in pos.get(" ".join(qw[j:j + n]), [])})
    windows = [(max(0, h - 5), h + len(qw) + 5) for h in hits] if hits else None
    how = "window" if hits else "scan"
    if not windows:                                   # back off: slide a quote-sized window over the whole text
        step = max(1, len(qw) // 3)
        windows = [(i, i + len(qw) + 5) for i in range(0, max(1, len(tw) - len(qw) + 1), step)]
    best = 0.0
    for a, b in windows:
        cand = " ".join(tw[a:b])
        sm = difflib.SequenceMatcher(None, Q, cand, autojunk=False)
        m = sum(x.size for x in sm.get_matching_blocks())
        best = max(best, 100.0 * m / len(Q))
    return round(best, 1), how

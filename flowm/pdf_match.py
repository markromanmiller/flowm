#!/usr/bin/env python3
"""Which of the flow's papers is this PDF? (batch upload at a Full text node)

Asks GROBID for the title page (title, abstract, authors, DOI; starting GROBID if needed), reads the first two pages
(pdftotext) and the PDF's own Title field, and scores every paper; see match(). For the page text, by title: 1.0 when the
whole title is at the top of page one or in the Title field, otherwise the share of its words found there in runs of
two or more in a row; a title
found only further in (say, in the references) counts 0.6. A match is "sure" when it scores
0.9 or more and leads the next paper by 0.15, or 0.7 and leads by 0.3; anything else is left for you to pick.

    python3 -m flowm.pdf_match some.pdf [more.pdf ...]     # the top three papers of the default project for each
"""
import difflib, re, subprocess, sys, time, unicodedata, urllib.request
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent)); __package__ = "flowm"
from . import config, papers, store  # noqa: E402

GROBID = config.GROBID_URL


def norm(s):
    s = unicodedata.normalize("NFKC", s or "").lower()
    s = re.sub(r"-\s*\n\s*", "", s)                  # words hyphenated across a line break
    return " ".join(re.sub(r"[^a-z0-9]+", " ", s).split())


def pdf_text(pdf):
    out = []
    for cmd in (["pdftotext", "-l", "2", "-q", str(pdf), "-"], ["pdfinfo", str(pdf)]):
        try:
            t = subprocess.run(cmd, capture_output=True, text=True, timeout=60).stdout
        except Exception:
            t = ""
        if cmd[0] == "pdfinfo":
            t = next((l.split(":", 1)[1] for l in t.splitlines() if l.startswith("Title:")), "")
        out.append(t)
    return out[0], out[1].strip()


def grobid_up(start=True):
    """Is GROBID answering? Starts its docker image (GROBID_IMAGE) when asked and GROBID_AUTOSTART is on; about 20 s cold."""
    def alive():
        try:
            with urllib.request.urlopen(GROBID + "/api/isalive", timeout=3) as r:
                return r.read().strip() == b"true"
        except Exception:
            return False
    if alive() or not start or not config.GROBID_AUTOSTART:
        return alive()
    port = GROBID.rsplit(":", 1)[-1].strip("/")
    subprocess.run(["docker", "run", "--rm", "-d", "--name", "grobid-flowm", "-e", "JAVA_TOOL_OPTIONS=-XX:-UseContainerSupport",
                    "-p", f"127.0.0.1:{port}:8070", config.GROBID_IMAGE], capture_output=True)
    for _ in range(60):
        if alive():
            return True
        time.sleep(2)
    return False


def grobid_header(pdf):
    """GROBID's reading of the title page: {title, abstract, authors (surnames), doi}; {} if it can't."""
    try:
        if not grobid_up():
            return {}
        out = subprocess.run(["curl", "-s", "-m", "90", "-F", f"input=@{pdf}", GROBID + "/api/processHeaderDocument"],
                             capture_output=True, text=True, timeout=120).stdout
    except Exception:
        return {}
    f = dict(re.findall(r"^\s*(\w+) = \{(.*)\},?$", out, re.M))     # BibTeX, one field per line
    return {"title": f.get("title", ""), "abstract": f.get("abstract", ""), "doi": f.get("doi", "").lower(),
            "authors": [a.split(",")[0].strip() for a in f.get("author", "").split(" and ") if a.strip()]}


def sim(a, b):
    a, b = norm(a).split(), norm(b).split()
    return difflib.SequenceMatcher(None, a, b, autojunk=False).ratio() if a and b else 0.0


def run_share(toks, words):
    """Share of the title's words found in runs of two or more in a row (so scattered common words don't count)."""
    sm = difflib.SequenceMatcher(None, toks, words, autojunk=False)
    return sum(b.size for b in sm.get_matching_blocks() if b.size >= min(2, len(toks))) / len(toks)


def match(pdf, ps):
    """{"pages", "pdfTitle", "grobid": {title, authors, doi}, "candidates": [{id, title, score, why}] best first, "sure"}.

    A paper's score is the best of: GROBID's title vs its title, GROBID's abstract vs its abstract, its title found at the
    top of page one (pdftotext), or found further in (x0.6). A shared first-author surname adds 0.1 (capped at 1)."""
    body, meta = pdf_text(pdf)
    g = grobid_header(pdf)
    head = norm(body[:2500]) + " " + norm(meta)      # where a paper's own title is: the top of page one, the Title field
    hw, tw = head.split(), norm(body).split()
    first = norm(g["authors"][0]) if g.get("authors") else ""
    scored = []
    for p in ps:
        t = norm(p.get("title"))
        if not t:
            continue
        toks = t.split()
        parts = {"title on page one": run_share(toks, hw), "title further in": 0.6 * run_share(toks, tw)}
        if g.get("title"):
            parts["GROBID title"] = sim(g["title"], t)
        if g.get("abstract") and len(norm(p.get("abstract"))) > 100:
            parts["abstract"] = sim(g["abstract"][:1500], p["abstract"][:1500])
        if g.get("doi") and g["doi"] == (p.get("doi") or "").lower():
            parts["DOI"] = 1.0
        why, s = max(parts.items(), key=lambda kv: kv[1])
        if first and first in norm(p.get("who") or ""):
            s, why = min(1.0, s + 0.1), why + " + first author"
        scored.append({"id": p["id"], "title": p.get("title"), "score": round(s, 3), "why": why, "_len": len(toks)})
    scored.sort(key=lambda c: (-c["score"], -c["_len"]))   # on a tie, the longer (more specific) title
    for c in scored:
        c.pop("_len")
    top = scored[:3]
    lead = top[0]["score"] - (top[1]["score"] if len(top) > 1 else 0) if top else 0
    sure = bool(top) and ((top[0]["score"] >= 0.9 and lead >= 0.15) or (top[0]["score"] >= 0.7 and lead >= 0.3))
    return {"pages": bool(body.strip()), "pdfTitle": meta, "grobid": {k: g.get(k) for k in ("title", "authors", "doi")},
            "candidates": top, "sure": sure}

if __name__ == "__main__":
    ps = papers.project_papers(store.default_project())
    for a in sys.argv[1:]:
        m = match(a, ps)
        print(f"{a}  sure={m['sure']}  text={m['pages']}  GROBID title={m['grobid'].get('title')!r}")
        for c in m["candidates"]:
            print(f"   {c['score']:.3f}  {c['id'][:8]}  {c['title'][:60]:60}  ({c['why']})")

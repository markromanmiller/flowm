"""OpenAlex data node (O#): each paper's citation count and publication dates, fetched when you ask.

Citation counts change, so they are fetched fresh (never from the OpenAlex cache) and kept, with when they were
fetched, in the node's doc: docs/oadata__<node>.json = {at, papers: {paper id: {citations, published, arxiv,
openalex}}}. One OpenAlex call per 50 works (about $0.001 each). "published" is OpenAlex's publication date, which
for a preprint later published is often the venue's date; "arxiv" is when version 1 appeared on arXiv, from arXiv's
own API (one call per 100 papers).
"""
import datetime as dt, re, urllib.parse, urllib.request
import xml.etree.ElementTree as ET

from . import arxiv, openalex, store


def fetch(project):
    ps = store.project_papers(project)
    out = {p["id"]: {"openalex": (p.get("openalex") or [""])[0]} for p in ps}
    wids = {}
    for p in ps:
        w = out[p["id"]]["openalex"]
        if w.startswith("W"):
            wids.setdefault(w, []).append(p["id"])
    ws = sorted(wids)
    for i in range(0, len(ws), 50):
        batch = ws[i:i + 50]
        r = openalex.get("works", cache=False, filter="openalex:" + "|".join(batch), per_page=50,
                         select="id,cited_by_count,publication_date")
        for w in r.get("results", []):
            for pid in wids.get(openalex.short(w["id"]), []):
                out[pid].update(citations=w.get("cited_by_count"), published=w.get("publication_date"))
    ax = {}
    for p in ps:
        a = arxiv.arxiv_id(p)
        if a:
            ax.setdefault(a, []).append(p["id"])
    ids = sorted(ax)
    for i in range(0, len(ids), 100):
        for a, day in _arxiv_dates(ids[i:i + 100]).items():
            for pid in ax.get(a, []):
                out[pid]["arxiv"] = day
    return {"at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "papers": out}


def _arxiv_dates(ids):
    """{arXiv ID: date version 1 appeared} from arXiv's API (its <published> is version 1's date)."""
    url = "https://export.arxiv.org/api/query?" + urllib.parse.urlencode({"id_list": ",".join(ids), "max_results": len(ids)})
    with arxiv._lock:                                    # arXiv's spacing applies to its API too
        req = urllib.request.Request(url, headers={"User-Agent": "FlowM (literature review tool)"})
        with urllib.request.urlopen(req, timeout=60) as r:
            body = r.read()
    ns = {"a": "http://www.w3.org/2005/Atom"}
    out = {}
    for e in ET.fromstring(body).findall("a:entry", ns):
        m = arxiv.IN_URL.search(e.findtext("a:id", "", ns))
        pub = e.findtext("a:published", "", ns)
        if m and re.match(r"\d{4}-\d{2}-\d{2}", pub):
            out[m.group(1)] = pub[:10]
    return out

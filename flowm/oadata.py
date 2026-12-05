"""OpenAlex data node (O#): each paper's citation count and publication dates, fetched when you ask.

Citation counts change, so they are fetched fresh (never from the OpenAlex cache). record() writes them as statements:
theCitationCount (a count that changed replaces the older statement, so Trunky keeps its history, each dated by its
provenance), thePublicationDate (only where the paper has none, or has just the same year), theArXivFirstVersionDate. One OpenAlex call per 50 works (about $0.001 each). "published" is OpenAlex's publication date, which
for a preprint later published is often the venue's date; "arxiv" is when version 1 appeared on arXiv, from arXiv's
own API (one call per 100 papers).
"""
import datetime as dt, re, urllib.parse, urllib.request, uuid
import xml.etree.ElementTree as ET

from . import arxiv, openalex, papers, store


def fetch(project):
    ps = papers.project_papers(project)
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
        a = p.get("arxiv")
        if a:
            ax.setdefault(a, []).append(p["id"])
    ids = sorted(ax)
    for i in range(0, len(ids), 100):
        for a, day in _arxiv_dates(ids[i:i + 100]).items():
            for pid in ax.get(a, []):
                out[pid]["arxiv"] = day
    return {"at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "papers": out}


def record(project, d, recorded=None):
    """Write a fetch (fetch()'s {at, papers}) as statements in the project's set, in one batch; returns how many.
    A citation count that changed, or a year refined to a full date, replaces the current statement."""
    pids = set(d.get("papers") or {})
    cur = {}                                      # (attribute, paper) -> its current statements
    for x in store.current():
        if x["entity"] in pids and x["attribute"] in (papers.CITATION_COUNT, papers.DATE, papers.ARXIV_DATE):
            cur.setdefault((x["attribute"], x["entity"]), []).append(x)
    st, n = [], 0

    def put(attr, pid, val, t):
        nonlocal n
        h = str(uuid.uuid4()); n += 1
        st.append((h, attr, pid, val, t))
        st.extend((store.REPLACEMENT, x["handle"], h, "uuid") for x in cur.get((attr, pid), []))

    for pid, r in (d.get("papers") or {}).items():
        cc = cur.get((papers.CITATION_COUNT, pid))
        if r.get("citations") is not None and (not cc or float(cc[0]["value"]) != float(r["citations"])):
            put(papers.CITATION_COUNT, pid, str(float(r["citations"])), "float")
        pub, have = r.get("published") or "", (cur.get((papers.DATE, pid)) or [{"value": ""}])[0]["value"]
        if pub and (not have or (len(have) == 4 and pub.startswith(have) and not pub.endswith("-01-01"))):   # YYYY-01-01: OpenAlex's placeholder
            put(papers.DATE, pid, pub, "str")
        if r.get("arxiv") and not cur.get((papers.ARXIV_DATE, pid)):
            put(papers.ARXIV_DATE, pid, r["arxiv"], "str")
    if st:
        store.write(store.project(project)["set"], st, "Citation counts and dates from OpenAlex and arXiv (an OpenAlex data node).",
                    recorded=recorded)
    return n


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

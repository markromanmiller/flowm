#!/usr/bin/env python3
"""Citation list node (B#): pasted text with references in it -> the papers it names, each matched to a real record.

1. read(): the extraction model splits the text into papers (its best guess), giving for each the first and last few
   words of the text about it plus the fields as written (title, authors, year, venue, a complete DOI, a note such as
   "(read)"). Each paper is mapped back to its exact span of the pasted text deterministically (ignoring whitespace,
   line breaks and case), so the page can color it. One call per text, cached.
2. match(): candidates from Crossref's bibliographic search on the span's full text (which finds more than the title
   alone), the work with a DOI written in the span, and an OpenAlex title search when Crossref has nothing close.
3. score(): each candidate's real fields (title + subtitle, author names, year, venue, DOI) checked against the span:
   how much of each appears in it (substring, else in-order character matching). The weighted result is the match
   confidence; the page colors the fields that matched.
4. mark(): already in the project (OpenAlex ID, DOI or title) or a repeat within the list.

    python3 -m flowm.citelist <file> [project]      # read and match a file (one model call), print what was found
"""
import difflib, hashlib, json, re, sys, threading, time, urllib.error, urllib.parse, urllib.request
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent)); __package__ = "flowm"
from . import config, openalex, store  # noqa: E402

CACHE = config.CACHE / "citelist"
_lock = threading.Lock()                     # Crossref's public pool wants one request at a time
DOI_RE = re.compile(r"\b10\.\d{4,9}/[^\s\"<>…]+")
WEIGHTS = {"title": 0.55, "authors": 0.25, "year": 0.1, "venue": 0.1}

# ---------------- 1. reading the text ----------------

SCHEMA = {"type": "object", "additionalProperties": False, "required": ["papers"], "properties": {"papers": {"type": "array", "items": {
    "type": "object", "additionalProperties": False, "required": ["start", "end", "title", "authors", "year", "venue", "doi", "note"],
    "properties": {"start": {"type": "string"}, "end": {"type": "string"}, "title": {"type": "string"},
                   "authors": {"type": "array", "items": {"type": "object", "additionalProperties": False, "required": ["last", "first"],
                                                          "properties": {"last": {"type": "string"}, "first": {"type": "string"}}}},
                   "year": {"type": "string"}, "venue": {"type": "string"}, "doi": {"type": "string"}, "note": {"type": "string"}}}}}}

PROMPT = """Below is text that someone pasted. It contains references to research papers (a reference list, notes, a web page...).
Find each separate paper it refers to, in order. For each one:
- start: the first 5 to 8 words of the text that refers to it, copied exactly, character for character;
- end: the last 5 to 8 words of that text, copied exactly (the same words as start if it is short);
- title, authors (last and first names as written), year, venue: as written in the text; "" or [] if not given;
- doi: only if a complete DOI is written (not cut off with "..." or "…"); without "https://doi.org/"; else "";
- note: any annotation that is not part of the citation itself (e.g. "(read)"); else "".
Do not add anything the text does not say. Skip sentences that are not references to a paper.

TEXT:
"""


def _cached(kind, key, make):
    """(value, was cached). make() returning None means "not available now" and is not stored."""
    f = CACHE / kind / (hashlib.sha1(key.encode()).hexdigest()[:24] + ".json")
    if f.exists():
        return json.loads(f.read_text()), True
    v = make()
    if v is None:
        return None, False
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(v))
    return v, False


def _squeeze(text):
    """text without whitespace, lowercased, and for each kept character its index in text."""
    keep = [(i, ch.lower()) for i, ch in enumerate(text) if not ch.isspace()]
    return "".join(c for _, c in keep), [i for i, _ in keep]


def _find(snippet, sq, idx, frm):
    """(squeezed start, squeezed end, text start, text end) of snippet, searching from squeezed position frm: exact,
    else the closest stretch of the same length nearby (difflib), if close enough."""
    s = "".join(snippet.split()).lower()
    if not s:
        return None
    j = sq.find(s, frm)
    if j < 0:
        win = sq[frm:frm + 6000]
        m = max(difflib.SequenceMatcher(None, s, win, autojunk=False).get_matching_blocks(), key=lambda b: b.size)
        if m.size < max(8, len(s) * 0.4):
            return None
        j = max(frm, frm + m.b - m.a)
        if difflib.SequenceMatcher(None, s, sq[j:j + len(s)], autojunk=False).ratio() < 0.75:
            return None
    k = min(j + len(s), len(idx)) - 1
    return j, k + 1, idx[j], idx[k] + 1


def spans(papers, text):
    """Each paper's [start, end) in text, in order, or None where its words can't be found."""
    sq, idx = _squeeze(text)
    cur = 0
    for p in papers:
        a = _find(p.get("start", ""), sq, idx, cur)
        b = _find(p.get("end", ""), sq, idx, a[0]) if a else None
        p["span"] = [a[2], b[3]] if a and b and b[3] > a[2] else None
        if p["span"]:
            cur = b[1]
    return papers


def _post(body):
    req = urllib.request.Request(config.OPENROUTER_URL + "/v1/chat/completions", data=json.dumps(body).encode(),
                                 headers={"Authorization": f"Bearer {config.openrouter_key()}", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=300) as r:
        return json.load(r)


def read(text, only_cached=False):
    """{"papers": [{span, title, authors, year, venue, doi, note}], "cost", "cached"}, or None (only_cached, not read)."""
    def ask():
        if only_cached:
            return None
        d = _post({"model": config.extract_model(), "temperature": 0, "max_tokens": 16000, "reasoning": {"enabled": False},
                   "usage": {"include": True}, "provider": {"require_parameters": True, "sort": "price"},
                   "response_format": {"type": "json_schema", "json_schema": {"name": "papers", "strict": True, "schema": SCHEMA}},
                   "messages": [{"role": "user", "content": PROMPT + text}]})
        c = d["choices"][0]["message"].get("content") or ""
        m = re.search(r"\{.*\}", c, re.S)
        if not m:
            raise RuntimeError(f"the model's answer could not be read (finish: {d['choices'][0].get('finish_reason')})")
        return {"papers": json.loads(m.group(0)).get("papers", []), "cost": (d.get("usage") or {}).get("cost", 0),
                "model": config.extract_model(), "at": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
    v, hit = _cached("read", config.extract_model() + "\n" + text, ask)
    if v is None:
        return None
    spans(v["papers"], text)
    return {**v, "cached": hit}


# ---------------- 2. candidates ----------------

def _crossref_get(q):
    url = "https://api.crossref.org/works?" + urllib.parse.urlencode(
        {"query.bibliographic": q[:600], "rows": 5, "select": "DOI,title,subtitle,author,issued,container-title"})
    req = urllib.request.Request(url, headers={"User-Agent": "FlowM/0.1"})
    with _lock:
        for attempt in range(4):
            try:
                with urllib.request.urlopen(req, timeout=60) as r:
                    return json.load(r)["message"]["items"]
            except urllib.error.HTTPError as e:
                if e.code not in (429, 503):
                    raise RuntimeError(f"Crossref said {e.code}")
                time.sleep(2 ** attempt)
    raise RuntimeError("Crossref kept saying too many requests")


def _from_crossref(i):
    return {"title": ": ".join(filter(None, [(i.get("title") or [""])[0], *(i.get("subtitle") or [])[:1]])).strip(),
            "authors": [{"last": a.get("family") or a.get("name") or "", "first": a.get("given") or ""} for a in i.get("author") or []],
            "year": ((i.get("issued") or {}).get("date-parts") or [[None]])[0][0],
            "venue": (i.get("container-title") or [""])[0], "doi": (i.get("DOI") or "").lower(), "source": "Crossref"}


def _from_openalex(w):
    names = [a.get("author", {}).get("display_name") or "" for a in w.get("authorships") or []]
    return {"title": (w.get("display_name") or "").rstrip("."), "year": w.get("publication_year"),
            "authors": [{"last": n.split()[-1] if n.split() else "", "first": " ".join(n.split()[:-1])} for n in names],
            "venue": ((w.get("primary_location") or {}).get("source") or {}).get("display_name") or "",
            "doi": (w.get("doi") or "").replace("https://doi.org/", "").lower(), "openalex": openalex.short(w["id"]), "source": "OpenAlex"}


def _oa_get_doi(doi):
    try:
        return openalex.get(f"works/doi:{doi}", cache=False)
    except RuntimeError:
        return False                                          # not in OpenAlex (kept, so it isn't asked again)


def _oa_by_doi(doi, only_cached):
    """The OpenAlex work with this DOI; False if OpenAlex doesn't have it; None if only_cached and not looked up."""
    return _cached("oa-doi", doi.lower(), lambda: None if only_cached else _oa_get_doi(doi.lower()))[0]


# ---------------- 3. scoring ----------------

def _n(s):
    return " ".join(re.findall(r"[a-z0-9]+", (s or "").lower().replace("’", "").replace("'", "")))


def contained(field, cite):
    """How much of field appears in cite, 0-1: 1 if it's a substring (after normalizing), else the share of its
    characters matched in order (difflib, runs of 3 or more)."""
    f, c = _n(field), _n(cite)
    if not f:
        return None
    if f in c:
        return 1.0
    sm = difflib.SequenceMatcher(None, f, c, autojunk=False)
    return round(sum(b.size for b in sm.get_matching_blocks() if b.size >= 3) / len(f), 3)


def score(cand, cite):
    """(confidence, per-field agreement) of a candidate's real data with the citation text."""
    c = " " + _n(cite) + " "
    f = {"title": contained(cand["title"], cite)}
    lasts = [a["last"] for a in cand["authors"][:6] if a.get("last")]
    found = [a for a in lasts if " " + _n(a) + " " in c]
    if lasts:
        f["authors"] = round(len(found) / len(lasts), 3)
    years = {int(y) for y in re.findall(r"\b(?:19|20)\d{2}\b", cite)}
    if cand.get("year") and years:
        f["year"] = 1.0 if cand["year"] in years else 0.5 if any(abs(cand["year"] - y) <= 1 for y in years) else 0.0
    if cand.get("venue"):
        v = contained(cand["venue"], cite)
        if v is not None and v >= 0.5:                       # venues are often abbreviated: count only when present
            f["venue"] = v
    w = sum(WEIGHTS[k] for k in WEIGHTS if f.get(k) is not None)
    conf = sum(WEIGHTS[k] * f[k] for k in WEIGHTS if f.get(k) is not None) / w if w else 0
    if (f["title"] or 0) < 0.6:
        conf = min(conf, 0.5)                                 # the right authors and year aren't enough on their own
    doi_in = bool(cand.get("doi")) and cand["doi"] in cite.lower()
    if doi_in and (f["title"] or 0) >= 0.6:
        conf = max(conf, 0.97)
    f["doi"] = 1.0 if doi_in else None
    f["authorsFound"] = found
    return round(conf, 3), f


def level(conf):
    return "good" if conf >= 0.85 else "check" if conf >= 0.6 else "none"


def match(cite, doi="", title="", only_cached=False):
    """The best record for one citation: {"status": good|check|none|pending, "conf", "fields", "cand", "openalex"}."""
    cands = []
    for d in sorted(set(filter(None, [(doi or "").lower()] + [x.rstrip(".,;)]").lower() for x in DOI_RE.findall(cite)]))):
        w = _oa_by_doi(d, only_cached)
        if w is None:
            return {"status": "pending"}
        if w:
            cands.append(_from_openalex(w))
    cr, _ = _cached("crossref", cite, lambda: None if only_cached else _crossref_get(cite))
    if cr is None:
        return {"status": "pending"}
    cands += [_from_crossref(i) for i in cr]
    scored = sorted(((score(c, cite), c) for c in cands), key=lambda x: -x[0][0])
    if (not scored or scored[0][0][0] < 0.85) and title:      # nothing close in Crossref: OpenAlex's own index
        r, _ = _cached("oa-search", title, lambda: None if only_cached else openalex.get(
            "works", cache=False, search=title[:300], per_page=3,
            select="id,display_name,publication_year,authorships,doi,primary_location"))
        if r is None:
            return {"status": "pending"}
        scored = sorted(scored + [(score(c, cite), c) for c in map(_from_openalex, r.get("results", []))], key=lambda x: -x[0][0])
    if not scored:
        return {"status": "none", "conf": 0}
    (conf, fields), best = scored[0]
    wid = best.get("openalex")
    if not wid and best.get("doi"):
        w = _oa_by_doi(best["doi"], only_cached)
        if w is None:
            return {"status": "pending"}
        wid = openalex.short(w["id"]) if w else None
    return {"status": level(conf), "conf": conf, "fields": fields, "cand": best, "openalex": wid,
            "others": [{"title": c["title"], "conf": s[0], "doi": c.get("doi")} for s, c in scored[1:3]]}


def mark(results, project):
    """inProject (paper id) where the project has the work; dupOf (index) where an earlier citation found it too.
    Each result needs "cite" (its text)."""
    papers = store.project_papers(project)
    have = store.known_openalex(project)
    by_doi = {p["doi"].lower(): p["id"] for p in papers if p.get("doi")}
    by_title = {_n(p["title"]): p["id"] for p in papers if len(_n(p["title"])) >= 15}
    first = {}
    for i, r in enumerate(results):
        c, ok = r.get("cand") or {}, r.get("status") in ("good", "check")
        pid = None
        if ok:
            pid = (have.get(r["openalex"]) if r.get("openalex") else None) or by_doi.get(c.get("doi") or "-") or by_title.get(_n(c.get("title")))
            key = r.get("openalex") or c.get("doi")
            if key in first:
                r["dupOf"] = first[key]
            elif key:
                first[key] = i
        if not pid and r.get("cite"):                         # a project paper's title written in the citation
            e = _n(r["cite"])
            pid = next((p for t, p in by_title.items() if t in e), None)
        if pid:
            r["inProject"] = pid
    return results


if __name__ == "__main__":
    text = Path(sys.argv[1]).read_text()
    rd = read(text)
    print(f"{len(rd['papers'])} papers, ${rd['cost']:.4f}{' (cached)' if rd['cached'] else ''}")
    rs = []
    for p in rd["papers"]:
        cite = text[p["span"][0]:p["span"][1]] if p["span"] else p["title"]
        rs.append({"cite": cite, **match(cite, p["doi"], p["title"])})
    if len(sys.argv) > 2:
        mark(rs, sys.argv[2])
    for i, (p, r) in enumerate(zip(rd["papers"], rs), 1):
        c = r.get("cand") or {}
        print(f"{i:3d} {r['status']:5s} {r.get('conf', 0):.2f} {c.get('source', ''):8s} {r.get('openalex') or '':12s} "
              f"{(r.get('inProject') or '')[:8]:8s} {'=' + str(r['dupOf'] + 1) if 'dupOf' in r else '':4s} "
              f"{(c.get('title') or p['title'])[:60]}{'' if p['span'] else '  [no span]'}")

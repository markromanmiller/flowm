#!/usr/bin/env python3
"""OpenAlex Search node (Q#): a boolean title-and-abstract query, checked locally against a save's papers, run against
OpenAlex on request, and works added to the save.

Query syntax (as OpenAlex takes it): words, "quoted phrases", AND, OR, NOT, parentheses; terms side by side mean AND.
The local check matches titles + abstracts with a light plural rule (groups = group); OpenAlex stems more, so its
matches can differ slightly.

    python3 -m flowm.search_oa '<query>' [project]      # which of a project's papers the query hits
"""
import json, re, sys, time
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent)); __package__ = "flowm"
from . import openalex, papers, store  # noqa: E402


def _words(s):
    return [w[:-1] if w.endswith("s") and len(w) > 3 else w for w in re.findall(r"[a-z0-9]+", (s or "").lower().replace("-", " "))]


def parse(q):
    """Query -> tree: ("or", [...]), ("and", [...]), ("not", x), ("term", [words]). Raises ValueError on bad syntax."""
    toks = re.findall(r'"[^"]*"|\(|\)|[^\s()"]+', q or "")
    pos = 0

    def peek():
        return toks[pos] if pos < len(toks) else None

    def take():
        nonlocal pos
        pos += 1
        return toks[pos - 1]

    def orx():
        xs = [andx()]
        while peek() == "OR":
            take(); xs.append(andx())
        return xs[0] if len(xs) == 1 else ("or", xs)

    def andx():
        xs = [notx()]
        while peek() not in (None, ")", "OR"):
            if peek() == "AND":
                take()
            xs.append(notx())
        return xs[0] if len(xs) == 1 else ("and", xs)

    def notx():
        if peek() == "NOT":
            take(); return ("not", notx())
        t = peek()
        if t is None:
            raise ValueError("the query ends too early")
        if t == "(":
            take(); x = orx()
            if peek() != ")":
                raise ValueError("a bracket isn't closed")
            take()
            return x
        if t == ")":
            raise ValueError("an extra closing bracket")
        take()
        w = _words(t.strip('"').rstrip("*"))
        if not w:
            raise ValueError(f"nothing to match in {t}")
        return ("term", w)

    if not toks:
        raise ValueError("empty query")
    tree = orx()
    if pos != len(toks):
        raise ValueError("an extra closing bracket")
    return tree


def hits(tree, text):
    t = _words(text)

    def ev(x):
        k = x[0]
        if k == "term":
            q = x[1]
            return any(t[i:i + len(q)] == q for i in range(len(t) - len(q) + 1))
        if k == "not":
            return not ev(x[1])
        return (any if k == "or" else all)(ev(y) for y in x[1])
    return ev(tree)


def check(q, papers):
    """{"ok", "error", "hit": [ids], "miss": [ids]} for a save's papers (title + abstract)."""
    try:
        tree = parse(q)
    except ValueError as e:
        return {"ok": False, "error": str(e), "hit": [], "miss": []}
    h = [p["id"] for p in papers if hits(tree, (p.get("title") or "") + " " + (p.get("abstract") or ""))]
    return {"ok": True, "hit": h, "miss": [p["id"] for p in papers if p["id"] not in h]}


def run(q, sort="relevance", n=25, cached_only=False):
    """{"count", "results": [row], "at"} for the query: one OpenAlex call (cached), or None with cached_only when it
    hasn't been searched yet."""
    parse(q)
    r = openalex.get("works", only_cached=cached_only, filter="title_and_abstract.search:" + q.strip(), per_page=int(n),
                     sort="relevance_score:desc" if sort == "relevance" else "cited_by_count:desc",
                     select="id,display_name,publication_year,authorships,cited_by_count,doi,primary_location")
    if r is None:
        return None
    return {"count": r["meta"]["count"], "results": [openalex.row(w) for w in r["results"]],
            "at": r.get("_at") or time.strftime("%Y-%m-%dT%H:%M:%S%z")}


def add(project, wid, where="an OpenAlex Search node"):
    """Add OpenAlex work wid to a project: a new ResearchPaper item in the project's set, included in its review, with
    its references. One OpenAlex call (the work's record has the metadata, abstract and reference list). Returns
    {id, reused, abstract: bool, refs: count}."""
    pr = store.project(project)
    for r in store.current():              # already an item (another project has it): include that one, no copy
        if r["attribute"] == papers.OPENALEX and openalex.short(r["value"]) == wid:
            pid = r["entity"]
            store.write(pr["set"], [(store.INCLUSION, pr["review"], pid, "uuid")],
                        f"Added from {where} ({wid}); already an item in the store.")
            v = store.values([pid]).get(pid, {})
            return {"id": pid, "reused": True, "abstract": bool(v.get(papers.ABSTRACT)), "refs": len(set(v.get(papers.CITED, [])))}
    w = openalex.get(f"works/{wid}")
    f = openalex.paper_fields(w)
    pid = papers.add_paper(pr["review"], pr["set"], f, f"Added from {where} ({wid}).")
    from . import arxiv
    aid = arxiv.arxiv_id({"doi": f.get("doi"), "openalex": [wid]})     # from the record just fetched (cached)
    if aid:
        store.write(pr["set"], [(papers.ARXIV, pid, aid, "str")], f"arXiv ID from OpenAlex ({wid}).")
    refs = list(dict.fromkeys(openalex.short(x) for x in w.get("referenced_works") or []))
    if refs:                               # its references, from the same record (as tools/fetch_openalex.py writes them)
        items = papers.oa_items()             # a reference that is already an item is written as that item
        store.write(pr["set"], [(papers.CITED, pid, *papers.cited_value(x, items)) for x in refs], f"References from OpenAlex ({wid}).")
    return {"id": pid, "reused": False, "abstract": bool(f.get("abstract")), "refs": len(refs)}


if __name__ == "__main__":
    ps = papers.project_papers(sys.argv[2] if len(sys.argv) > 2 else store.default_project())
    r = check(sys.argv[1], ps)
    print(r.get("error") or f"hits {len(r['hit'])}/{len(ps)}; misses: " + "; ".join(p["title"][:50] for p in ps if p["id"] in r["miss"]))

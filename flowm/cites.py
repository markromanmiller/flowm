"""The Citations node's data: what a project's papers cite (aCitedWork statements in the store, written by
tools/fetch_openalex.py) and what cites them (OpenAlex, cached).

References to the project's own papers (by any of their OpenAlex IDs) are left out, so what remains is outside the
review. W4285719527 is left out everywhere: it has no record but millions of works "cite" it (a catch-all for
references OpenAlex couldn't resolve, seen 2026-11).
"""
from . import openalex, papers, store

SINKS = {"W4285719527"}


def load(project, forward=True):
    """{"refs": {paper: [W…]}, "citedBy": {paper: [W…]}, "info": {W: {item, name, oa}}, "missing": [papers with no
    references on file], "noOpenAlex": [papers with no OpenAlex ID]}."""
    ps = papers.project_papers(project)
    ids = {p["id"] for p in ps}
    own = {w for p in ps for w in p["openalex"]}
    by_oa = papers.oa_items()                     # OpenAlex ID -> an item in the store that has it (any project)
    oa_of = {}
    for w, item in by_oa.items():
        oa_of.setdefault(item, w)
    names = store.names()
    raw = {}
    for r in store.current():                    # aCitedWork: the cited work's item, or (not an item yet) its OpenAlex ID
        if r["attribute"] == papers.CITED and r["entity"] in ids:
            if r["value_type"] == "uuid":
                if r["value"] in ids:
                    continue                     # one of this project's papers
                w = oa_of.get(r["value"], r["value"])   # an item with no OpenAlex ID is listed as itself
            else:
                w = openalex.short(r["value"])
            raw.setdefault(r["entity"], []).append(w)
    info = {}

    def note(w):
        item = by_oa.get(w) or (w if not w.startswith("W") else None)
        info.setdefault(w, {"item": item, "name": names.get(item, "") if item else "", "oa": w})

    refs = {}
    for pid, ws in raw.items():
        out = [w for w in dict.fromkeys(ws) if w not in SINKS and w not in own]
        refs[pid] = out
        for w in out:
            note(w)
    cited_by = {}
    if forward:
        for p in ps:
            out = []
            for w in p["openalex"]:
                for c in openalex.citers(w):
                    if c not in SINKS and c not in own and c not in out:
                        out.append(c); note(c)
            cited_by[p["id"]] = out
    return {"refs": refs, "citedBy": cited_by, "info": info, "missing": sorted(ids - set(raw)),
            "noOpenAlex": sorted(p["id"] for p in ps if not p["openalex"])}


def works(ids):
    return openalex.works(ids[:200])

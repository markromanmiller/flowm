#!/usr/bin/env python3
"""Fetch abstracts and reference lists from OpenAlex for a project's papers, as Trunky statements.

For each paper with an OpenAlex ID: theAbstract (if it has none yet) and one aCitedWork per work it references.
They are written to data/sets/openalex-<project>.csv, with provenance. Papers already done are skipped, so it is safe
to run again (e.g. after adding papers). About one call per 50 papers.

    python3 tools/fetch_openalex.py sereno-table4
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from flowm import openalex, papers, store  # noqa: E402


def main(name):
    ps = papers.project_papers(name)
    if not ps:
        raise SystemExit(f"no project {name!r} (or it has no papers)")
    vals = store.values([p["id"] for p in ps])
    todo = {p["openalex"][0]: p for p in ps if p["openalex"] and not vals.get(p["id"], {}).get(papers.CITED)}
    st, got_ab, got_refs, items = [], 0, 0, papers.oa_items()
    ids = sorted(todo)
    for i in range(0, len(ids), 50):
        r = openalex.get("works", filter="openalex:" + "|".join(ids[i:i + 50]), per_page=50,
                         select="id,abstract_inverted_index,referenced_works")
        for w in r["results"]:
            p = todo.get(openalex.short(w["id"]))
            if not p:
                continue
            ab = openalex.abstract(w)
            if ab and not p["abstract"]:
                st.append((papers.ABSTRACT, p["id"], ab, "str")); got_ab += 1
            refs = [openalex.short(x) for x in w.get("referenced_works") or []]
            st += [(papers.CITED, p["id"], *papers.cited_value(x, items)) for x in refs]   # the work's item, if it is one
            got_refs += bool(refs)
    if st:
        store.write(f"openalex-{name}.csv", st, "Abstracts and references from OpenAlex (tools/fetch_openalex.py).")
    print(f"{len(ps)} papers; {len(todo)} to fetch; abstracts added for {got_ab}; references for {got_refs}; "
          f"{sum(1 for p in ps if not p['openalex'])} have no OpenAlex ID")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else store.default_project())

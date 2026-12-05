#!/usr/bin/env python3
"""Make a FlowM project from papers in a Trunky instance (a snapshot; rerun it to pick up changes in Trunky).

Copies the current statements about each paper (title, authors, abstract, references, any coding...) with their
original handles, the names of the attributes they use, and makes a review item whose anInclusion statements list the
papers in order. PDF locations are left out (FlowM keeps PDFs in data/pdfs/).

    python3 tools/import_trunky.py --trunky ~/trunky-v0.7/sets --review <review item id> --project my-review
    python3 tools/import_trunky.py --trunky ~/trunky-v0.7/sets --ids papers.txt --project my-review --title "My review"

--ids: a file of paper item ids, one per line, or a JSON list of ids or of {"id": ...}. Rerunning replaces the
project's snapshot set (trunky-<project>.csv); statements FlowM itself wrote (the project's own set) are kept.
"""
import argparse, csv, json, sys, uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from flowm import config, papers, store  # noqa: E402

SKIP = {papers.PDF}


def read_ids(path):
    t = Path(path).read_text()
    try:
        v = json.loads(t)
        return [x["id"] if isinstance(x, dict) else x for x in v]
    except json.JSONDecodeError:
        return [l.strip() for l in t.splitlines() if l.strip()]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--trunky", required=True, help="a Trunky instance's sets/ directory")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--review", help="a review item in Trunky; its papers are the values of its anInclusion statements")
    g.add_argument("--ids", help="a file of paper item ids")
    ap.add_argument("--inclusion", default=store.INCLUSION, help="the attribute linking --review to its papers")
    ap.add_argument("--project", required=True)
    ap.add_argument("--title", default="")
    a = ap.parse_args()

    rows = store.read_current(sorted(Path(a.trunky).expanduser().glob("*.csv")))
    if a.review:
        ids = [r["value"] for r in rows if r["entity"] == a.review and r["attribute"] == a.inclusion]
    else:
        ids = read_ids(a.ids)
    ids = list(dict.fromkeys(ids))
    want = set(ids)
    about = [r for r in rows if r["entity"] in want and r["attribute"] not in SKIP]
    found = {r["entity"] for r in about}
    attrs = {r["attribute"] for r in about}
    named = [r for r in rows if r["attribute"] == store.NAME and r["entity"] in attrs]
    missing = [i for i in ids if i not in found]
    if missing:
        print(f"not found in Trunky ({len(missing)}): " + ", ".join(missing), file=sys.stderr)

    pdir = config.PROJECTS / a.project
    pj = pdir / "project.json"
    meta = json.loads(pj.read_text()) if pj.exists() else {}
    review = meta.get("review") or str(uuid.uuid4())
    own = meta.get("set") or f"{a.project}.csv"
    snap = config.SETS / f"trunky-{a.project}.csv"
    config.SETS.mkdir(parents=True, exist_ok=True)
    with open(snap, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(store.COLUMNS)
        seen = set()
        for r in named + about:
            if r["handle"] not in seen:
                seen.add(r["handle"])
                w.writerow([r[c] for c in store.COLUMNS])
    # Inclusions live in the project's own set, once each (a paper added later from the editor goes there too).
    have = {r["value"] for r in store.current() if r["entity"] == review and r["attribute"] == store.INCLUSION}
    new = [(store.INCLUSION, review, i, "uuid") for i in ids if i in found and i not in have]
    if new:
        store.write(own, new, f"Imported from Trunky ({a.review and 'review ' + a.review or Path(a.ids).name}).")
    pdir.mkdir(parents=True, exist_ok=True)
    meta.update(title=a.title or meta.get("title") or a.project, review=review, set=own)
    pj.write_text(json.dumps(meta, indent=1) + "\n")
    print(f"{a.project}: {len(found)} papers, {len(seen)} statements in {snap.name}; {len(new)} new inclusions")


if __name__ == "__main__":
    main()

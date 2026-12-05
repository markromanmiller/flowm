"""What people entered at Manual, Sheet and Match nodes, read from Trunky statements in manual/answers' shape.

A node that has `terms` (tools/migrate.py, or the page when it first writes) keeps its answers as statements; one that
hasn't (Full text, and nodes no one has answered at yet) still has them in manual/answers. project() gives the two
together, keyed as manual/answers is:
  - Manual: {item or key: {value}}; for a node that sorts items, {whole: {items: {item key: {value}}}}
  - Sheet:  {row key or item: {cells: {column id: value}}} (a reference cell: its row keys, one per line)
  - Match:  {item: {links: [[item, target], ...]}}
Keys are what the page uses: a row's key (its id in the Sheet), "a~b" for a pair of rows, else the item's own id.
The page does the same in answersFromStatements() (web/flow.html): keep them in step.
"""
import re

from . import store, vocab

UID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")


def item_sources_above(flow, nid, by_attr):
    """{item: node id} for the Items by component / Single item nodes upstream of a node (the page's itemSrcsAbove):
    the items a Manual may sort as themselves (this project's, though they're neither included items nor rows)."""
    nodes = {n["id"]: n for n in (flow or {}).get("nodes", [])}
    comp = {}
    for r in by_attr.get(store.COMPONENT, ()):
        comp.setdefault(r["value"], []).append(r["entity"])
    out, seen, todo = {}, set(), [nid]
    while todo:
        i = todo.pop()
        if i in seen:
            continue
        seen.add(i)
        for e in (flow or {}).get("edges", []):
            m = nodes.get(e.get("from")) if e.get("to") == i else None
            if not m:
                continue
            if m.get("kind") == "items":
                es = comp.get(m.get("component"), [])
            elif m.get("kind") == "item":
                es = [m["entity"]] if m.get("entity") else []
            else:
                todo.append(m["id"]); continue
            for x in es:
                out.setdefault(x, m["id"])
    return out


def project(flow, manual, rows, included=None):
    """manual/answers as the page and runner read it. rows: current statements as dicts (store.current()); included: the
    project's items (store.project_items). Linked copies share attributes, so answers about other projects' items (and
    their parts) are there too: only this project's items, their parts, Sheet rows and pairs are placed."""
    nodes = [n for n in (flow or {}).get("nodes", []) if n.get("terms")]
    out = {k: v for k, v in (manual or {}).items() if k not in {n["id"] for n in nodes}}
    if not nodes:
        return out
    by_attr, about = {}, {}
    for r in rows:
        by_attr.setdefault(r["attribute"], []).append(r)
        about.setdefault(r["entity"], []).append(r)
    included = set(included) if included is not None else {r["value"] for r in by_attr.get(store.INCLUSION, [])}
    row_of = {}                                                    # row item -> (sheet id, row key)
    for n in (flow or {}).get("nodes", []):
        if n.get("kind") == "sheet":
            for k, it in ((n.get("terms") or {}).get("rows") or {}).items():
                row_of[it] = (n["id"], k)
            for r in n.get("rows") or []:
                if UID.fullmatch(r["id"]):
                    row_of.setdefault(r["id"], (n["id"], r["id"]))
    whole = {}                                                     # an extraction's item -> the item it is part of
    for r in rows:
        if r["value_type"] == "uuid" and r["entity"] in included:
            whole.setdefault(r["value"], r["entity"])
    one = lambda e, a: next((r["value"] for r in about.get(e, ()) if r["attribute"] == a), None)

    is_pair = lambda e: any(r["attribute"] == store.COMPONENT and r["value"] == vocab.FLOWM_PAIR for r in about.get(e, ()))

    def key(e, d=0):
        if e in row_of:
            return row_of[e][1]
        f, x = one(e, vocab.FIRST), one(e, vocab.NEXT)
        if f and x and d < 4 and any(r["attribute"] == store.COMPONENT and r["value"] == vocab.FLOWM_PAIR for r in about.get(e, ())):
            return key(f, d + 1) + "~" + key(x, d + 1)
        return e

    for n in nodes:
        t, mine = n["terms"], out.setdefault(n["id"], {})
        if n["kind"] == "manual":
            name, isrc = {v: k for k, v in (t.get("options") or {}).items()}, item_sources_above(flow, n["id"], by_attr)
            for r in by_attr.get(t.get("attr"), ()):
                e, v = r["entity"], name.get(r["value"], r["value"]) if r["value_type"] == "uuid" else r["value"]
                w = None if e in isrc or e in row_of or e in included else whole.get(e)   # an item sorted as itself: under itself; a part: its whole
                if not (w or e in included or e in row_of or e in isrc or is_pair(e)):
                    continue                                         # another project's item, or a part of one
                if w:
                    mine.setdefault(w, {}).setdefault("items", {})[key(e)] = {"value": v}
                else:
                    a = mine.setdefault(key(e), {}); a["value"] = v
                    note = one(r["handle"], store.NOTE)               # a note on the answer: aNote of the statement
                    if note:
                        a["note"] = note
        elif n["kind"] == "sheet":
            refs = {c["id"] for c in n.get("columns") or [] if c.get("type") == "ref"}
            own = {it for it, (sid, _) in row_of.items() if sid == n["id"]} if n.get("rows") else None   # a column can be a shared
            for cid, attr in (t.get("columns") or {}).items():                                            # attribute (theName)
                for r in by_attr.get(attr, ()):
                    if own is not None and r["entity"] not in own:
                        continue
                    cells = mine.setdefault(key(r["entity"]), {}).setdefault("cells", {})
                    if cid in refs:
                        cells[cid] = (cells[cid] + "\n" if cells.get(cid) else "") + key(r["value"])
                    else:
                        cells[cid] = r["value"]
        elif n["kind"] == "match":
            for r in by_attr.get(t.get("attr"), ()):                 # Added and Deleted: items in the store, words here
                a = "added" if r["entity"] == vocab.LINK_ADDED else r["entity"]
                b = "deleted" if r["value"] == vocab.LINK_DELETED else r["value"]
                it = b if a == "added" else a
                if it not in whole:
                    continue                                         # a part of another project's item
                mine.setdefault(whole[it], {}).setdefault("links", []).append([a, b])
    return out

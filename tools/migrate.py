"""Move what people entered at Manual, Sheet and Match nodes from manual/answers into Trunky statements (refactor step 4a).

    python3 tools/migrate.py --data DIR [--project P]            what would be written
    python3 tools/migrate.py --data DIR [--project P] --write    write it: the vocabulary, then each project
    python3 tools/migrate.py --data DIR check                    read the statements back and compare with manual/answers

Run it on a copy of the data. It refuses the live folder (FLOWM_DATA in ~/flowm/.env): moving the live data goes
through a running server's flows/additions, with Mark's OK, and isn't done here.

What it writes, per project, in the project's set:
  - each migrated node's FlowMNode (the one calls.py made, or a new one), and aDefinedTerm for every term below;
  - Manual: an attribute (theName: the title, else the question, else "<code> answers"; theIntention: the question);
    choice and yes/no answers get option items (theName, theOptionCriterion) listed with EnumeratedOptions. An answer
    is `<attr> of <paper or item> is <option item>` (text answers: the text). A value that is no longer an option stays
    text, so nothing is lost;
  - Sheet: an attribute per column; a Sheet with rows of its own gets a component (tagged FlowMSheetComponent) and an
    item per row. A cell is `<column> of <row or paper> is <value>`; a reference cell is one statement per row it names;
  - Match: an attribute; each link is `<attr> of <item> is <target>`.
Each answer has its own ProvenanceInfo: recorded at the time it was given, with a note saying who gave it and where.

The flow gets each node's Trunky ids in `terms` (a field linked copies don't compare): {attr, options: {name: item},
columns: {column id: attr}, component, rows: {row key: item}}. A key that is already a UUID is the item itself.
Full text answers (PDFs on file) stay in manual/answers until the papers library moves (step 7).
"""
import argparse, json, os, re, sys, uuid
from pathlib import Path

UID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
u = lambda: str(uuid.uuid4())


def live_data():
    env = Path.home() / "flowm" / ".env"
    for line in (env.read_text().splitlines() if env.exists() else []):
        if line.strip().startswith("FLOWM_DATA="):
            return Path(line.split("=", 1)[1].strip().strip('"\'')).expanduser().resolve()
    return (Path.home() / "flowm" / "data").resolve()


def doc(pdir, name):
    f = pdir / "docs" / (name.replace("/", "__") + ".json")
    if not f.exists():
        return None
    d = json.loads(f.read_text())
    return d.get("data", d) if isinstance(d, dict) else d


def option_names(n):
    if n.get("answerKind") == "yes/no":
        return [("yes", ""), ("no", "")]
    if n.get("answerKind") == "choice":
        return [(str(o.get("name") or "").strip(), str(o.get("crit") or o.get("criterion") or "").strip()) for o in n.get("options") or []
                if str(o.get("name") or "").strip()]
    return []


def plan_project(name, store, vocab, rows):
    """(definition statements, [(recorded, note, statements)], {node id: terms}, counts) for one project."""
    pdir = store.config.PROJECTS / name
    flow, man = doc(pdir, "flows/flow") or {}, doc(pdir, "manual/answers") or {}
    nodes = {n["id"]: n for n in flow.get("nodes", [])}
    node_items = {r["value"]: r["entity"] for r in rows if r["attribute"] == store.FLOWM_NODE_ID}
    defs, answers, terms, count = [], [], {}, {"skipped": []}
    bump = lambda k, by=1: count.__setitem__(k, count.get(k, 0) + by)

    def note_for(n, a, what):
        by, via = a.get("by") or "someone", " on the board" if a.get("via") == "board" else ""
        return f"{what} by {by}{via} at FlowM node {n.get('code') or n['id']} ({name}/{n['id']}); moved from manual/answers by tools/migrate.py."

    # 1. terms for every Sheet with rows or cells, Manual with answers, Match with links
    for nid, n in nodes.items():
        k = n["kind"]
        if n.get("terms") or k not in ("manual", "sheet", "match") or (k != "sheet" or not n.get("rows")) and not man.get(nid):
            continue
        t, code = {}, n.get("code") or nid
        node = node_items.get(f"{name}/{nid}")
        if not node:
            node = u(); defs += [(store.COMPONENT, node, vocab.FLOWM_NODE, "uuid"), (store.FLOWM_NODE_ID, node, f"{name}/{nid}", "str")]
        define = lambda term: defs.append((vocab.A_DEFINED_TERM, node, term, "uuid"))
        title, q = str(n.get("title") or "").strip(), str(n.get("question") or "").strip()
        if k in ("manual", "match"):
            a = t["attr"] = u(); define(a)
            defs.append((store.NAME, a, title or (q[:80] if q else f"{code} {'answers' if k == 'manual' else 'links'}"), "str"))
            if q:
                defs.append((vocab.INTENT, a, q, "str"))
            opts = option_names(n) if k == "manual" else []
            if opts:
                t["options"] = {}
                defs.append((store.COMPONENT, a, vocab.ENUMERATED, "uuid"))
                for oname, crit in opts:
                    o = t["options"][oname] = u()
                    defs += [(store.NAME, o, oname, "str"), (vocab.ENUM_OPTION, a, o, "uuid")]
                    if crit:
                        defs.append((vocab.OPTION_CRITERION, o, crit, "str"))
        if k == "sheet":
            t["columns"] = {}
            for c in n.get("columns") or []:
                a = t["columns"][c["id"]] = u(); define(a)
                defs.append((store.NAME, a, str(c.get("name") or "").strip() or "(unnamed column)", "str"))
            if n.get("rows"):
                comp = t["component"] = u(); define(comp)
                defs.append((store.COMPONENT, comp, vocab.FLOWM_SHEET_COMPONENT, "uuid"))
                if title:
                    defs.append((store.NAME, comp, title, "str"))
                t["rows"] = {}
                for r in n["rows"]:
                    it = r["id"] if UID.fullmatch(r["id"]) else u()
                    t["rows"][r["id"]] = it
                    defs.append((store.COMPONENT, it, comp, "uuid"))
                bump("rows", len(n["rows"]))
        terms[nid] = t

    rowitem = {k: v for t in terms.values() for k, v in (t.get("rows") or {}).items()}
    pairs = {}                                   # (first, next) -> FlowMPair: those in the sets, then those made here
    for e in {r["entity"] for r in rows if r["attribute"] == store.COMPONENT and r["value"] == vocab.FLOWM_PAIR}:
        f = next((r["value"] for r in rows if r["entity"] == e and r["attribute"] == vocab.FIRST), None)
        x = next((r["value"] for r in rows if r["entity"] == e and r["attribute"] == vocab.NEXT), None)
        if f and x:
            pairs.setdefault((f, x), e)

    def item(key):
        """A row key, a paper or item id, or "a~b" (a pair of rows, from a row join): the item it stands for."""
        if UID.fullmatch(key):
            return key
        if "~" in key:
            a, b = (item(x) for x in key.split("~", 1))
            if not (a and b):
                return None
            if (a, b) not in pairs:
                m = pairs[(a, b)] = u()
                defs.extend([(store.COMPONENT, m, vocab.FLOWM_PAIR, "uuid"), (vocab.FIRST, m, a, "uuid"), (vocab.NEXT, m, b, "uuid")])
            return pairs[(a, b)]
        return rowitem.get(key)

    # 2. the answers
    for nid, by in man.items():
        n, t = nodes.get(nid), terms.get(nid)
        if not n:
            count["skipped"].append(f"{nid}: a deleted node ({len(by)} answers)"); continue
        if n.get("terms"):                       # moved already
            continue
        if n["kind"] == "fulltext":
            bump("full text answers left in manual/answers", len(by)); continue
        if not t:
            count["skipped"].append(f"{nid} ({n['kind']}): no terms"); continue

        def value(v):                            # kept as typed: only an option is matched without its spaces
            v = str(v if v is not None else "")
            if not v.strip():
                return None
            o = (t.get("options") or {}).get(v.strip())
            if t.get("options") and not o:
                bump("answers no longer an option (kept as text)")
            return (o, "uuid") if o else (v, "str")

        for key, a in by.items():
            st, ent = [], item(key)
            if n["kind"] == "manual":
                if "value" in a and ent:
                    v = value(a.get("value"))
                    if v:
                        h = u(); st.append((h, t["attr"], ent, *v)); bump("manual answers")
                        if str(a.get("note") or "").strip():          # a note on the answer: aNote of the statement
                            st.append((store.NOTE, h, str(a["note"]).strip(), "str"))
                for ik, ia in (a.get("items") or {}).items():
                    ie, v = item(ik), value(ia.get("value"))
                    if not ie:
                        count["skipped"].append(f"{nid}: item {ik} not found"); continue
                    if v:
                        answers.append((ia.get("at"), note_for(n, ia, "Sorted"), [(t["attr"], ie, *v)])); bump("board item answers")
            elif n["kind"] == "sheet":
                if not ent:
                    count["skipped"].append(f"{nid}: row {key} not found"); continue
                cols = {c["id"]: c for c in n.get("columns") or []}
                for cid, raw in (a.get("cells") or {}).items():
                    attr, c = t["columns"].get(cid), cols.get(cid)
                    raw = str(raw if raw is not None else "")
                    if not raw.strip():
                        continue
                    if not attr:
                        count["skipped"].append(f"{nid}: cell in a deleted column {cid}"); continue
                    if c.get("type") == "ref":
                        for rk in [x.strip() for x in raw.split("\n") if x.strip()]:
                            ri = item(rk)
                            if ri:
                                st.append((attr, ent, ri, "uuid")); bump("reference cells")
                            else:
                                count["skipped"].append(f"{nid}: reference to unknown row {rk}")
                    else:
                        st.append((attr, ent, raw, "str")); bump("cells")
            elif n["kind"] == "match":
                for x, y in a.get("links") or []:
                    st.append((t["attr"], x, y, "uuid")); bump("match links")
            if st:
                answers.append((a.get("at"), note_for(n, a, "Entered" if n["kind"] == "sheet" else "Answered"), st))
    return defs, answers, terms, count


def iso(at):
    """manual/answers times are ISO already (some with Z, some with an offset); keep them as given."""
    return str(at) if at else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", nargs="?", default="plan", choices=["plan", "check"])
    ap.add_argument("--data", required=True)
    ap.add_argument("--project")
    ap.add_argument("--write", action="store_true")
    a = ap.parse_args()
    data = Path(a.data).expanduser().resolve()
    if data == live_data():
        sys.exit("That's the live data folder. Run this on a copy.")
    os.environ["FLOWM_DATA"] = str(data)
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from flowm import config, store, vocab
    store.config = config
    if a.cmd == "check":
        return check(a, store, vocab)
    if a.write:
        out, said = vocab.plan()
        if out:
            store.write(vocab.SET, out, "FlowM's vocabulary for the generic refactor (flowm/vocab.py).")
            print(f"vocabulary: {len(out)} statements")
    rows = store.current()
    for p in store.projects():
        if a.project and p["name"] != a.project:
            continue
        defs, answers, terms, count = plan_project(p["name"], store, vocab, rows)
        skipped = count.pop("skipped")
        n_st = len(defs) + sum(len(s) for _, _, s in answers)
        print(f"{p['name']}: {len(terms)} nodes, {n_st} statements, {count}")
        for s in skipped:
            print("   skipped:", s)
        if not a.write or not terms:
            continue
        if defs:
            store.write(p["set"], defs, "FlowM: terms for Manual, Sheet and Match nodes, moved from the flow by tools/migrate.py.")
        for at, note, st in answers:
            store.write(p["set"], st, note, recorded=iso(at))
        f = config.PROJECTS / p["name"] / "docs" / "flows__flow.json"
        raw = json.loads(f.read_text())
        flow = raw.get("data", raw) if "nodes" not in raw else raw
        for n in flow["nodes"]:
            if n["id"] in terms:
                n["terms"] = terms[n["id"]]
        tmp = f.with_suffix(".tmp"); tmp.write_text(json.dumps(raw, indent=1)); os.replace(tmp, f)


def check(a, store, vocab):
    """Rebuild each migrated node's answers from the statements and compare them with manual/answers."""
    rows = store.current()
    by = {}
    for r in rows:
        by.setdefault((r["attribute"], r["entity"]), []).append(r["value"])
    bad = 0
    for p in store.projects():
        if a.project and p["name"] != a.project:
            continue
        pdir = store.config.PROJECTS / p["name"]
        flow, man = doc(pdir, "flows/flow") or {}, doc(pdir, "manual/answers") or {}
        nodes = {n["id"]: n for n in flow.get("nodes", [])}
        rowitem = {k: v for n in nodes.values() for k, v in ((n.get("terms") or {}).get("rows") or {}).items()}
        def item(k):
            if UID.fullmatch(k):
                return k
            if "~" in k:
                f, x = (item(y) for y in k.split("~", 1))
                return next((e for e in {r["entity"] for r in rows if r["attribute"] == vocab.FIRST and r["value"] == f}
                             if x in by.get((vocab.NEXT, e), [])), None)
            return rowitem.get(k)
        same = diff = 0
        for nid, ans in man.items():
            n = nodes.get(nid); t = (n or {}).get("terms")
            if not t:
                continue
            optname = {v: k for k, v in (t.get("options") or {}).items()}
            back = lambda attr, ent: sorted(optname.get(v, v).strip() for v in by.get((attr, ent), []))
            for key, x in ans.items():
                want, got = [], []
                if n["kind"] == "manual":
                    if str(x.get("value") or "").strip():
                        want.append(("v", key, [str(x["value"]).strip()])); got.append(("v", key, back(t["attr"], item(key))))
                    for ik, ia in (x.get("items") or {}).items():
                        if str(ia.get("value") or "").strip():
                            want.append(("i", ik, [str(ia["value"]).strip()])); got.append(("i", ik, back(t["attr"], item(ik))))
                elif n["kind"] == "sheet":
                    cols = {c["id"]: c for c in n.get("columns") or []}
                    rev = {v: k for k, v in rowitem.items()}
                    for cid, raw in (x.get("cells") or {}).items():
                        raw = str(raw if raw is not None else "").strip()
                        if not raw or cid not in t["columns"]:
                            continue
                        vs = by.get((t["columns"][cid], item(key)), [])
                        if (cols[cid].get("type") == "ref"):
                            want.append(("c", key, cid, sorted(set(s.strip() for s in raw.split("\n") if s.strip()))))
                            got.append(("c", key, cid, sorted(set(rev.get(v, v) for v in vs))))
                        else:
                            want.append(("c", key, cid, [raw])); got.append(("c", key, cid, sorted(v.strip() for v in vs)))
                elif n["kind"] == "match":
                    want.append(("m", sorted(map(tuple, x.get("links") or []))))
                    got.append(("m", sorted({(e, v) for e, _ in x.get("links") or [] for v in by.get((t["attr"], e), [])})))
                for w, g in zip(want, got):
                    if w == g:
                        same += 1
                    else:
                        diff += 1
                        if diff <= 5:
                            print(f"   {p['name']} {nid}: manual/answers {w} | statements {g}")
        bad += diff
        # the reader the runner (and, in step, the page) uses must give manual/answers back, minus who/when/how
        from flowm import answers
        keep = lambda a: {k: v for k, v in a.items() if k in ("value", "cells", "links", "items")}
        strip = lambda a: {**keep(a), **({"items": {i: keep(x) for i, x in a["items"].items()}} if "items" in a else {}),
                           **({"cells": {c: v for c, v in a["cells"].items() if str(v or "").strip() and c in col_ids.get(nid, ())}} if "cells" in a else {})}
        col_ids = {n["id"]: {c["id"] for c in n.get("columns") or []} for n in nodes.values()}
        proj = answers.project(flow, man, rows)
        pdiff = 0
        for nid in [i for i in man if (nodes.get(i) or {}).get("terms")]:
            want = {k: strip(v) for k, v in man[nid].items()}
            want = {k: v for k, v in want.items() if v.get("value") or v.get("items") or v.get("cells") or v.get("links")}
            got = proj.get(nid, {})
            if {k: v for k, v in got.items()} != want:
                pdiff += 1
                for k in sorted(set(want) | set(got))[:400]:
                    if want.get(k) != got.get(k):
                        print(f"   reader {p['name']} {nid} {k}: manual/answers {json.dumps(want.get(k))[:200]} | read {json.dumps(got.get(k))[:200]}"); break
        bad += pdiff
        print(f"{p['name']}: {same} same, {diff} different; reader: {pdiff} nodes different")
    print("same" if not bad else f"{bad} different")


if __name__ == "__main__":
    main()

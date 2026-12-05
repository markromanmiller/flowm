"""Move what people entered at Manual, Sheet and Match nodes from manual/answers into Trunky statements (refactor step 4a).

    python3 tools/migrate.py --data DIR [--project P]            what would be written
    python3 tools/migrate.py --data DIR [--project P] --write    write it: the vocabulary, then each project
    python3 tools/migrate.py --data DIR check                    read the statements back and compare with manual/answers
    python3 tools/migrate.py --data DIR results [--write]        stored Jev and extraction answers (runs/latest) -> statements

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

`run-log` starts each project's runs/log from runs/latest (when the last run was, its calls and cost, when each paper
was last asked), so the totals carry on; runs/latest itself is left in place, unread.

`name-calls` gives every call that has no theName one, as calls.py names new calls ("aCoPresenceMeasure N17.3":
multiplicity, what the values are, node code.call number in the order the node's calls were made). A call several
nodes share is named after the first of them.

`results` (step 4d) writes what runs/latest holds and calls.py didn't already write, through calls.py, each answer
recorded at the time its paper was run: Jev noul and choice answers (JevNoulCall, JevChoiceCall), per item where they
were asked of each answer, and extraction answers from before calls.py (their items get ids then; a per-item Jev answer
finds its item by the item's text). An answer asked with wording the node no longer has needs that wording: it's looked
for in the project's history/; without it the answer is skipped and listed. runs/latest itself is left as it is.
"""
import argparse, json, os, re, sys, uuid
from pathlib import Path

BIND = {"theName": "acf5cebb-8d80-45ad-9a1f-a3dd48682ef6",          # Sheet columns that are Trunky's own attribute (Mark,
        "theDescription": "05d61805-e171-4bdc-a770-3cf2ed75cf44"}   # 2026-12-04); theTiming is not (a FlowM extraction field)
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


def plan_project(name, store, vocab, rows, groups=None):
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
        group = (n.get("link") or {}).get("group")
        if groups is not None and group in groups:   # linked copies share their attribute, options, columns and rows
            t = json.loads(json.dumps(groups[group]))
            for term in [t.get("attr"), t.get("component"), *(t.get("columns") or {}).values()]:
                if term and term not in BIND.values():
                    define(term)
            terms[nid] = t
            continue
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
                bound = BIND.get(str(c.get("name") or "").strip())
                if bound:                            # an existing attribute: used, not defined here
                    t["columns"][c["id"]] = bound; continue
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
        if groups is not None and group:
            groups[group] = t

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
                for x, y in a.get("links") or []:                     # Added and Deleted are items (flowm/vocab.py)
                    st.append((t["attr"], vocab.LINK_ADDED if x == "added" else x, vocab.LINK_DELETED if y == "deleted" else y, "uuid")); bump("match links")
            if st:
                answers.append((a.get("at"), note_for(n, a, "Entered" if n["kind"] == "sheet" else "Answered"), st))
    return defs, answers, terms, count


def dedupe(answers, written, count, store, single):
    """Linked copies share attributes, so a paper answered in both projects would be said twice: say it once. Two
    different answers to the same one-valued question are both kept and listed (none in the data so far)."""
    out = []
    for at, note, st in answers:
        keep, drop = [], set()
        for x in st:
            h, attr, e, v, typ = x if len(x) == 5 else (None, *x)
            if attr == store.NOTE:
                if e not in drop:
                    keep.append(x)
                continue
            seen = written.setdefault((attr, e), set())
            if v in seen:
                if h:
                    drop.add(h)
                count["said once (linked copies)"] = count.get("said once (linked copies)", 0) + 1
                continue
            if seen and attr in single:
                count["skipped"].append(f"two different answers about {e[:8]} under {attr[:8]}: {sorted(seen)[:2]} and {v[:40]}")
            seen.add(v); keep.append(x)
        if keep:
            out.append((at, note, keep))
    return out


def iso(at):
    """manual/answers times are ISO already (some with Z, some with an offset); keep them as given."""
    return str(at) if at else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", nargs="?", default="plan", choices=["plan", "check", "results", "check-results", "name-calls", "run-log", "link-ends", "cited-items", "paper-files", "fulltext-answers", "oadata", "flat-boards", "author-order"])
    ap.add_argument("--data", required=True)
    ap.add_argument("--project")
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--live", action="store_true", help="it is the live folder, on purpose: its server is stopped and it is backed up")
    a = ap.parse_args()
    data = Path(a.data).expanduser().resolve()
    if data == live_data() and not a.live:
        sys.exit("That's the live data folder. Run this on a copy (or, with its server stopped and a backup, --live).")
    os.environ["FLOWM_DATA"] = str(data)
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from flowm import config, papers, store, vocab
    store.config = config
    if a.cmd == "check":
        return check(a, store, vocab)
    if a.cmd == "results":
        return results(a, store, vocab)
    if a.cmd == "check-results":
        return check_results(a, store, vocab)
    if a.cmd == "name-calls":
        return name_calls(a, store, vocab)
    if a.cmd == "run-log":
        return run_log(a, store)
    if a.cmd == "author-order":
        # Papers FlowM added wrote anAuthor statements without Trunky's theAuthorOrder; their order was the order written.
        about = {}
        for r in store.current():
            about.setdefault(r["entity"], []).append(r)
        n, done = 0, set()
        for pr in store.projects():
            st = []
            for pid in store.project_items(pr["name"]):
                if pid in done:
                    continue
                done.add(pid)
                hs = [r["handle"] for r in about.get(pid, ()) if r["attribute"] == papers.AUTHOR]
                if hs and not any(r["attribute"] == papers.AUTHOR_ORDER for r in about.get(pid, ())):
                    st += papers.author_order(pid, hs); n += 1
            if st and a.write:
                store.write(pr["set"], st, "Author order as Trunky's OrderedList (tools/migrate.py author-order).")
        print(f"papers given theAuthorOrder: {n}" + ("" if a.write else " (nothing written; --write to write)"))
        return
    if a.cmd == "flat-boards":
        # A board's part answers were nested under their whole ({whole: {items: {part: answer}}}); the page now keeps
        # each under the part and reads no nesting: move them there. The statements already hold them (plain migration).
        n = 0
        for pr in store.projects():
            f = store.config.PROJECTS / pr["name"] / "docs" / "manual__answers.json"
            if not f.exists():
                continue
            d = json.loads(f.read_text()); man = d.get("data", d)
            flow = doc(store.config.PROJECTS / pr["name"], "flows/flow") or {}
            termed = {x["id"] for x in flow.get("nodes", []) if x.get("terms")}
            for nid, by in man.items():
                for key in [k for k, v in (by or {}).items() if isinstance(v, dict) and "items" in v]:
                    if nid not in termed:
                        sys.exit(f"{pr['name']} {nid}: nested answers but no statements yet; run the plain migration first")
                    v = by[key]; parts = v.pop("items") or {}; n += 1
                    if not any(v.get(k) for k in ("value", "cells", "links", "status")):
                        del by[key]
                    for part, x in parts.items():                # under the part, who and when kept
                        if x and part not in by:
                            by[part] = x
            if a.write:
                f.write_text(json.dumps(d))
        print(f"nested board entries: {n}" + ("" if a.write else " (nothing written; --write to write)"))
        return
    if a.cmd == "oadata":
        from flowm import oadata
        n, docs_n = 0, 0
        for pr in store.projects():
            docs = store.config.PROJECTS / pr["name"] / "docs"
            for f in sorted(docs.glob("oadata__*.json")):
                d = json.loads(f.read_text()); nid = f.stem.split("__", 1)[1]; docs_n += 1
                if not a.write:
                    continue
                n += oadata.record(pr["name"], d, recorded=d.get("at"))
                af = docs / "flows__additions.json"          # the node keeps when it last fetched (through additions)
                adds = json.loads(af.read_text()) if af.exists() else {"items": []}
                adds.setdefault("items", []).append({"id": f"oadata-at-{nid}", "label": "OpenAlex data: when it last fetched",
                                                     "nodes": [], "edges": [], "patches": [{"node": nid, "set": {"oaAt": d.get("at")}}]})
                af.write_text(json.dumps(adds)); f.unlink()
        print(f"OpenAlex data docs: {docs_n}; statements written: {n}" + ("" if a.write else " (nothing written; --write to write)"))
        return
    if a.cmd == "fulltext-answers":
        n, dropped = 0, 0
        for pr in store.projects():
            docs = store.config.PROJECTS / pr["name"] / "docs"
            try:
                fl = json.loads((docs / "flows__flow.json").read_text()); fl = fl.get("data", fl)
                mf = docs / "manual__answers.json"; man = json.loads(mf.read_text())
            except FileNotFoundError:
                continue
            inner = man.get("data", man) if isinstance(man, dict) else {}
            ft = [x["id"] for x in fl.get("nodes", []) if x["kind"] == "fulltext" or (x["kind"] == "manual" and x.get("answerKind") == "full text")]
            have = {r["entity"] for r in store.current(nil=True) if r["attribute"] == papers.FULLTEXT_LOC}
            for nid in ft:
                for pid, ans in (inner.get(nid) or {}).items():
                    if ans.get("value") == "cannot" and pid not in have:
                        n += 1; have.add(pid)
                        if a.write:
                            store.write(pr["set"], [(papers.FULLTEXT_LOC, pid, store.NIL, "uuid")],
                                        f"Can't get its full text (said by {ans.get('by') or 'someone'} at {nid}; moved from manual/answers).",
                                        recorded=ans.get("at"))
                if nid in inner:
                    dropped += 1
                    if a.write:
                        del inner[nid]
            if a.write and ft:
                mf.write_text(json.dumps(man))
        print(f"can't-get answers to statements: {n}; Full text nodes dropped from manual/answers: {dropped}" + ("" if a.write else " (nothing written; --write to write)"))
        return
    if a.cmd == "paper-files":
        from flowm import arxiv, fulltext
        n = {"pdf": 0, "fulltext": 0, "arxiv": 0}
        for pr in store.projects():
            vals = {}
            ps = papers.project_papers(pr["name"])
            vals = store.values([p["id"] for p in ps])
            st = []
            for p in ps:
                v = vals.get(p["id"], {})
                pdf = config.PDFS / f"{p['id']}.pdf"
                if pdf.exists() and not v.get(papers.PDF):
                    st.append((papers.PDF, p["id"], f"pdfs/{pdf.name}", "str")); n["pdf"] += 1; v[papers.PDF] = [1]
                if fulltext.has(p["id"]) and not v.get(papers.FULLTEXT_LOC):
                    st.append((papers.FULLTEXT_LOC, p["id"], str(fulltext.path(p["id"]).relative_to(config.DATA)), "str")); n["fulltext"] += 1
                    v[papers.FULLTEXT_LOC] = [1]
                aid = not v.get(papers.ARXIV) and arxiv.arxiv_id(p)
                if aid:
                    st.append((papers.ARXIV, p["id"], aid, "str")); n["arxiv"] += 1; v[papers.ARXIV] = [aid]
            if st and a.write:
                store.write(pr["set"], st, "FlowM: files and arXiv IDs already on hand, as statements (tools/migrate.py paper-files).")
        print(f"to write: {n}" + ("" if a.write else " (nothing written; --write to write)"))
        return
    if a.cmd == "cited-items":
        items = papers.oa_items()
        n = papers.cited_to_items(items) if a.write else sum(1 for r in store.current() if r["attribute"] == papers.CITED and r["value_type"] == "str" and papers._oa(r["value"]) in items)
        print(f"aCitedWork naming an item by its OpenAlex ID: {n}" + ("" if a.write else " (nothing written; --write to write)"))
        return
    if a.cmd == "link-ends":
        return link_ends(a, store, vocab)
    if a.write:
        out, said = vocab.plan()
        if out:
            store.write(vocab.SET, out, "FlowM's vocabulary for the generic refactor (flowm/vocab.py).")
            print(f"vocabulary: {len(out)} statements")
    rows = store.current()
    groups, written = {}, {}                     # link group -> shared terms; (attr, item) -> values written (linked copies)
    for p in store.projects():
        if a.project and p["name"] != a.project:
            continue
        defs, answers, terms, count = plan_project(p["name"], store, vocab, rows, groups)
        flow = doc(config.PROJECTS / p["name"], "flows/flow") or {}
        single = {t["attr"] for nid, t in terms.items() if t.get("attr") and next((n for n in flow.get("nodes", []) if n["id"] == nid), {}).get("kind") == "manual"}
        single |= {a for nid, t in terms.items() for cid, a in (t.get("columns") or {}).items()
                   if not any(c["id"] == cid and c.get("type") == "ref" for n in flow.get("nodes", []) if n["id"] == nid for c in n.get("columns") or [])}
        answers = dedupe(answers, written, count, store, single)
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
                if isinstance(n.get("link"), dict) and isinstance(n["link"].get("base"), dict):
                    n["link"]["base"]["terms"] = terms[n["id"]]     # agreed with its copies: they have the same terms
        tmp = f.with_suffix(".tmp"); tmp.write_text(json.dumps(raw, indent=1)); os.replace(tmp, f)


def link_ends(a, store, vocab):
    """Links migrated before Added and Deleted were items said `<attr> of <item> is deleted` (and `of added`), not
    UUIDs: write each again with the item (flowm/vocab.py), the old statement replaced."""
    import uuid as U
    vw, _ = vocab.plan()
    if vw and a.write:
        store.write(vocab.SET, vw, "FlowM's vocabulary for the generic refactor (flowm/vocab.py).")
    rows = store.current()
    for p in (x["name"] for x in store.projects()):
        fl = (doc(Path(store.config.PROJECTS) / p, "flows/flow") or {})
        attrs = {(n.get("terms") or {}).get("attr") for n in fl.get("nodes", []) if n["kind"] == "match"} - {None}
        st = []
        for r in rows:
            if r["attribute"] in attrs and (r["value"] == "deleted" or r["entity"] == "added"):
                h = str(U.uuid4())
                st += [(h, r["attribute"], vocab.LINK_ADDED if r["entity"] == "added" else r["entity"],
                        vocab.LINK_DELETED if r["value"] == "deleted" else r["value"], "uuid"), (store.REPLACEMENT, r["handle"], h, "uuid")]
        print(f"{p}: {len(st) // 2} links to rewrite" + ("" if a.write or not st else " (nothing written; --write to write)"))
        if st and a.write:
            store.write(f"{p}.csv", st, "FlowM: Link ends as items (tools/migrate.py link-ends).")


def run_log(a, store):
    """runs/log from runs/latest, for projects that don't have one yet (see the module notes)."""
    from flowm import config
    for p in store.projects():
        if a.project and p["name"] != a.project:
            continue
        pdir = config.PROJECTS / p["name"]
        if (pdir / "docs" / "runs__log.json").exists():
            print(f"{p['name']}: has a run log"); continue
        lat = doc(pdir, "runs/latest") or {}
        log = {k: lat[k] for k in ("ranAt", "lastCalls", "lastCost", "calls", "cost") if k in lat}
        log["itemRanAt"] = dict(lat.get("paperRanAt") or {})
        print(f"{p['name']}: {log.get('calls', 0)} calls, ${log.get('cost', 0)}, {len(log['itemRanAt'])} items")
        if a.write:
            f = pdir / "docs" / "runs__log.json"; tmp = f.with_suffix(".tmp")
            tmp.write_text(json.dumps(log, indent=1)); os.replace(tmp, f)   # as flowm/execute.py writes it


def name_calls(a, store, vocab):
    """theName for every call without one (see the module notes)."""
    from flowm import calls as C, config
    rows = store.current()
    by_ent = {}
    for r in rows:
        by_ent.setdefault(r["entity"], []).append(r)
    names = store.names()
    named = {r["entity"] for r in rows if r["attribute"] == store.NAME}
    ext, comp_attr = C.KNOWN["FlowMExtraction"], C.KNOWN["theItemComponent"]
    total = 0
    for p in store.projects():
        if a.project and p["name"] != a.project:
            continue
        flow = doc(config.PROJECTS / p["name"], "flows/flow") or {}
        nodes = {n["id"]: n for n in flow.get("nodes", [])}
        st, said = [], []
        for r in rows:
            if r["attribute"] != store.FLOWM_NODE_ID or not str(r["value"]).startswith(p["name"] + "/"):
                continue
            nid = r["value"].split("/", 1)[1]
            n = nodes.get(nid) or {"id": nid, "code": nid}               # a node since deleted: named by its id
            calls = [x["value"] for x in by_ent.get(r["entity"], []) if x["attribute"] == vocab.A_CALL]
            for i, c in enumerate(calls, 1):
                if c in named:
                    continue
                kinds = {x["value"] for x in by_ent.get(c, []) if x["attribute"] == store.COMPONENT}
                kind = "noul" if vocab.JEV_NOUL_CALL in kinds else "choice" if vocab.JEV_CHOICE_CALL in kinds else "extract" if ext in kinds else None
                if not kind:
                    continue
                comp = next((x["value"] for x in by_ent.get(c, []) if x["attribute"] == comp_attr), None)
                cname = (names.get(comp) or C.UNNAMED) if comp else None
                name = C.call_name(n, kind, cname, i)
                st.append((store.NAME, c, name, "str")); named.add(c); said.append(name)
        print(f"{p['name']}: {len(st)} calls to name" + (": " + ", ".join(said) if said else ""))
        total += len(st)
        if a.write and st:
            store.write(p["set"], st, "FlowM: names for calls made before calls were named (tools/migrate.py name-calls).")
    print(f"{total} in all" + ("" if a.write else " (nothing written; --write to write)"))


def utc(t):
    import datetime as dt
    try:
        x = dt.datetime.fromisoformat(str(t).replace("Z", "+00:00"))
        return (x if x.tzinfo else x.replace(tzinfo=dt.timezone.utc)).astimezone(dt.timezone.utc).isoformat(timespec="seconds")
    except ValueError:
        return None


def old_state(src_n, it, title):
    """runner.py item_state, from an item as runs/latest kept it: what Jev read for one answer."""
    fields = "".join(f"\n{k}: {v}" for k, v in it.items() if k not in ("text", "quotes", "id") and v not in (None, ""))
    quotes = "\n".join(f'- "{q["quote"]}"' for q in it.get("quotes", []) if isinstance(q, dict) and q.get("quote"))
    return (f"Paper: {title}\nOne {src_n.get('target') or 'answer'} this paper reports: {it.get('text')}{fields}" +
            (f"\nPassages from the paper:\n{quotes}" if quotes else ""))


def new_state(src_n, item, title, by_ent, pid, store, C):
    """itemState() in flow.html, from the item's statements: what the page sends Jev for one answer now."""
    K = C.KNOWN
    one = lambda e, a: next((r["value"] for r in by_ent.get(e, ()) if r["attribute"] == a), None)
    call = next((r["attribute"] for r in by_ent.get(pid, ()) if r["value"] == item), None)
    fields = [(one(r["value"], store.NAME), r["value"]) for r in by_ent.get(call, ()) if r["attribute"] == K["anItemField"]]
    it = {"id": item, "text": one(item, K["theAnswerText"]) or ""}
    quotes = [one(r["value"], K["theDescription"]) or "" for r in by_ent.get(item, ()) if r["attribute"] == K["aSupportingQuote"]]
    for name, attr in fields:
        v = one(item, attr)
        if v is not None:
            it[name] = v
    body = "".join(f"\n{k}: {v}" for k, v in it.items() if k not in ("text", "id") and v not in (None, ""))
    qs = "\n".join(f'- "{q}"' for q in quotes if q)
    return f"Paper: {title}\nOne {src_n.get('target') or 'answer'} this paper reports: {it['text']}{body}" + (f"\nPassages from the paper:\n{qs}" if qs else "")


def item_digests(n, x, pid, res, nodes, edges, title, items, store, C):
    """{item: digest} for one paper's per-item answers. runs/latest kept one hash of all the items' texts joined: if the
    items it holds still give that hash, the answers were current, and each gets the digest of the text the page would
    send for it now; if not, they were stale, and get a digest no text has. None: a source this can't rebuild."""
    kind, key = C.source_of(nodes, edges, n)
    a = (res.get(pid) or {}).get(key) or {}
    if kind == "fill":
        its = a.get("items") or []
        olds, new = [it.get("text") or "" for it in its], {it["id"]: C.digest_of(it.get("text") or "") for it in its if it.get("id")}
    elif kind in ("items", "olditems"):
        its = a.get("items") or [] if kind == "items" else [it for o in a.get("old") or [] for it in o.get("items") or []]
        rows = store.current(nil=True); by_ent = {}
        for r in rows:
            by_ent.setdefault(r["entity"], []).append(r)
        olds = [old_state(nodes[key], it, title) for it in its]
        new = {e: C.digest_of(new_state(nodes[key], e, title, by_ent, pid, store, C)) for e in items}
    else:
        return None
    if C.digest_of("\n\n".join(olds)) == x.get("inputHash"):
        return {e: new[e] for e in items if e in new}
    return {e: "stale-" + str(x.get("inputHash") or "")[:6] for e in items}


def newer(store, rows, there, x, when):
    """A shared call already has an answer about this paper, moved from another project's runs/latest: is this one,
    asked about different text, more recent? Then it replaces that one (record_jev ends it)."""
    from flowm import vocab
    dig = {r["entity"]: r["value"] for r in rows if r["attribute"] == vocab.THE_INPUT_DIGEST}
    if not x.get("inputHash") or any(dig.get(r["handle"]) == x["inputHash"] for r in there):
        return False
    prov = {r["entity"]: r["value"] for r in rows if r["attribute"] == store.PROVENANCE}
    rec = {r["entity"]: r["value"] for r in rows if r["attribute"] == store.RECORDED}
    at = [rec.get(prov.get(r["handle"])) for r in there]
    return all(t and store._time(t) < store._time(when) for t in at)


def results(a, store, vocab):
    from flowm import calls as C, runner
    for p in store.projects():
        if a.project and p["name"] != a.project:
            continue
        pdir = store.config.PROJECTS / p["name"]
        flow, lat = doc(pdir, "flows/flow") or {}, doc(pdir, "runs/latest") or {}
        nodes = {n["id"]: n for n in flow.get("nodes", [])}
        res = lat.get("results") or {}
        if not isinstance(res, dict) or not res:
            continue
        for n in nodes.values():
            if n["kind"] in runner.ASKED_WITH:
                n["model"] = store.config.model_of(n)           # as the runner resolves it before taking signatures
        reads = C.with_inputs({**flow, "nodes": [{**n, "inactive": False} for n in flow.get("nodes", [])]}, p["name"])
        from flowm import routes
        edges = routes.through(list(flow.get("nodes", [])), [e for e in flow.get("edges", []) if e["from"] in reads and e["to"] in reads])
        for n in nodes.values():                       # what each question reads, in its call's definition
            if "_input" in reads.get(n["id"], {}):
                n["_input"] = reads[n["id"]]["_input"]
        history = sorted((pdir / "history").glob("flow-*.json")) if (pdir / "history").exists() else []
        older = {}                                     # (node id, sig) -> that version of the node, from history

        def version(nid, sig):
            if (nid, sig) not in older:
                older[(nid, sig)] = None
                for f in reversed(history):
                    try:
                        h = json.loads(f.read_text()); h = h.get("data", h)
                    except ValueError:
                        continue
                    m = next((x for x in h.get("nodes", []) if x.get("id") == nid), None)
                    if m:
                        m = {**m, "model": store.config.model_of(m), **({"_input": nodes[nid]["_input"]} if "_input" in nodes.get(nid, {}) else {})}
                        if runner.sig(m) == sig:
                            older[(nid, sig)] = m; break
            return older[(nid, sig)]

        count, skipped, item_of = {}, {}, {}       # item_of: (paper, item text) -> item id
        bump = lambda d, k, by=1: d.__setitem__(k, d.get(k, 0) + by)
        order = sorted(nodes.values(), key=lambda n: n["kind"] != "extract")      # extractions first: their items get ids
        for n in order:
            if n["kind"] not in runner.ASKED_WITH:
                continue
            for pid, r in res.items():
                x = (r or {}).get(n["id"])
                if not isinstance(x, dict) or x.get("error") or "sig" not in x:
                    continue
                if n["kind"] == "extract":
                    for it in x.get("items") or []:
                        if it.get("id") and it.get("text"):
                            item_of.setdefault((pid, str(it["text"]).strip()), it["id"])
                    if x.get("call"):                  # calls.py wrote it; an empty answer it didn't: write nil
                        empty = not (x.get("items") if n.get("multi") else str(x.get("answer") or "").strip())
                        if a.write and empty and not any(r["attribute"] == x["call"] and r["entity"] == pid for r in store.current(nil=True)):
                            store.write(p["name"] and store.project(p["name"])["set"], [(x["call"], pid, store.NIL, "uuid")],
                                        f"FlowM: {n.get('code') or n['id']} found nothing; moved from runs/latest by tools/migrate.py.",
                                        recorded=utc((lat.get("paperRanAt") or {}).get(pid) or lat.get("ranAt")))
                            bump(count, "empty answers (nil)")
                        if a.write and x.get("inputHash"):   # and the digest of the text it read, on each answer statement
                            cur = store.current(nil=True)
                            dug = {r["entity"] for r in cur if r["attribute"] == vocab.THE_INPUT_DIGEST}
                            st = [(vocab.THE_INPUT_DIGEST, r["handle"], x["inputHash"], "str") for r in cur
                                  if r["attribute"] == x["call"] and r["entity"] == pid and r["handle"] not in dug]
                            if st:
                                store.write(store.project(p["name"])["set"], st, f"FlowM: digests of the text {n.get('code') or n['id']} read, "
                                            "from runs/latest, by tools/migrate.py.", recorded=utc((lat.get("paperRanAt") or {}).get(pid) or lat.get("ranAt")))
                                bump(count, "digests on earlier extraction answers")
                        continue
                m = n if runner.sig(n) == x["sig"] else version(n["id"], x["sig"])
                if not m:
                    bump(skipped, f"{n.get('code')} ({n['id']}): asked with wording no longer known"); continue
                when = utc((lat.get("paperRanAt") or {}).get(pid) or lat.get("ranAt"))
                note = f"FlowM: {n.get('code') or n['id']}'s answer, moved from runs/latest by tools/migrate.py."
                if not a.write:
                    bump(count, n["kind"] + (" per item" if x.get("perItem") else "")); continue
                if n["kind"] == "extract":
                    if m is not n:
                        bump(skipped, f"{n.get('code')}: an extraction asked with older wording"); continue
                    call = C.call_for(p["name"], n)
                    rows = store.current(nil=True)
                    have = [r["value"] for r in rows if r["attribute"] == call and r["entity"] == pid]
                    if have:                           # moved already: its items, for the per-item answers below
                        texts = {r["entity"]: r["value"].strip() for r in rows if r["attribute"] == C.KNOWN["theAnswerText"] and r["entity"] in set(have)}
                        for mid in [h for h in have if h != store.NIL]:
                            item_of.setdefault((pid, texts.get(mid, "")), mid)
                        continue
                    made = C.record(p["name"], n, call, pid, x, recorded=when, note=note, digest=x.get("inputHash"))
                    for it, mid in zip(x.get("items") or [], made):
                        item_of.setdefault((pid, str(it.get("text") or "").strip()), mid)
                    bump(count, "extraction answers")
                    continue
                call = C.jev_call_for(p["name"], n, want=C.jev_def(m), note=f"FlowM: {n.get('code') or n['id']}'s call, moved by tools/migrate.py.")
                rows = store.current()
                there = [r for r in rows if r["attribute"] == call and r["entity"] == pid]
                if there and (x.get("perItem") is not None or not newer(store, rows, there, x, when)):
                    continue                           # moved already (a shared call: by this project or another, as recently)
                if x.get("perItem") is not None:
                    pairs = []
                    for it in x["perItem"]:
                        e = it.get("id") or item_of.get((pid, str(it.get("text") or "").strip()))
                        if e:
                            pairs.append((e, it))
                        else:
                            bump(skipped, f"{n.get('code')}: a per-item answer whose item has no id")
                    if pairs and not any(r["attribute"] == call and r["entity"] in {e for e, _ in pairs} for r in rows):
                        title = next((q["title"] for q in lat.get("papers") or [] if q["id"] == pid), "")
                        dg = item_digests(n, x, pid, res, reads, edges, title, [e for e, _ in pairs], store, C)
                        bump(count, "per-item digests: " + ("none" if dg is None else "stale" if any(str(v).startswith("stale") for v in dg.values()) else "current"), len(pairs))
                        bump(count, f"{n['kind']} per-item answers", C.record_jev(p["name"], n, call, pairs, recorded=when, note=note, digests=dg) and len(pairs))
                else:
                    C.record_jev(p["name"], n, call, [(pid, x)], recorded=when, note=note,   # per-item answers have none: one
                                 digests={pid: x["inputHash"]} if x.get("inputHash") else None)   # hash covered all the items
                    bump(count, f"{n['kind']} answers")
        print(f"{p['name']}: {count}")
        for k, v in skipped.items():
            print(f"   skipped {v}: {k}")


def check_results(a, store, vocab):
    """Every stored Jev and extraction answer in runs/latest, read back from the statements under its node's calls."""
    from flowm import calls as C
    rows = store.current()
    by_ent, under = {}, {}
    for r in rows:
        by_ent.setdefault(r["entity"], []).append(r)
        under.setdefault((r["attribute"], r["entity"]), []).append(r["value"])
    bad = 0
    for p in store.projects():
        if a.project and p["name"] != a.project:
            continue
        pdir = store.config.PROJECTS / p["name"]
        flow, lat = doc(pdir, "flows/flow") or {}, doc(pdir, "runs/latest") or {}
        res = lat.get("results") or {}
        if not isinstance(res, dict):
            continue
        nodes = {n["id"]: n for n in flow.get("nodes", [])}
        node_item = {r["value"]: r["entity"] for r in rows if r["attribute"] == store.FLOWM_NODE_ID}
        calls = lambda nid: [r["value"] for r in by_ent.get(node_item.get(f"{p['name']}/{nid}"), []) if r["attribute"] == vocab.A_CALL]
        same = diff = 0
        def cmp(what, want, got):
            nonlocal same, diff
            if want == got:
                same += 1
            else:
                diff += 1
                if diff <= 5:
                    print(f"   {p['name']} {what}: runs/latest {str(want)[:120]} | statements {str(got)[:120]}")
        texts = {}                                       # item -> its answer text
        for r in rows:
            if r["attribute"] == C.KNOWN["theAnswerText"]:
                texts[r["entity"]] = r["value"].strip()
        for pid, rr in res.items():
            for nid, x in (rr or {}).items():
                n = nodes.get(nid)
                if not n or not isinstance(x, dict) or x.get("error") or "sig" not in x or n["kind"] not in ("noul", "choice", "extract"):
                    continue
                cs = [x["call"]] if x.get("call") else calls(nid)      # an answer calls.py wrote names its call; earlier calls keep theirs
                vals = lambda e: [v for c in cs for v in under.get((c, e), [])]
                if n["kind"] == "extract":
                    if n.get("multi"):
                        cmp(f"{nid} {pid[:8]} items", [str(i.get("text") or "").strip() for i in x.get("items") or []], [texts.get(v, "") for v in vals(pid)])
                    elif str(x.get("answer") or "").strip() and not str(x["answer"]).startswith("[the model's answer could not be read"):
                        cmp(f"{nid} {pid[:8]}", [str(x["answer"]).strip()], vals(pid))
                    continue
                item_by_text = {texts.get(v, ""): v for c in calls_extract(nodes, calls, pid, under) for v in [c]} if x.get("perItem") else {}
                for e, ans in ([(it.get("id") or item_by_text.get(str(it.get("text") or "").strip()), it) for it in x["perItem"]] if x.get("perItem") is not None else [(pid, x)]):
                    if not e:
                        continue
                    if n["kind"] == "noul":
                        cmp(f"{nid} {e[:8]}", [f"{float(ans['noul']):.6g}"] if ans.get("noul") is not None else [], vals(e))
                    else:
                        ch = {}
                        for c in cs:
                            ch.update(C.jev_choices(c, by_ent))
                        name = {v: k for k, v in ch.items()}
                        cmp(f"{nid} {e[:8]} best", [ans.get("choice")] if ans.get("choice") in ch else [], [name.get(v, v) for v in vals(e)])
                        cmp(f"{nid} {e[:8]} probabilities", {k: f"{float(v):.6g}" for k, v in (ans.get("probabilities") or {}).items() if k in ch and v is not None},
                            {k: under.get((cid, e), [None])[-1] for k, cid in ch.items() if under.get((cid, e))})
        bad += diff
        print(f"{p['name']}: {same} same, {diff} different")
    print("same" if not bad else f"{bad} different")


def calls_extract(nodes, calls, pid, under):
    """The items every extraction of this paper made (for finding a per-item answer's item by its text)."""
    return [v for nid, n in nodes.items() if n["kind"] == "extract" and n.get("multi") for c in calls(nid) for v in under.get((c, pid), [])]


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
        keyed = set(rowitem)                                                      # row keys the flow still uses as keys
        for h in sorted((pdir / "history").glob("flow-*.json"), reverse=True):   # the page drops terms.rows once a Sheet's
            try:                                                                  # rows are items; older keys are in history
                hn = json.loads(h.read_text()).get("nodes", [])
            except Exception:
                continue
            for n in hn:
                for k, v in ((n.get("terms") or {}).get("rows") or {}).items():
                    rowitem.setdefault(k, v)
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
                    ends = lambda e: vocab.LINK_ADDED if e == "added" else e
                    got.append(("m", sorted({(e, "deleted" if v == vocab.LINK_DELETED else v) for e, _ in x.get("links") or [] for v in by.get((t["attr"], ends(e)), [])})))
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
        keep = lambda a: {k: v for k, v in a.items() if k in ("value", "cells", "links")}
        strip = lambda a: {**keep(a), **({"cells": {c: v for c, v in a["cells"].items() if str(v or "").strip() and c in col_ids.get(nid, ())}} if "cells" in a else {})}

        def flat(by):          # a board's parts are under themselves; an older doc nested them under their whole
            out = {}
            for k, v in by.items():
                for ik, x in (v.get("items") or {}).items():
                    out[ik] = keep(x)
                if v.get("value") or v.get("cells") or v.get("links"):
                    out[k] = strip(v)
            return out
        col_ids = {n["id"]: {c["id"] for c in n.get("columns") or []} for n in nodes.values()}
        mine = set(store.project_items(p["name"]))
        ours = mine | {r["value"] for r in rows if r["value_type"] == "uuid" and r["entity"] in mine}   # and their parts (answers.project's whole)
        proj = answers.project(flow, man, rows, included=mine)
        pdiff = 0
        for nid in [i for i in man if (nodes.get(i) or {}).get("terms")]:
            want = {(rowitem[k] if k in rowitem and k not in keyed else k): v for k, v in flat(man[nid]).items()}   # rows now items
            group = (nodes[nid].get("link") or {}).get("group")
            for q in (store.projects() if group else []):    # a linked copy shares its group's answers about its papers
                qf, qm = doc(store.config.PROJECTS / q["name"], "flows/flow") or {}, doc(store.config.PROJECTS / q["name"], "manual/answers") or {}
                for m in qf.get("nodes", []):
                    if q["name"] != p["name"] and (m.get("link") or {}).get("group") == group:
                        for k, v in flat(qm.get(m["id"]) or {}).items():
                            if k in ours and k not in want:
                                want[k] = v
            want = {k: v for k, v in want.items() if v.get("value") or v.get("cells") or v.get("links")}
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

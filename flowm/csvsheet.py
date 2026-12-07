"""CSV sheet node: an uploaded table, its rows written as items and its cells as statements.

The file is kept in the project's folder (uploads/<node id>.csv), never sent anywhere. The node's spec says how it maps:

    {component, componentName,            the items' component (minted, named componentName, the first time)
     key: [header], label: [header],      the columns that identify a row (theSourceRowKey), and those its name is made of
     columns: [{col, name, attr?, link?: {tc, ta}}]}
                                          each column's attribute (minted when missing; a blank name: not imported) and,
                                          optionally, the items its values are ids of: an ExternalIDRule (flowm/rewrite.py)
                                          from this attribute to the item of component tc whose attribute ta is that value

Writing is a sync, so uploading the same file again writes nothing: a row is found again by its key; a value that
differs replaces the old one (aReplacement), an emptied cell or a row no longer in the file loses its statement
(theRemovalTime), and a value a rule rewrote into an item counts as unchanged while that item still has the id.

    POST /api/csv/file?node=&name=   the file's text as the body -> {file, headers, rows}
    POST /api/csv/plan {node, spec, write?}   -> {file, headers, rows, new, changed, removed, renamed, rules, error?}
                                                 and, written, {component, attrs: {header: attribute}}
"""
import csv, datetime as dt, io, json, uuid

from . import config, rewrite, store

ROW_KEY = "80b6f91b-93f8-4eee-ab76-9c7583daf281"          # theSourceRowKey
FLOWM_NODE = "f69b4321-0364-4ae4-b81a-5b6b8fa4d794"
INTENT = "9ca34038-1a65-4ede-88c5-1492ab4bc249"            # theIntention
VOCAB = [(ROW_KEY, "theSourceRowKey", "Points from an item made from a row of an uploaded table (a CSV sheet node) to that "
          "row's key: the values of the table's key columns, joined by ' | '. Uploading the table again finds the item by it.")]
MAX_BYTES = 20 * 1024 * 1024


def _path(project, node):
    return config.PROJECTS / project / "uploads" / f"{node}.csv"


def save_file(project, node, name, data):
    if len(data) > MAX_BYTES:
        return {"error": "That file is over 20 MB."}
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return {"error": "Send the CSV as UTF-8 text."}
    p = _path(project, node)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    p.with_suffix(".json").write_text(json.dumps({"name": name, "at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")}))
    return info(project, node)


def _read(project, node):
    p = _path(project, node)
    if not p.exists():
        return None, [], []
    r = csv.reader(io.StringIO(p.read_text(encoding="utf-8")))
    rows = [x for x in r]
    if not rows:
        return {}, [], []
    heads = [h.strip() for h in rows[0]]
    keep = [i for i, h in enumerate(heads) if h]          # a trailing comma makes a column with no name: not data
    meta = json.loads(p.with_suffix(".json").read_text()) if p.with_suffix(".json").exists() else {}
    body = [{heads[i]: (x[i] if i < len(x) else "").strip() for i in keep} for x in rows[1:] if any(c.strip() for c in x)]
    return meta, [heads[i] for i in keep], body


def info(project, node):
    meta, heads, body = _read(project, node)
    return {"file": meta, "headers": heads, "rows": len(body)} if meta is not None else {"file": None, "headers": [], "rows": 0}


def plan(project, node, spec, write=False):
    meta, heads, body = _read(project, node)
    out = {"file": meta, "headers": heads, "rows": len(body), "new": 0, "changed": 0, "removed": 0, "renamed": 0, "rules": 0}
    if meta is None:
        return {**out, "error": "Upload a CSV file."}
    cols = [c for c in spec.get("columns") or [] if str(c.get("name") or "").strip() and c.get("col") in heads]
    key, label = [k for k in spec.get("key") or [] if k in heads], [k for k in spec.get("label") or [] if k in heads]
    if not key:
        return {**out, "error": "Tick the key: the column(s) that tell one row from another."}
    keys = {}
    for i, r in enumerate(body):
        k = " | ".join(r[c] for c in key)
        if k in keys:
            return {**out, "error": f"Rows {keys[k] + 2} and {i + 2} have the same key ({k}): tick more key columns."}
        keys[k] = i
    p = store.project(project)
    rows = store.current()
    about = {}
    for r in rows:
        about.setdefault(r["entity"], []).append(r)
    one = lambda e, a: next((r for r in about.get(e, ()) if r["attribute"] == a), None)
    st, mints = [], {}
    node_ref = f"{project}/{node}"
    nitem = next((r["entity"] for r in rows if r["attribute"] == store.FLOWM_NODE_ID and r["value"] == node_ref), None)
    if not nitem:
        nitem = str(uuid.uuid4()); st += [(store.COMPONENT, nitem, FLOWM_NODE, "uuid"), (store.FLOWM_NODE_ID, nitem, node_ref, "str")]
    defines = {r["value"] for r in about.get(nitem, ()) if r["attribute"] == store.DEFINED_TERM}

    def term(cur, name, intent=None):                  # a term this node uses: minted, or renamed if the node made it
        nonlocal st
        name = str(name or "").strip()
        if cur and (cur in about or cur in mints.values()):
            old = one(cur, store.NAME)
            if cur in defines and name and (not old or old["value"] != name):
                h = str(uuid.uuid4()); st.append((h, store.NAME, cur, name, "str")); out["renamed"] += 1
                if old:
                    st.append((store.REPLACEMENT, old["handle"], h, "uuid"))
            return cur
        x = str(uuid.uuid4())
        st += [(store.DEFINED_TERM, nitem, x, "uuid"), (store.NAME, x, name, "str")] + ([(INTENT, x, intent, "str")] if intent else [])
        return x
    comp = term(spec.get("component"), spec.get("componentName") or "UploadedTableRow",
                f"Tags an item made from one row of an uploaded table ({(meta or {}).get('name') or 'a CSV file'}) by a CSV sheet node.")
    attrs = {c["col"]: term(c.get("attr"), c["name"]) for c in cols}
    out["component"], out["attrs"] = comp, attrs
    # links: an ExternalIDRule per linked column, unless one says it already
    have = {(r["sc"], r["sa"], r["tc"], r["ta"]) for r in rewrite.rules(rows)}
    linked = {}
    for c in cols:
        lk = c.get("link") or {}
        if lk.get("tc") and lk.get("ta"):
            a = attrs[c["col"]]; linked[a] = lk["ta"]
            if (comp, a, lk["tc"], lk["ta"]) not in have:
                rid = str(uuid.uuid4()); out["rules"] += 1
                tn = (one(lk["tc"], store.NAME) or {}).get("value", "items")
                st += [(store.COMPONENT, rid, rewrite.REWRITING_RULE, "uuid"), (store.COMPONENT, rid, rewrite.EXTERNAL_ID_RULE, "uuid"),
                       (store.NAME, rid, f"{c['name']} → {tn}", "str"), (store.DEFINED_TERM, nitem, rid, "uuid"),
                       (rewrite.SRC_COMP, rid, comp, "uuid"), (rewrite.SRC_ATTR, rid, a, "uuid"),
                       (rewrite.TGT_COMP, rid, lk["tc"], "uuid"), (rewrite.TGT_ATTR, rid, lk["ta"], "uuid")]
    # rows
    stamp = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    members = {r["entity"]: r for r in rows if r["attribute"] == store.COMPONENT and r["value"] == comp}
    by_key = {}
    for e in members:
        k = one(e, ROW_KEY)
        if k:
            by_key[k["value"]] = e

    def same(cur, v, a):                               # unchanged: the same text, or the item a rule rewrote it into
        if cur["value"] == v:
            return True
        ta = linked.get(a)
        return cur["value_type"] == "uuid" and ta and any(r["attribute"] == ta and r["value"].strip() == v for r in about.get(cur["value"], ()))

    def put(e, a, v):
        now = [r for r in about.get(e, ()) if r["attribute"] == a]
        if not v:
            for r in now:
                st.append((store.REMOVAL, r["handle"], stamp, "str"))
            return bool(now)
        if len(now) == 1 and same(now[0], v, a):
            return False
        h = str(uuid.uuid4()); st.append((h, a, e, v, "str"))
        for r in now:
            st.append((store.REPLACEMENT, r["handle"], h, "uuid"))
        return True
    for k, i in keys.items():
        r, e = body[i], by_key.get(k)
        if not e:
            e = str(uuid.uuid4()); out["new"] += 1
            st += [(store.COMPONENT, e, comp, "uuid"), (ROW_KEY, e, k, "str")]
        elif e not in members:
            st.append((store.COMPONENT, e, comp, "uuid"))
        changed = False
        if label:
            changed |= put(e, store.NAME, ", ".join(r[c] for c in label if r[c]))
        for c in cols:
            changed |= put(e, attrs[c["col"]], r[c["col"]])
        out["changed"] += changed and k in by_key
    for k, e in by_key.items():
        if k not in keys and e in members:
            st.append((store.REMOVAL, members[e]["handle"], stamp, "str")); out["removed"] += 1
    out["statements"] = len(st)
    if write and st:
        store.write(p["set"], st, f"CSV sheet {node_ref}: {(meta or {}).get('name') or 'a file'} ({len(body)} rows; "
                    f"{out['new']} new, {out['changed']} changed, {out['removed']} removed).")
    return out

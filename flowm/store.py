"""Items and what is said about them, kept as Trunky statements in data/sets/*.csv.

A statement is one CSV row: handle, attribute, entity, value, value_type (str or uuid). The handle is the statement's
own id; attribute and entity are item ids (UUIDs); the value is text or another item's id. Attributes are items too,
named by theName statements (see data/sets/flowm-vocabulary.csv). The attribute ids are Trunky's
(https://github.com/markromanmiller/trunky), so these files can later be read by Trunky itself.

The current view follows Trunky: every row, minus rows named as the entity of an aReplacement or anErratum, rows
whose theRemovalTime has passed, and rows with an empty value. To change a value, write the new statement plus
"aReplacement of <old handle> is <new handle>".

A project has a root item (project.json's "review"); its items are the values of the root's anInclusion statements, in the
order written. What the items are (research papers, ...) is a library's business (flowm/papers.py).
"""
import csv, datetime as dt, fcntl, json, threading, uuid
from pathlib import Path

from . import config

# Trunky attribute and class ids
NAME = "acf5cebb-8d80-45ad-9a1f-a3dd48682ef6"           # theName
INCLUSION = "a320ff74-4942-4de1-9fe9-876803331d26"      # anInclusion (a project's root -> one of its items)
COMPONENT = "90c2b9bb-ff6b-4f84-a29b-7b9e8dcfe04a"      # aComponent (an item's kind)
NOTE = "29a25e0e-3f32-4787-965e-3ecc917d6fef"           # aNote
REPLACEMENT = "8f9dc95b-c4d3-4500-9a6c-9ddc63cdecf9"    # aReplacement (old handle -> new handle)
ERRATUM = "1c260a46-c907-4efc-adb2-9345aebd9500"        # anErratum
REMOVAL = "7ede6e59-945b-4a85-94d8-cce67bf154cc"        # theRemovalTime
REWRITING = "c2f1816f-f6aa-4d2d-9eed-a6cc45af988e"      # aRewriting (old handle -> what a RewritingRule wrote; flowm/rewrite.py)
PROVENANCE = "d9496c5d-6e55-43ca-84bf-72d565c33419"     # theProvenance (statement -> ProvenanceInfo item)
RECORDED = "a1e6a161-773d-4011-aaa6-13869931f59f"       # theRecordedTime
PROVENANCE_INFO = "622966de-0519-4a9b-a2d5-95a99850ba42"  # class: ProvenanceInfo
NIL = "00000000-0000-0000-0000-000000000000"
ORDERED_LIST = "07113780-565e-452c-880f-e3bbc90b2453"     # OrderedList: theFirst/theLast wrappers, theNext between
ORDERED_ITEM = "33a57005-dc0b-463e-b4e6-251938b846c7"     # OrderedListItem: a wrapper, holding theMember
LIST_FIRST = "bf93f20a-bbb3-4655-b832-ad8d2b07e897"       # theFirst (of an OrderedList; FlowMPair's theFirst is another term)
LIST_NEXT = "78587753-20ed-4d00-8ca4-a94f65b551a0"        # theNext (of an OrderedListItem)
LIST_LAST = "e58bb5bc-fa24-4cd8-99db-a43fc12f600a"        # theLast
LIST_MEMBER = "5b5201fb-6b2e-4486-b73c-194022bae390"      # theMember
COLUMNS = ["handle", "attribute", "entity", "value", "value_type"]

_lock = threading.Lock()
_FUTURE = []                     # removal times not yet passed, from the last read
_shared = {}                     # (set, note) -> (ProvenanceInfo, its recorded time): reused by similar batches (write)
SHARE_WINDOW = dt.timedelta(minutes=10)
_cache = {"key": None}


def _files():
    return sorted(config.SETS.glob("*.csv"))


def _key():
    fs = _files()
    return tuple((f.name, f.stat().st_mtime_ns) for f in fs)


def current(nil=False):
    """All current statements, as dicts (plus "set": the file name). Cached until a set file changes. nil: keep the
    statements whose value is Trunky's nil UUID ("known to be absent": a question asked that found nothing)."""
    k = _key()
    if not (_cache["key"] == k and not (_cache.get("expires") and _time(_cache["expires"]) <= dt.datetime.now(dt.timezone.utc))):
        every = read_current(_files())
        _cache.update(key=k, every=every, rows=[r for r in every if r["value"] != NIL],
                      expires=min(_FUTURE, key=_time) if _FUTURE else None)
    return _cache["every"] if nil else _cache["rows"]


_raw = {}                        # path -> {ino, size, head, rows}: each set file's rows as parsed so far


def _whole(b):
    """How many bytes of b are whole rows: through the last newline outside a quoted value. Another program (Trunky's
    tools lock a file of their own, not the set) may be partway through appending a row."""
    end = at = quotes = 0
    for line in b.splitlines(keepends=True):
        at += len(line)
        quotes += line.count(b'"')
        if line.endswith(b"\n") and quotes % 2 == 0:
            end = at
    return end


def _raw_rows(f):
    """Every row of a set file. Set files only grow (append-only), so a file read before is read on from where it ended;
    one that shrank or was replaced is read again whole. Only whole rows are taken: a row still being written is read
    next time, from its start (reading on from the middle of one parsed the rest of the file out of step)."""
    st = f.stat()
    c = _raw.get(str(f))
    if c and c["ino"] == st.st_ino and c["size"] == st.st_size:
        return c["rows"]
    with open(f, "rb") as fh:
        fcntl.flock(fh, fcntl.LOCK_SH)
        size = __import__("os").fstat(fh.fileno()).st_size
        if c and c["ino"] == st.st_ino and c["size"] < size:
            start, head, rows = c["size"], c["head"], list(c["rows"])
        else:
            start, head, rows = 0, None, []
        fh.seek(start)
        data = fh.read()
    end = _whole(data)
    recs = csv.reader(data[:end].decode("utf-8").splitlines(keepends=True))
    if head is None:
        head = next(recs, None)
        if head is None:
            return []
    name = f.name
    for x in recs:
        if x:                                     # a blank line is no statement
            r = dict(zip(head, x)); r["set"] = name
            rows.append(r)
    _raw[str(f)] = {"ino": st.st_ino, "size": start + end, "head": head, "rows": rows}
    return rows


def read_current(files):
    """The current view of any set files (also a Trunky instance's sets/): every row, minus rows replaced or retracted
    (aReplacement, anErratum), rows whose theRemovalTime has passed, and empty values. current() also drops Trunky's
    nil UUID, which records that a value is known to be absent, unless asked to keep it."""
    rows, seen = [], set()
    for f in files:                       # a statement in several sets (the same handle) is one statement
        rows += [r for r in _raw_rows(Path(f)) if not (r["handle"] in seen or seen.add(r["handle"]))]
    now = dt.datetime.now(dt.timezone.utc)
    gone = {r["entity"] for r in rows if r["attribute"] in (REPLACEMENT, ERRATUM, REWRITING)}   # a rewritten one: still meaningful, not current
    when = {r["handle"]: _time(r["value"]) for r in rows if r["attribute"] == REMOVAL}
    gone |= {r["entity"] for r in rows if r["attribute"] == REMOVAL and when[r["handle"]] <= now}
    _FUTURE[:] = [t.isoformat() for t in when.values() if t > now]      # current() reads again when one passes
    return [r for r in rows if r["handle"] not in gone and (r.get("value") or "") != ""]


FLOWM_NODE_ID = "88f4a800-61c8-49d4-ad27-c48d12d52fa4"     # theFlowMNodeID ("<project>/<node id>")
DEFINED_TERM = "650c40e1-7840-4a27-a33c-144ea1a51325"      # aDefinedTerm (FlowMNode -> an attribute or component it defines)
A_CALL = "11fd20a7-fd86-483e-b2f0-401c74f00613"            # aCall (FlowMNode -> a call it has made)
A_CHOICE = "9c2d418e-18f9-48f5-af28-8eca16defc34"          # aChoice (JevChoiceCall -> one of its options)


def recent_writes(set_name, batches=40, per=60):
    """The latest writes to a set, newest first, one entry per ProvenanceInfo (each action writes one batch): its note,
    when, and its statements in shorthand (names resolved; a statement about a statement shows what it is about)."""
    f = config.SETS / (set_name or "")
    if not set_name or not f.exists():
        return []
    rows = _raw_rows(f)
    nm, by_h = names(), {r["handle"]: r for r in rows}
    prov_of, info, order = {}, {}, []
    for r in rows:
        if r["attribute"] == PROVENANCE:
            prov_of[r["entity"]] = r["value"]
    provs = set(prov_of.values())
    for i, r in enumerate(rows):
        p = prov_of.get(r["handle"])
        if r["attribute"] == PROVENANCE:
            continue
        if p is None and r["entity"] in provs:                    # a ProvenanceInfo's own slots
            info.setdefault(r["entity"], {})[r["attribute"]] = r["value"]
            continue
        order.append((p or "", i))
    last = {}
    for p, i in order:
        last[p] = i
    keep = sorted(last, key=last.get, reverse=True)[:batches]
    want = set(keep)
    groups = {p: [] for p in keep}
    for p, i in order:
        if p in want:
            groups[p].append(rows[i])

    def short(r, depth=0):
        a, e, v = r["attribute"], r["entity"], r["value"]
        about = by_h.get(e)
        ent = ("[" + short(about, depth + 1) + "]") if about is not None and depth < 1 else nm.get(e) or e[:8]
        val = nm.get(v) or (v[:8] if r.get("value_type") == "uuid" and v != NIL else "∅" if v == NIL else v)
        return {"e": ent, "a": nm.get(a) or a[:8], "v": val} if depth == 0 else f"{ent} · {nm.get(a) or a[:8]} = {str(val)[:60]}"

    out = []
    for p in keep:
        g = groups[p]
        out.append({"prov": p, "note": info.get(p, {}).get(NOTE, ""), "at": info.get(p, {}).get(RECORDED, ""), "count": len(g),
                    "rows": [short(r) for r in g[-per:]]})
    return out


def project_statements(name):
    """The current statements a project's page needs: everything reachable from its review item, its FlowM nodes, and
    the items of the components and the statements under the attributes those nodes define, following attributes, item
    values and handles (statements about statements), without provenance, each statement
    once. Rows are [handle, attribute, entity, value, value_type, set] (the first set it was found in)."""
    p = project(name)
    if not p:
        return []
    rows = current(nil=True)
    by_ent, order = {}, {}
    for i, r in enumerate(rows):
        by_ent.setdefault(r["entity"], []).append(r)
        order.setdefault(r["handle"], i)
    mine = [r["entity"] for r in rows if r["attribute"] == FLOWM_NODE_ID and r["value"].startswith(name + "/")]
    defined = {r["value"] for n in mine for r in by_ent.get(n, ()) if r["attribute"] == DEFINED_TERM}
    calls = {r["value"] for n in mine for r in by_ent.get(n, ()) if r["attribute"] == A_CALL}
    defined |= calls | {r["value"] for c in calls for r in by_ent.get(c, ()) if r["attribute"] == A_CHOICE}   # answers under them
    # what nothing points to: the items of components the nodes define (a Sheet's rows), and what their attributes are about
    start = [p["review"]] + mine + [r["entity"] for r in rows if r["attribute"] in defined or (r["attribute"] == COMPONENT and r["value"] in defined)]
    seen, front, out, done = set(start), list(start), [], set()
    while front:
        nxt = []
        for e in front:
            for r in by_ent.get(e, ()):
                if r["attribute"] == PROVENANCE or r["handle"] in done:     # imported sets can repeat a statement
                    continue
                done.add(r["handle"])
                out.append([r["handle"], r["attribute"], r["entity"], r["value"], r["value_type"], r["set"]])
                for x in (r["attribute"], r["value"] if r["value_type"] == "uuid" else None, r["handle"]):
                    if x and x not in seen:
                        seen.add(x); nxt.append(x)
        front = nxt
    return sorted(out, key=lambda r: order[r[0]])           # file order: the order values were written in


def version():
    """Changes whenever a set file does."""
    return __import__("hashlib").sha1(repr(_key()).encode()).hexdigest()[:16]


def _time(v):
    """A removal time as a moment (times are compared as moments, whatever their offset); unreadable: already passed."""
    try:
        t = dt.datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)
    except ValueError:
        return dt.datetime.min.replace(tzinfo=dt.timezone.utc)


def names():
    out = {}
    for r in current():
        if r["attribute"] == NAME:
            out.setdefault(r["entity"], r["value"])
    return out


def values(entity_ids=None):
    """{entity: {attribute: [values in file order]}} for these entities (all when None)."""
    want = set(entity_ids) if entity_ids is not None else None
    out = {}
    for r in current():
        if want is None or r["entity"] in want:
            vs = out.setdefault(r["entity"], {}).setdefault(r["attribute"], [])
            if r["value"] not in vs:
                vs.append(r["value"])
    return out


def included(root):
    """The root's items (its anInclusion values), in the order written, each once."""
    seen = []
    for r in current():
        if r["entity"] == root and r["attribute"] == INCLUSION and r["value"] not in seen:
            seen.append(r["value"])
    return seen


def project_items(name):
    """A project's items, in order."""
    p = project(name)
    return included(p["review"]) if p else []


def ordered_list(attr, entity, members):
    """Statements for Trunky's OrderedList: `<attr> of <entity> is <list>`, its theFirst and theLast wrappers, each wrapper
    an OrderedListItem holding one member (an item, or a statement's handle) and pointing at the next by theNext."""
    if not members:
        return []
    new = lambda: str(uuid.uuid4())
    lst, ws = new(), [new() for _ in members]
    out = [(attr, entity, lst, "uuid"), (COMPONENT, lst, ORDERED_LIST, "uuid"), (LIST_FIRST, lst, ws[0], "uuid"),
           (LIST_LAST, lst, ws[-1], "uuid")]
    for i, (w, m) in enumerate(zip(ws, members)):
        out += [(COMPONENT, w, ORDERED_ITEM, "uuid"), (LIST_MEMBER, w, m, "uuid")]
        if i + 1 < len(ws):
            out.append((LIST_NEXT, w, ws[i + 1], "uuid"))
    return out


def list_members(attr, entity, about):
    """The members of `<attr> of <entity>`'s OrderedList, in order (from theFirst along theNext), or None when it has
    none. about: {entity: [current statements about it]}."""
    one = lambda e, a: next((r["value"] for r in about.get(e, ()) if r["attribute"] == a), None)
    lst = one(entity, attr)
    if not lst:
        return None
    out, w, seen = [], one(lst, LIST_FIRST), set()
    while w and w not in seen:
        seen.add(w)
        m = one(w, LIST_MEMBER)
        if m:
            out.append(m)
        w = one(w, LIST_NEXT)
    return out


def write(set_name, statements, note, recorded=None, about_provenance=()):
    """Append statements to data/sets/<set_name> with a ProvenanceInfo item (aNote, theRecordedTime) linked from each.

    statements: [(attribute, entity, value, value_type)], or (handle, attribute, entity, value, value_type) when another
    statement in the batch is about this one; returns their handles. Writers in other processes (the runner) take the
    same file lock. recorded: when the information was recorded (ISO time), if not now (moving older answers in).
    A batch with the same note, to the same set, recorded within SHARE_WINDOW of an earlier one in this process, links to
    that batch's ProvenanceInfo instead of making its own (one person answering down a list is one piece of work).
    about_provenance: [(attribute, value, value_type)] said about a new ProvenanceInfo (e.g. theRewritingRule).
    Afterwards the rewriting rules run if the batch could matter to them (flowm/rewrite.py)."""
    f = config.SETS / set_name
    stamp = recorded or dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    seen = _shared.get((set_name, note))
    if seen and abs(_time(stamp) - _time(seen[1])) <= SHARE_WINDOW:
        prov, rows = seen[0], []
    else:
        prov = str(uuid.uuid4())
        _shared[(set_name, note)] = (prov, stamp)
        rows = [(str(uuid.uuid4()), COMPONENT, prov, PROVENANCE_INFO, "uuid"), (str(uuid.uuid4()), NOTE, prov, note, "str"),
                (str(uuid.uuid4()), RECORDED, prov, stamp, "str")] + [(str(uuid.uuid4()), a, prov, v, t) for a, v, t in about_provenance]
    handles = []
    for st in statements:
        h, a, e, v, t = st if len(st) == 5 else (str(uuid.uuid4()), *st)
        handles.append(h)
        rows.append((h, a, e, v, t))
        rows.append((str(uuid.uuid4()), PROVENANCE, h, prov, "uuid"))
    with _lock:
        f.parent.mkdir(parents=True, exist_ok=True)
        new = not f.exists()
        with open(f, "a", newline="", encoding="utf-8") as fh:
            fcntl.flock(fh, fcntl.LOCK_EX)                 # released when the file closes
            w = csv.writer(fh)
            if new:
                w.writerow(COLUMNS)
            w.writerows(rows)
    from . import rewrite
    rewrite.after_write(statements, set_name)
    return handles


def replace_value(set_name, attr, entity, value, value_type, note):
    """Write `attr of entity is value`, replacing every current statement of attr about entity (nil ones too)."""
    h = str(uuid.uuid4())
    old = [r["handle"] for r in current(nil=True) if r["attribute"] == attr and r["entity"] == entity]
    write(set_name, [(h, attr, entity, value, value_type)] + [(REPLACEMENT, o, h, "uuid") for o in old], note)
    return h


# ---------------- projects ----------------

def projects():
    """[{name, title, review, set}] from data/projects/*/project.json, by name."""
    out = []
    for f in sorted(config.PROJECTS.glob("*/project.json")):
        d = json.loads(f.read_text())
        out.append({"name": f.parent.name, **d})
    return out


NAME_OK = __import__("re").compile(r"[a-z0-9][a-z0-9-]{0,47}")


def new_project(name, title):
    """A new, empty project: data/projects/<name>/project.json with a fresh root item; what it includes and FlowM's writes
    go in sets/<name>.csv. Raises ValueError with a message for the person if the name is unusable or taken."""
    if not NAME_OK.fullmatch(name or ""):
        raise ValueError("Use lowercase letters, digits and dashes (up to 48), starting with a letter or digit.")
    d = config.PROJECTS / name
    if d.exists():
        raise ValueError(f"There is already a project called {name}.")
    d.mkdir(parents=True)
    meta = {"title": (title or "").strip() or name, "review": str(uuid.uuid4()), "set": f"{name}.csv"}
    (d / "project.json").write_text(json.dumps(meta, indent=1) + "\n")
    return meta


def project(name):
    return next((p for p in projects() if p["name"] == name), None)


def default_project():
    ps = projects()
    if config.DEFAULT_PROJECT and any(p["name"] == config.DEFAULT_PROJECT for p in ps):
        return config.DEFAULT_PROJECT
    return ps[0]["name"] if ps else None

"""Papers and their attributes, kept as Trunky statements in data/sets/*.csv.

A statement is one CSV row: handle, attribute, entity, value, value_type (str or uuid). The handle is the statement's
own id; attribute and entity are item ids (UUIDs); the value is text or another item's id. Attributes are items too,
named by theName statements (see data/sets/flowm-vocabulary.csv). The attribute ids are Trunky's
(https://github.com/markromanmiller/trunky), so these files can later be read by Trunky itself.

The current view follows Trunky: every row, minus rows named as the entity of an aReplacement or anErratum, rows
whose theRemovalTime has passed, and rows with an empty value. To change a value, write the new statement plus
"aReplacement of <old handle> is <new handle>".

A project is a review item; its papers are the values of its anInclusion statements, in the order written.
"""
import csv, datetime as dt, fcntl, json, threading, uuid
from pathlib import Path

from . import config

# Trunky attribute and class ids
NAME = "acf5cebb-8d80-45ad-9a1f-a3dd48682ef6"           # theName
AUTHOR = "b6d0e1e4-7472-47df-935d-ecdecef92345"         # anAuthor (in order)
DATE = "d610fcca-8f7f-48bd-a14c-fa744e5de8a6"           # thePublicationDate
VENUE = "0edf762a-9a26-4849-8002-bc071fb74d9c"          # theVenue
DOI = "a8aecffd-c667-46e3-8f4f-ad3a642d31fe"            # theDOI
OPENALEX = "5fab6903-91fa-46a3-8322-6f7ec954f4bb"       # theOpenAlexID
ABSTRACT = "8da56a78-03af-4a22-b119-e052f686e3fb"       # theAbstract
CITED = "db8bbae7-7691-4746-b170-565341f3698a"          # aCitedWork (a work this paper cites: its item, else its OpenAlex ID)
INCLUSION = "a320ff74-4942-4de1-9fe9-876803331d26"      # anInclusion (review -> paper)
PDF = "8df284b1-73e5-4c52-ba1a-8c556c2554d8"            # thePDFLocation
FULLTEXT_LOC = "070e17fe-4ec7-4895-8e70-20dcfd644fe0"   # theFullTextLocation (GROBID text on disk)
ARXIV = "958c4f11-e733-4e1a-b245-022895c98a20"          # theArXivID
CITATION_COUNT = "fb99c9e3-4076-48d1-b549-dc636cffe7ad"   # theCitationCount (OpenAlex's, as of its statement's recorded time)
ARXIV_DATE = "7dfb3205-b8f0-4d51-a228-587180615dc3"       # theArXivFirstVersionDate
COMPONENT = "90c2b9bb-ff6b-4f84-a29b-7b9e8dcfe04a"      # aComponent (an item's kind)
NOTE = "29a25e0e-3f32-4787-965e-3ecc917d6fef"           # aNote
REPLACEMENT = "8f9dc95b-c4d3-4500-9a6c-9ddc63cdecf9"    # aReplacement (old handle -> new handle)
ERRATUM = "1c260a46-c907-4efc-adb2-9345aebd9500"        # anErratum
REMOVAL = "7ede6e59-945b-4a85-94d8-cce67bf154cc"        # theRemovalTime
PROVENANCE = "d9496c5d-6e55-43ca-84bf-72d565c33419"     # theProvenance (statement -> ProvenanceInfo item)
RECORDED = "a1e6a161-773d-4011-aaa6-13869931f59f"       # theRecordedTime
RESEARCH_PAPER = "efe2d554-61f9-4931-9514-7a3bc2bc0d17"  # class: ResearchPaper
PROVENANCE_INFO = "622966de-0519-4a9b-a2d5-95a99850ba42"  # class: ProvenanceInfo
NIL = "00000000-0000-0000-0000-000000000000"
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


def read_current(files):
    """The current view of any set files (also a Trunky instance's sets/): every row, minus rows replaced or retracted
    (aReplacement, anErratum), rows whose theRemovalTime has passed, and empty values. current() also drops Trunky's
    nil UUID, which records that a value is known to be absent, unless asked to keep it."""
    rows = []
    for f in files:
        with open(f, newline="", encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                r["set"] = Path(f).name
                rows.append(r)
    now = dt.datetime.now(dt.timezone.utc)
    gone = {r["entity"] for r in rows if r["attribute"] in (REPLACEMENT, ERRATUM)}
    when = {r["handle"]: _time(r["value"]) for r in rows if r["attribute"] == REMOVAL}
    gone |= {r["entity"] for r in rows if r["attribute"] == REMOVAL and when[r["handle"]] <= now}
    _FUTURE[:] = [t.isoformat() for t in when.values() if t > now]      # current() reads again when one passes
    return [r for r in rows if r["handle"] not in gone and (r.get("value") or "") != ""]


FLOWM_NODE_ID = "88f4a800-61c8-49d4-ad27-c48d12d52fa4"     # theFlowMNodeID ("<project>/<node id>")
DEFINED_TERM = "650c40e1-7840-4a27-a33c-144ea1a51325"      # aDefinedTerm (FlowMNode -> an attribute or component it defines)
A_CALL = "11fd20a7-fd86-483e-b2f0-401c74f00613"            # aCall (FlowMNode -> a call it has made)
A_CHOICE = "9c2d418e-18f9-48f5-af28-8eca16defc34"          # aChoice (JevChoiceCall -> one of its options)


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


def _oa(v):
    return v.strip().rstrip("/").rsplit("/", 1)[-1]


def paper_ids(review):
    seen = []
    for r in current():
        if r["entity"] == review and r["attribute"] == INCLUSION and r["value"] not in seen:
            seen.append(r["value"])
    return seen


def papers(review):
    """The review's papers, in inclusion order: [{id, title, abstract, who, year, venue, doi, openalex, arxiv}]."""
    ids = paper_ids(review)
    vals = values(ids)
    out = []
    for i in ids:
        v = vals.get(i, {})
        au = v.get(AUTHOR, [])
        who = (au[0].split()[-1] + (" et al." if len(au) > 2 else f" & {au[1].split()[-1]}" if len(au) == 2 else "")) if au else ""
        date = (v.get(DATE) or [""])[0]
        out.append({"id": i, "title": (v.get(NAME) or [""])[0], "abstract": (v.get(ABSTRACT) or [""])[0], "who": who,
                    "year": int(date[:4]) if date[:4].isdigit() else None, "venue": (v.get(VENUE) or [""])[0],
                    "doi": (v.get(DOI) or [""])[0], "openalex": [_oa(x) for x in v.get(OPENALEX, [])],
                    "arxiv": (v.get(ARXIV) or [""])[0]})
    return out


def write(set_name, statements, note, recorded=None):
    """Append statements to data/sets/<set_name> with a ProvenanceInfo item (aNote, theRecordedTime) linked from each.

    statements: [(attribute, entity, value, value_type)], or (handle, attribute, entity, value, value_type) when another
    statement in the batch is about this one; returns their handles. Writers in other processes (the runner) take the
    same file lock. recorded: when the information was recorded (ISO time), if not now (moving older answers in).
    A batch with the same note, to the same set, recorded within SHARE_WINDOW of an earlier one in this process, links to
    that batch's ProvenanceInfo instead of making its own (one person answering down a list is one piece of work)."""
    f = config.SETS / set_name
    stamp = recorded or dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    seen = _shared.get((set_name, note))
    if seen and abs(_time(stamp) - _time(seen[1])) <= SHARE_WINDOW:
        prov, rows = seen[0], []
    else:
        prov = str(uuid.uuid4())
        _shared[(set_name, note)] = (prov, stamp)
        rows = [(str(uuid.uuid4()), COMPONENT, prov, PROVENANCE_INFO, "uuid"), (str(uuid.uuid4()), NOTE, prov, note, "str"),
                (str(uuid.uuid4()), RECORDED, prov, stamp, "str")]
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
    return handles


def add_paper(review, set_name, p, note):
    """A new ResearchPaper item with title, authors, date, venue, DOI, OpenAlex ID and abstract, included in the review.
    p: {title, authors: [...], year, venue, doi, openalex, abstract}. Returns the new item id."""
    pid = str(uuid.uuid4())
    st = [(COMPONENT, pid, RESEARCH_PAPER, "uuid"), (NAME, pid, p["title"], "str")]
    st += [(AUTHOR, pid, a, "str") for a in p.get("authors") or []]
    for attr, k in ((DATE, "year"), (VENUE, "venue"), (DOI, "doi"), (OPENALEX, "openalex"), (ABSTRACT, "abstract")):
        if p.get(k):
            st.append((attr, pid, str(p[k]), "str"))
    st.append((INCLUSION, review, pid, "uuid"))
    write(set_name, st, note)
    if p.get("openalex"):
        cited_to_items({_oa(p["openalex"]): pid})
    return pid


def replace_value(set_name, attr, entity, value, value_type, note):
    """Write `attr of entity is value`, replacing every current statement of attr about entity (nil ones too)."""
    h = str(uuid.uuid4())
    old = [r["handle"] for r in current(nil=True) if r["attribute"] == attr and r["entity"] == entity]
    write(set_name, [(h, attr, entity, value, value_type)] + [(REPLACEMENT, o, h, "uuid") for o in old], note)
    return h


def oa_items():
    """{OpenAlex ID (short): the item that has it} across the store (the first, where two items share one)."""
    out = {}
    for r in current():
        if r["attribute"] == OPENALEX:
            out.setdefault(_oa(r["value"]), r["entity"])
    return out


def cited_value(w, items):
    """An aCitedWork value for OpenAlex work w: (its item, "uuid") when it is one, else (w, "str")."""
    return (items[w], "uuid") if w in items else (w, "str")


def cited_to_items(found):
    """found: {OpenAlex ID: item}. Every aCitedWork still naming one of those works by its OpenAlex ID now names the item:
    a new statement in the same set, the old one replaced (so readers that follow replacements see only the item)."""
    by_set = {}
    for r in current():
        if r["attribute"] == CITED and r["value_type"] == "str" and _oa(r["value"]) in found:
            h = str(uuid.uuid4())
            by_set.setdefault(r["set"], []).extend([(h, CITED, r["entity"], found[_oa(r["value"])], "uuid"), (REPLACEMENT, r["handle"], h, "uuid")])
    for s, st in by_set.items():
        write(s, st, "FlowM: cited works that are now items in the store (aCitedWork names the item, not its OpenAlex ID).")
    return sum(len(st) // 2 for st in by_set.values())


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
    """A new, empty project: data/projects/<name>/project.json with a fresh review item; its papers and FlowM's writes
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


def project_papers(name):
    p = project(name)
    return papers(p["review"]) if p else []


def known_openalex(name):
    """{OpenAlex ID: paper id} for a project's papers."""
    return {w: p["id"] for p in project_papers(name) for w in p["openalex"]}

"""Trunky sets from any readable storage directory, for the Trunky set node (read only).

Which directories may be read is itself said in Trunky: `aReadableStorageDirectory of <this FlowM> is "<path>"`, where
this FlowM is the FlowMInstance item recorded in its own sets folder (config.SETS, the one place it must know without
asking). With no instance recorded yet, only its own folder is readable; `python3 -m flowm.trunky_sets --init [dir...]`
records one (myFlowMInstance) with its own folder and any others given. Nothing here writes to a set it reads.

    GET /api/trunky/sets               [{dir, file, name, rows}] for every set file in every readable directory
    GET /api/trunky/set?dir=&file=     {rows: [[handle, attribute, entity, value, value_type]], names: {id: theName}}:
                                       the set's current statements (replacements, errata and removals anywhere in its
                                       directory applied) and the names of every item they mention, from every readable
                                       directory
        &all=1                         every statement the file holds, each with a sixth field, its state: current,
                                       replaced, retracted (anErratum), rewritten, removed (theRemovalTime passed), empty
                                       Either way also recorded: {handle: theRecordedTime of its ProvenanceInfo}
"""
import csv, os, sys, uuid
from pathlib import Path

from . import config, store

FLOWM_INSTANCE = "5eb18923-c99b-4dbd-8b95-749e3950d211"   # FlowMInstance (component)
READABLE_DIR = "dec65da4-81f6-439e-b117-bf4de58f0779"     # aReadableStorageDirectory
SET = "flowm-instance.csv"

_dirs = {}                       # path -> {"key", "rows", "names"}


def readable_dirs():
    """This FlowM's readable directories (absolute, each once): its own sets folder first, then those recorded."""
    rows = store.current()
    me = {r["entity"] for r in rows if r["attribute"] == store.COMPONENT and r["value"] == FLOWM_INSTANCE}
    out = [config.SETS.resolve()]
    for r in rows:
        if r["attribute"] == READABLE_DIR and r["entity"] in me:
            p = Path(os.path.expanduser(r["value"])).resolve()
            if p.is_dir() and p not in out:
                out.append(p)
    return out


def hidden(project):
    """The set files of protected projects other than this one (theDataProtection): FERPA data stays in its own project."""
    from . import lookup
    return {(config.SETS.resolve(), p.get("set")) for p in store.projects() if p["name"] != project and lookup.protection(p["name"])}


def _read(d, hide=frozenset()):
    """The current view of one directory's sets (minus hidden ones), cached until a file in it changes."""
    fs = sorted(f for f in d.glob("*.csv") if (d, f.name) not in hide)
    key = tuple((f.name, f.stat().st_mtime_ns) for f in fs)
    c = _dirs.get((str(d), hide))
    if not c or c["key"] != key:
        rows = store.read_current(fs)
        names = {r["entity"]: r["value"] for r in rows if r["attribute"] == store.NAME}
        c = _dirs[(str(d), hide)] = {"key": key, "rows": rows, "names": names}
    return c


def sets(project=None):
    out, hide = [], frozenset(hidden(project))
    for d in readable_dirs():
        c = _read(d, hide)
        count = {}
        for r in c["rows"]:
            count[r["set"]] = count.get(r["set"], 0) + 1
        for f in sorted(f for f in d.glob("*.csv") if (d, f.name) not in hide):
            out.append({"dir": str(d) + "/", "file": f.name, "name": c["names"].get(f.stem) or f.stem, "rows": count.get(f.name, 0)})
    return out


def _states(d, hide):
    """{handle: state} for every statement in one directory's sets that isn't current (cached with _read)."""
    c = _read(d, hide)
    if "states" not in c:
        rows = [r for f in sorted(f for f in d.glob("*.csv") if (d, f.name) not in hide) for r in store._raw_rows(f)]
        now, st = store.dt.datetime.now(store.dt.timezone.utc), {}
        for r in rows:
            if (r.get("value") or "") == "":
                st[r["handle"]] = "empty"
        for r in rows:
            if r["attribute"] == store.REMOVAL and store._time(r["value"]) <= now:
                st[r["entity"]] = "removed"
        for r in rows:
            k = {store.REPLACEMENT: "replaced", store.ERRATUM: "retracted", store.REWRITING: "rewritten"}.get(r["attribute"])
            if k:
                st[r["entity"]] = k
        prov = {r["entity"]: r["value"] for r in rows if r["attribute"] == store.PROVENANCE}
        when = {r["entity"]: r["value"] for r in rows if r["attribute"] == store.RECORDED}
        c["states"], c["raw"], c["recorded"] = st, rows, {h: when[p] for h, p in prov.items() if p in when}
    return c["states"], c["raw"]


def read_set(dir_, file, project=None, every=False):
    """The set's statements and the names of what they mention, or None if it isn't a readable set. every: all the
    statements the file holds (replaced, retracted, removed and empty ones too), each with its state as a sixth field."""
    hide = frozenset(hidden(project))
    d = next((x for x in readable_dirs() if str(x) + "/" == dir_ or str(x) == dir_), None)
    if not d or "/" in file or not (d / file).is_file() or (d, file) in hide:
        return None
    if every:
        st, raw = _states(d, hide)
        rows = [[r["handle"], r["attribute"], r["entity"], r["value"], r["value_type"], st.get(r["handle"], "current")] for r in raw if r["set"] == file]
    else:
        rows = [[r["handle"], r["attribute"], r["entity"], r["value"], r["value_type"]] for r in _read(d, hide)["rows"] if r["set"] == file]
    names = {}
    for x in readable_dirs()[::-1]:              # this set's own directory wins, then FlowM's own folder
        names.update(_read(x, hide)["names"])
    names.update(_read(d, hide)["names"])
    _states(d, hide)
    rec = _read(d, hide)["recorded"]
    recorded = {r[0]: rec[r[0]] for r in rows if r[0] in rec}
    want = {r[1] for r in rows} | {r[2] for r in rows} | {r[3] for r in rows if r[4] == "uuid"}
    return {"rows": rows, "names": {i: names[i] for i in want if i in names}, "recorded": recorded}


def init(extra):
    """Record this FlowM as a FlowMInstance with its own sets folder (and any others) readable, unless one is recorded."""
    rows = store.current()
    me = [r["entity"] for r in rows if r["attribute"] == store.COMPONENT and r["value"] == FLOWM_INSTANCE]
    have = {r["value"] for r in rows if r["attribute"] == READABLE_DIR and r["entity"] in me}
    i = me[0] if me else str(uuid.uuid4())
    st = [] if me else [(store.COMPONENT, i, FLOWM_INSTANCE, "uuid"), (store.NAME, i, "myFlowMInstance", "str")]
    for p in [str(config.SETS.resolve()) + "/"] + [str(Path(os.path.expanduser(x)).resolve()) + "/" for x in extra]:
        if p not in have:
            st.append((READABLE_DIR, i, p, "str"))
    if st:
        store.write(SET, st, "This FlowM and the storage directories it may read (flowm/trunky_sets.py --init).")
    return i, st


if __name__ == "__main__":
    if "--init" in sys.argv:
        i, st = init([a for a in sys.argv[1:] if a != "--init"])
        print(f"myFlowMInstance {i}: wrote {len(st)} statements" if st else f"already recorded ({i})")
    for d in readable_dirs():
        print(d)

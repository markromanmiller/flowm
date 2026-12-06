"""Look-up slots: values a component's items usually have that aren't stored yet, and a service that can fetch them.

`aLookupSlot of <component> is <attribute>` says it, like anOptionalSlot; `theLookupService of <that statement's handle>`
says which LookupService fills it. A library that is that service (its LOOKUP_SERVICE) does the fetching
(`lookup(project, slot, items, rows)`) and writes what it got as ordinary statements, so every node reads them like any
other; asking again fast-forwards them (new values replace old ones, values no longer there get a removal time).
`aLookupDone of <item> is <slot handle>` records each fetch (its provenance says when).

A service may need a protected project: `theRequiredProtection of <service> is <DataProtection>`, matched against
`theDataProtection of <the project's root item>` (e.g. FERPAData). The core never names a service.

    POST /api/lookup   {attr, ids, refresh?} -> {slots: [{slot, service, items, ...what the library reports}]} or {error}
"""
from . import config, sources, store

LOOKUP_SLOT = "b24cc858-566c-492d-8501-50a2a26454e0"       # aLookupSlot (a SlotCriteria)
LOOKUP_SERVICE = "89c49564-5b66-4a79-af5c-879db6e14851"    # theLookupService (of a slot statement's handle)
LOOKUP_SERVICE_C = "bbbd7319-ae69-4193-b917-012ad38ffc17"  # LookupService (component)
LOOKUP_DONE = "658bfa65-4214-4104-816f-9dea4cd20f7f"       # aLookupDone (an item -> a slot handle)
DATA_PROTECTION_C = "0af97701-700f-4ad3-85d4-d623223340d8"  # DataProtection (component)
DATA_PROTECTION = "5a2ad3ef-b8d7-46cc-b92f-335d27c3df56"   # theDataProtection (a project's root -> a DataProtection)
REQUIRED_PROTECTION = "7bc4f888-516f-46e6-ab66-0f8a194963c1"  # theRequiredProtection (a service -> a DataProtection)
FERPA = "dc0f0741-722e-4e7c-aecb-b2ed71b975bc"             # FERPAData (a DataProtection)
UNLINKED = "499f990b-69b5-4f1f-a2cd-642e85f62184"          # UnlinkedReference (component of an attribute)
SLOT_CRITERIA = "8e37c137-4791-470c-8af2-f9ef087d76f6"

VOCAB = [   # (id, name, intention): written by flowm/vocab.py
    (LOOKUP_SLOT, "aLookupSlot",
     "Declares that items carrying this component usually have values of this attribute that are not stored yet: a "
     "LookupService can fetch them (a web call), and what it fetches is then stored as ordinary statements. Advisory, like "
     "anOptionalSlot. theLookupService of this statement's handle says which service fills it."),
    (LOOKUP_SERVICE, "theLookupService",
     "Points from an aLookupSlot statement's handle to the LookupService that can fetch that slot's values."),
    (LOOKUP_SERVICE_C, "LookupService",
     "Tags something outside this store (a web API) that can fetch values for look-up slots. Its own statements say what "
     "it needs, e.g. theRequiredProtection."),
    (LOOKUP_DONE, "aLookupDone",
     "Written 'aLookupDone of <item> is <slot handle>' each time a LookupService fetched that slot's values for that item; "
     "the statement's provenance says when. Absent: the values were never fetched (not: there are none)."),
    (DATA_PROTECTION_C, "DataProtection",
     "Tags a kind of protection data needs, e.g. student records under FERPA. A project whose root has theDataProtection "
     "is a protected area: shown tinted, and services that require that protection may run only there."),
    (DATA_PROTECTION, "theDataProtection",
     "Points from a project's root item to the DataProtection its data needs."),
    (REQUIRED_PROTECTION, "theRequiredProtection",
     "Points from a service (a LookupService) to the DataProtection a project must have for the service to run in it."),
    (FERPA, "FERPAData",
     "Education records about students (grades, submissions, enrollment), protected by FERPA: kept local, never shown "
     "outside the project that holds them, never sent to an outside service other than the one they came from."),
    (UNLINKED, "UnlinkedReference",
     "Tags an attribute whose values are another system's ids for things that are not items here (yet): a relation that "
     "could be followed if something looked those ids up."),
]
COMPONENTS = [(LOOKUP_SLOT, SLOT_CRITERIA), (FERPA, DATA_PROTECTION_C)]


def services():
    """{service item: library} for the libraries that are a LookupService."""
    return {lib.LOOKUP_SERVICE: lib for lib in sources.load() if getattr(lib, "LOOKUP_SERVICE", None)}


def protection(project, rows=None):
    """The DataProtection of a project's root item, or None."""
    p = store.project(project)
    if not p:
        return None
    rows = rows if rows is not None else store.current()
    return next((r["value"] for r in rows if r["entity"] == p["review"] and r["attribute"] == DATA_PROTECTION), None)


def protected_projects():
    rows = store.current()
    return [p["name"] for p in store.projects() if protection(p["name"], rows)]


def run(project, attr, ids, refresh=False):
    """Fetch attr's values for the items that have a look-up slot for it (refresh: also those fetched before)."""
    rows = store.current()
    p = store.project(project)
    comps, done, slot_of, svc_of = {}, set(), {}, {}
    for r in rows:
        a = r["attribute"]
        if a == store.COMPONENT:
            comps.setdefault(r["entity"], set()).add(r["value"])
        elif a == LOOKUP_DONE:
            done.add((r["entity"], r["value"]))
        elif a == LOOKUP_SLOT and r["value"] == attr:
            slot_of[r["entity"]] = r["handle"]
        elif a == LOOKUP_SERVICE:
            svc_of[r["entity"]] = r["value"]
    todo = {}
    for i in ids:
        for c in comps.get(i, ()):
            s = slot_of.get(c)
            if s and (refresh or (i, s) not in done):
                todo.setdefault(s, []).append(i)
    libs, prot, out = services(), protection(project, rows), []
    for s, items in todo.items():
        svc = svc_of.get(s)
        lib = libs.get(svc)
        if not lib:
            return {"error": "No library here can fetch this attribute."}
        need = next((r["value"] for r in rows if r["entity"] == svc and r["attribute"] == REQUIRED_PROTECTION), None)
        if need and need != prot:
            nm = next((r["value"] for r in rows if r["entity"] == need and r["attribute"] == store.NAME), "a protection")
            return {"error": f"This project isn't protected as {nm}, so this service won't run here."}
        rep = lib.lookup(project, s, items, rows)
        if rep.get("error"):
            return rep
        store.write(p["set"], [(LOOKUP_DONE, i, s, "uuid") for i in rep.get("done", items)], "Look-ups done (flowm/lookup.py).")
        out.append({"slot": s, "service": svc, "items": len(items), **{k: v for k, v in rep.items() if k != "done"}})
    return {"slots": out}

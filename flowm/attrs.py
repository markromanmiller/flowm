"""The Attribute node's data: every attribute the project's papers have in the store, and their values."""
from . import store


def load(project):
    """(attrs, values): attrs = [{id, name, papers}] most-covered first; values = {attr id: {paper id: [values]}}.
    Values that are item ids (uuid) are left out; the papers' own names are too."""
    ids = [p["id"] for p in store.project_papers(project)]
    names, values = store.names(), {}
    for r in store.current():
        if r["entity"] in ids and r.get("value_type", "str") != "uuid" and r["attribute"] != store.NAME:
            vs = values.setdefault(r["attribute"], {}).setdefault(r["entity"], [])
            if r["value"] not in vs:
                vs.append(r["value"])
    attrs = sorted(({"id": a, "name": names.get(a) or a[:8], "papers": len(v)} for a, v in values.items()),
                   key=lambda x: (-x["papers"], x["name"].lower()))
    return attrs, values

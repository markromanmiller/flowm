"""The Attribute node's data: the attributes things have in the store, and their values. Things are the project's papers,
or, when the node is wired from a multi-answer extraction, that extraction's items (each its own entity in the store)."""
from . import store


def values_of(ids, rows=None):
    """{attr id: {entity: [values]}} for the given entities. Values that are item ids (uuid) are left out; names too."""
    ids, values = set(ids), {}
    for r in rows if rows is not None else store.current():
        if r["entity"] in ids and r.get("value_type", "str") != "uuid" and r["attribute"] != store.NAME:
            vs = values.setdefault(r["attribute"], {}).setdefault(r["entity"], [])
            if r["value"] not in vs:
                vs.append(r["value"])
    return values


def listing(values, with_ids=False):
    """[{id, name, papers}] most-covered first ("papers": how many of the things have it, papers or items; with_ids:
    "ids", which ones, so the page can count only the items that still reach the node)."""
    names = store.names()
    return sorted(({"id": a, "name": names.get(a) or a[:8], "papers": len(v), **({"ids": list(v)} if with_ids else {})} for a, v in values.items()),
                  key=lambda x: (-x["papers"], x["name"].lower()))


def load(project):
    """(attrs, values) for the project's papers: values = {attr id: {paper id: [values]}}."""
    values = values_of(p["id"] for p in store.project_papers(project))
    return listing(values), values


def item_ids(results, node, port):
    """The ids of one extraction's items in a run's results: its current answers ("answered") or earlier calls' ("old")."""
    out = []
    for res in (results or {}).values():
        a = (res or {}).get(node) or {}
        its = a.get("items") or [] if port != "old" else [it for o in a.get("old") or [] for it in o.get("items") or []]
        out += [it["id"] for it in its if it.get("id")]
    return out


def load_items(ids):
    """(attrs, values) for items: values = {attr id: {item id: [values]}}."""
    values = values_of(ids)
    return listing(values, with_ids=True), values


class ItemValues:
    """The runner's view of items' attributes, read again when it meets an item it hasn't seen (written during the run)."""
    def __init__(self):
        self.by = None

    def get(self, attr, item):
        if self.by is None or item not in self.by:
            self.by = {}
            for r in store.current():
                if r.get("value_type", "str") != "uuid" and r["attribute"] != store.NAME:
                    self.by.setdefault(r["entity"], {}).setdefault(r["attribute"], [])
                    if r["value"] not in self.by[r["entity"]][r["attribute"]]:
                        self.by[r["entity"]][r["attribute"]].append(r["value"])
            self.by.setdefault(item, {})
        return self.by[item].get(attr, [])

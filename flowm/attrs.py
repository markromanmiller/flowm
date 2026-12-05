"""The Attribute node's data: the attributes things have in the store, and their values. Things are the project's papers,
or, when the node is wired from a multi-answer extraction, that extraction's items (each its own entity in the store)."""
from . import store


def values_of(ids, rows=None, items=False):
    """{attr id: {entity: [values]}} for the given entities. Names are left out. An attribute whose values are item ids
    (uuid) is followed one step: "a.b" is attribute b of the items that a points to (aSupportingQuote.theDescription).
    items: also the item-valued attributes themselves, their values the item ids (what Follow follows)."""
    ids, values, rows = set(ids), {}, list(rows if rows is not None else store.current())
    hops = {}                                          # target item -> [(entity, a)]
    def add(a, ent, v):
        vs = values.setdefault(a, {}).setdefault(ent, [])
        if v not in vs:
            vs.append(v)
    for r in rows:
        if r["entity"] not in ids or r["attribute"] == store.NAME:
            continue
        if r.get("value_type", "str") != "uuid":
            add(r["attribute"], r["entity"], r["value"])
        elif r["attribute"] != store.COMPONENT:
            hops.setdefault(r["value"], []).append((r["entity"], r["attribute"]))
            if items:
                add(r["attribute"], r["entity"], r["value"])
    for r in rows:
        if r["entity"] in hops and r.get("value_type", "str") != "uuid" and r["attribute"] != store.NAME:
            for ent, a in hops[r["entity"]]:
                add(a + "." + r["attribute"], ent, r["value"])
    return values


def path_name(a, names):
    """A readable name for an attribute or a one-step path ("aSupportingQuote → theDescription")."""
    return " → ".join(names.get(x) or x[:8] for x in a.split("."))


def listing(values, with_ids=False):
    """[{id, name, papers}] most-covered first ("papers": how many of the things have it, papers or items; with_ids:
    "ids", which ones, so the page can count only the items that still reach the node)."""
    names = store.names()
    return sorted(({"id": a, "name": path_name(a, names), "papers": len(v), **({"ids": list(v)} if with_ids else {})} for a, v in values.items()),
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


def of_items(ids):
    """The Attribute node's view of the items on its input wire (any items: papers, parts, rows): [{id, name, papers,
    items?}] most-covered first, "items" marking an attribute whose values are items."""
    rows = list(store.current())
    values = values_of(ids, rows, items=True)
    uuids = {r["attribute"] for r in rows if r["entity"] in set(ids) and r.get("value_type") == "uuid"}
    return [{**a, **({"items": True} if a["id"] in uuids else {})} for a in listing(values)], values


def item_names(vals):
    """{item id: name} for the item ids among an attribute's values."""
    ids = {v for vs in vals.values() for v in vs}
    names = store.names()
    return {i: names[i] for i in ids if i in names}


class ItemValues:
    """The runner's view of items' attributes, read again when it meets an item it hasn't seen (written during the run)."""
    def __init__(self):
        self.by = None

    def get(self, attr, item):
        if self.by is None or item not in self.by:
            self.by = {}
            rows = store.current()
            ents = {r["entity"] for r in rows}
            for a, per in values_of(ents, rows).items():
                for ent, vs in per.items():
                    self.by.setdefault(ent, {})[a] = vs
            self.by.setdefault(item, {})
        return self.by[item].get(attr, [])

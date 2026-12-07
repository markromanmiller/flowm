"""The Attribute node's data: the attributes things have in the store, and their values. Things are the project's items,
or, when the node is wired from a multi-answer extraction, that extraction's items (each its own entity in the store)."""
from . import store

LOOKUP_DONE = "658bfa65-4214-4104-816f-9dea4cd20f7f"   # aLookupDone (flowm/lookup.py): bookkeeping, not something to read


def values_of(ids, rows=None, items=False):
    """{attr id: {entity: [values]}} for the given entities. Names are left out. An attribute whose values are item ids
    (uuid) is followed one step: "a.b" is attribute b of the items that a points to (aSupportingQuote.theDescription).
    items: also the item-valued attributes themselves, their values the item ids (what Follow follows), and paths whose
    second step is item-valued."""
    ids, values, rows = set(ids), {}, list(rows if rows is not None else store.current())
    hops = {}                                          # target item -> [(entity, a)]
    def add(a, ent, v):                                # a dict as an ordered set: a hub item (one course, 1500 submissions)
        values.setdefault(a, {}).setdefault(ent, {})[v] = None   # reached from 800 rows made a list's `in` quadratic
    for r in rows:
        if r["entity"] not in ids or r["attribute"] in (store.NAME, LOOKUP_DONE):
            continue
        if r.get("value_type", "str") != "uuid":
            add(r["attribute"], r["entity"], r["value"])
        elif r["attribute"] != store.COMPONENT:
            hops.setdefault(r["value"], []).append((r["entity"], r["attribute"]))
            if items:
                add(r["attribute"], r["entity"], r["value"])
    for r in rows:                                     # the second step: text, and (items) items too, e.g. an enrollment's section
        if r["entity"] in hops and r["attribute"] not in (store.NAME, store.COMPONENT, LOOKUP_DONE) and (items or r.get("value_type", "str") != "uuid"):
            for ent, a in hops[r["entity"]]:
                add(a + "." + r["attribute"], ent, r["value"])
    return {a: {e: list(vs) for e, vs in per.items()} for a, per in values.items()}


def path_name(a, names):
    """A readable name for an attribute or a one-step path ("aSupportingQuote → theDescription")."""
    return " → ".join(names.get(x) or x[:8] for x in a.split("."))


def listing(values, with_ids=False):
    """[{id, name, count}] most-covered first ("count": how many of the things have it; with_ids:
    "ids", which ones, so the page can count only the items that still reach the node)."""
    names = store.names()
    return sorted(({"id": a, "name": path_name(a, names), "count": len(v), **({"ids": list(v)} if with_ids else {})} for a, v in values.items()),
                  key=lambda x: (-x["count"], x["name"].lower()))


def of_items(ids):
    """The Attribute node's view of the items on its input wire (any items: included items, parts, rows): [{id, name, count,
    items?}] most-covered first, "items" marking an attribute whose values are items."""
    rows = list(store.current())
    values = values_of(ids, rows, items=True)
    ids = set(ids)
    uuids = {r["attribute"] for r in rows if r["entity"] in ids and r.get("value_type") == "uuid"}
    hops = {r["value"] for r in rows if r["entity"] in ids and r["attribute"] in uuids}   # a path is item-valued when its second step is
    step2 = {r["attribute"] for r in rows if r["entity"] in hops and r.get("value_type") == "uuid"}
    item_path = lambda a: a in uuids or ("." in a and a.split(".")[-1] in step2)
    return [{**a, **({"items": True} if item_path(a["id"]) else {})} for a in listing(values)], values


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

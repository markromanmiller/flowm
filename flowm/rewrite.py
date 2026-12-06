"""Rewriting rules: statements rewritten by a rule, the new one preferred and the old one still meaningful.

A RewritingRule is an item; what it does depends on its other component. The first kind, ExternalIDRule, says that a
string value is another system's id for an item here:

    aComponent of {rule} is RewritingRule, ExternalIDRule
    theSourceComponent / theSourceAttribute of {rule}: `<attribute> of <an item of that component> is "<string>"`
    theTargetComponent / theTargetAttribute of {rule}: is rewritten to the one item of that component whose attribute
                                                      has that string as its value

Applying it writes `<attribute> of <item> is <target item>` and `aRewriting of <old handle> is <new handle>`, in the
set the old statement is in; the batch's ProvenanceInfo has theRewritingRule. The current view leaves out a rewritten
statement as it does a replaced one (store.read_current). A value that matches no item, or several, stays as it is.

The pass runs after every store.write whose statements could matter (a rule's terms, a source or target attribute, a
target component's member), in whichever process wrote them, so the order things arrive in doesn't matter: a rule
added later rewrites what's there, and a target that appears later catches the values waiting for it. A rule stops
applying when removed (theRemovalTime, anErratum); what it rewrote stays written.
"""
import threading, uuid
from pathlib import Path

from . import store

REWRITING_RULE = "629b3b93-9380-40cd-b896-ef4edfb0ff67"   # RewritingRule (component)
EXTERNAL_ID_RULE = "150b9cb1-8c14-47a5-bb8b-889f2db98a74"  # ExternalIDRule (component)
REWRITING = "c2f1816f-f6aa-4d2d-9eed-a6cc45af988e"        # aRewriting (old handle -> new handle)
BY_RULE = "10d083da-af23-4a50-8dd4-477a90e81b9d"          # theRewritingRule (of a ProvenanceInfo)
SRC_COMP = "ff14ddae-f710-4a14-b221-0aef7b44b9b7"         # theSourceComponent
SRC_ATTR = "7533e7d1-144a-43d1-8c1a-14ab4892a6b9"         # theSourceAttribute
TGT_COMP = "b00fdcfb-4647-4005-b8f8-ee45863aef6e"         # theTargetComponent
TGT_ATTR = "55b92e5c-cc3d-463b-9688-fcabcebb15f3"         # theTargetAttribute
A_TODO = "e1f0b9ec-74cc-4fa0-b824-ab9eae0aee17"           # aToDo (Trunky's)
SLOT_REQ = "24762266-9337-4930-b88c-55b6af4e7642"

VOCAB = [
    (REWRITING_RULE, "RewritingRule", "Tags an item as a rule that rewrites statements: each one it applies to gets a new "
     "statement preferred in its place (aRewriting), the old one still meaningful. What it rewrites, and to what, is said "
     "by its other component (e.g. ExternalIDRule)."),
    (EXTERNAL_ID_RULE, "ExternalIDRule", "A RewritingRule for a string value that is another system's id: `theSourceAttribute "
     "of <an item of theSourceComponent> is \"<id>\"` becomes `... is <the item of theTargetComponent whose "
     "theTargetAttribute is \"<id>\">`. No match, or several: left as it is."),
    (REWRITING, "aRewriting", "Points from a statement's handle to the statement a RewritingRule wrote from it. The new one "
     "is preferred; unlike aReplacement, the old one is still meaningful (it is what the source said). The new statement's "
     "provenance names the rule (theRewritingRule)."),
    (BY_RULE, "theRewritingRule", "Points from a ProvenanceInfo to the RewritingRule that wrote its statements."),
    (SRC_COMP, "theSourceComponent", "The component of the items whose statements a rule rewrites."),
    (SRC_ATTR, "theSourceAttribute", "The attribute of the statements a rule rewrites."),
    (TGT_COMP, "theTargetComponent", "The component of the items a rule's rewritten values point at."),
    (TGT_ATTR, "theTargetAttribute", "The attribute of a target item whose value a rule matches the old value against."),
]
COPIED = [(A_TODO, "aToDo", "Free-text follow-up task not yet done, attached to whatever entity it's relevant to.")]
SLOTS = [(EXTERNAL_ID_RULE, SLOT_REQ, a) for a in (SRC_COMP, SRC_ATTR, TGT_COMP, TGT_ATTR)]
TERMS = {REWRITING_RULE, EXTERNAL_ID_RULE, SRC_COMP, SRC_ATTR, TGT_COMP, TGT_ATTR}

_busy = threading.local()
_rules, _seen = None, None       # the rules this process knows, and the set files as they were then (another process may
                                 # have written a rule since: read them again when a file other than our own changed)


def rules(rows=None):
    rows = rows if rows is not None else store.current()
    comps, about = {}, {}
    for r in rows:
        about.setdefault(r["entity"], {}).setdefault(r["attribute"], r["value"])
        if r["attribute"] == store.COMPONENT:
            comps.setdefault(r["entity"], set()).add(r["value"])
    out = []
    for e, cs in comps.items():
        if REWRITING_RULE in cs and EXTERNAL_ID_RULE in cs:
            a = about[e]
            if all(a.get(k) for k in (SRC_COMP, SRC_ATTR, TGT_COMP, TGT_ATTR)):
                out.append({"id": e, "sc": a[SRC_COMP], "sa": a[SRC_ATTR], "tc": a[TGT_COMP], "ta": a[TGT_ATTR]})
    return out


def _matters(statements, known):
    """Could this batch change what a rule rewrites (or which rules there are)?"""
    for st in statements:
        a, e, v = st[-4:-1]
        if a in TERMS or v in TERMS or a == store.REMOVAL or a == store.ERRATUM:
            return True
        for r in known:
            if a in (r["sa"], r["ta"]) or (a == store.COMPONENT and v in (r["sc"], r["tc"])):
                return True
    return False


def after_write(statements, set_name):
    """Called by store.write: run the rules if this batch could matter to them."""
    global _rules, _seen
    if getattr(_busy, "on", False):
        return
    others = tuple(k for k in store._key() if Path(str(k[0])).name != set_name)
    if _rules is None or others != _seen:
        _rules, _seen = rules(), others
    if not _matters(statements, _rules):
        return
    _busy.on = True
    try:
        rows = store.current()
        _rules = rules(rows)
        for r in _rules:
            apply(r, rows)
    finally:
        _busy.on = False


def apply(rule, rows):
    """Rewrite what this rule finds now. Returns how many statements it rewrote."""
    comps = {}
    for r in rows:
        if r["attribute"] == store.COMPONENT:
            comps.setdefault(r["entity"], set()).add(r["value"])
    targets = {}
    for r in rows:
        if r["attribute"] == rule["ta"] and rule["tc"] in comps.get(r["entity"], ()):
            targets.setdefault(r["value"].strip(), set()).add(r["entity"])
    by_set = {}
    for r in rows:
        if r["attribute"] != rule["sa"] or r["value_type"] == "uuid" or rule["sc"] not in comps.get(r["entity"], ()):
            continue
        t = targets.get(r["value"].strip(), ())
        if len(t) == 1:
            h = str(uuid.uuid4())
            by_set.setdefault(r["set"], []).extend([(h, rule["sa"], r["entity"], next(iter(t)), "uuid"), (REWRITING, r["handle"], h, "uuid")])
    for s, st in by_set.items():
        store.write(s, st, f"Rewritten by an ExternalIDRule ({rule['id']}).", about_provenance=[(BY_RULE, rule["id"], "uuid")])
    return sum(len(v) // 2 for v in by_set.values())

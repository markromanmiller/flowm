"""FlowM's extraction calls and their answers, written as Trunky statements in the project's set.

A node and a call are two things. The node (component FlowMNode, found by theFlowMNodeID "<project>/<node id>") lasts
while you edit it; a call (component FlowMExtraction) is one exact way of asking: its instructions, model, input, item
component, quote policy and item fields. The node lists every call it has had (aCall), the one matching its text now
(theCurrentCall) and the one whose answers it shows (theLastRunCall). Calls are made when answers go through: a run
with text no call of the node has had makes a new call, and text an earlier call had reuses that call.

Answers use the call as the attribute: "<call> of <paper> is <answer text>", or, for a many-answer extraction,
"<call> of <paper> is <item>" for each item, the item carrying its fields, theAnswerText and its supporting quotes
(VerbatimFromPaper items with theQuoteMatchScore). Asking the same call of a paper again ends its earlier answers there
(theRemovalTime); a new call leaves the old call's answers in place.
"""
import datetime as dt, uuid

from . import config, store

VOCAB = "flowm-vocabulary.csv"
MINTED = {   # FlowM's own terms that this module mints in the vocabulary set the first time it needs them
    "aFieldOption": "Placed on an anItemField statement (by its handle): one option the field's value must be, by name. "
                    "Its criterion sits on this statement as theOptionCriterion.",
    "theOptionCriterion": "Placed on an aFieldOption statement (by its handle): what counts as that option, verbatim.",
    "ExtractedItem": "One item a many-answer FlowM extraction returned, when the extraction names no component of its own.",
    "FlowMPair": "An ordered pair of two different papers, made by a FlowM Pairs node: theFirst, then theNext. The same two "
                 "papers the other way round are another pair.",
    "theFirst": "Placed on a FlowMPair: the pair's first paper.",
    "theNext": "Placed on a FlowMPair: the pair's second paper (the one after theFirst).",
}
u = lambda: str(uuid.uuid4())
utc_now = lambda: dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def _index():
    rows = store.current()
    by_ent, ids = {}, {}
    for r in rows:
        by_ent.setdefault(r["entity"], []).append(r)
        if r["attribute"] == store.NAME and (r["value"] not in ids or r["set"] == VOCAB):   # name -> id, FlowM's vocabulary first
            ids[r["value"]] = r["entity"]
    return rows, by_ent, ids


def _term(name, ids, note):
    """The id of the attribute or component called name, minting it in the vocabulary set if there is none."""
    if name in ids:
        return ids[name]
    i = u()
    st = [(store.NAME, i, name, "str")]
    st.append((INTENT, i, MINTED[name], "str") if name in MINTED else (store.NOTE, i, note, "str"))
    store.write(VOCAB, st, f"Minted by FlowM: {name}.")
    ids[name] = i
    return i


INTENT = "9ca34038-1a65-4ede-88c5-1492ab4bc249"     # theIntention


def node_def(n):
    """What a call of this node would be, in the terms call_def reads back from the statements."""
    multi = bool(n.get("multi"))
    return {"instructions": str(n.get("question") or n.get("title") or "").strip(), "model": config.model_of(n),
            "input": n.get("input") or "full text",
            "component": (str(n.get("target") or "").strip() or "ExtractedItem") if multi else None,
            "quotes": "no quotes" if n.get("quotes") is False else "supporting quotes required",
            "fields": [(f["name"].strip(), str(f.get("question") or "").strip(),
                        [(o["name"].strip(), str(o.get("criterion") or "").strip()) for o in f.get("options") or [] if str(o.get("name") or "").strip()])
                       for f in (n.get("itemFields") or []) if multi and str(f.get("name") or "").strip()]}


def call_def(call, by_ent, ids):
    st = by_ent.get(call, [])
    names = {v: k for k, v in ids.items()}
    one = lambda rows, name: next((r["value"].strip() for r in rows if r["attribute"] == ids.get(name)), "")
    fields = []
    for r in st:
        if r["attribute"] != ids.get("anItemField"):
            continue
        sub = by_ent.get(r["handle"], [])
        opts = [(o["value"].strip(), one(by_ent.get(o["handle"], []), "theOptionCriterion")) for o in sub if o["attribute"] == ids.get("aFieldOption")]
        fields.append((names.get(r["value"], r["value"]), one(sub, "theFieldInstructions"), opts))
    comp = one(st, "theItemComponent")
    return {"instructions": one(st, "theInstructions"), "model": one(st, "theModel"), "input": one(st, "theInputSection"),
            "component": names.get(comp, comp) if comp else None, "quotes": one(st, "theQuotePolicy"), "fields": fields}


def _point(node, attr, value, by_ent, out):
    """theCurrentCall / theLastRunCall of node is value: written once, later values replace the earlier statement."""
    old = [r for r in by_ent.get(node, []) if r["attribute"] == attr]
    if any(r["value"] == value for r in old):
        return
    h = u()
    out.append((h, attr, node, value, "uuid"))
    out += [(store.REPLACEMENT, r["handle"], h, "uuid") for r in old]


def call_for(project, n):
    """The call this node's text makes now: an earlier call of the node with the same definition, or a new one.
    Makes the node's item if it has none, and points theCurrentCall and theLastRunCall at the call."""
    rows, by_ent, ids = _index()
    for name in ("aFieldOption", "theOptionCriterion"):
        _term(name, ids, "")
    want = node_def(n)
    code = n.get("code") or n["id"]
    key = f"{project}/{n['id']}"
    nid_attr = ids["theFlowMNodeID"]
    node = next((r["entity"] for r in rows if r["attribute"] == nid_attr and r["value"] == key), None)
    st = []
    if not node:
        node = u()
        st += [(store.COMPONENT, node, ids["FlowMNode"], "uuid"), (nid_attr, node, key, "str")]
    calls = [r["value"] for r in by_ent.get(node, []) if r["attribute"] == ids["aCall"]]
    call = next((c for c in calls if call_def(c, by_ent, ids) == want), None)
    if not call:
        call = u()
        st += [(store.COMPONENT, call, ids["FlowMExtraction"], "uuid"), (ids["theInstructions"], call, want["instructions"], "str"),
               (ids["theModel"], call, want["model"], "str"), (ids["theInputSection"], call, want["input"], "str"),
               (ids["theQuotePolicy"], call, want["quotes"], "str"), (ids["aCall"], node, call, "uuid")]
        if want["component"]:
            st.append((ids["theItemComponent"], call, _term(want["component"], ids, f"Items of {code} in FlowM project {project}."), "uuid"))
        for name, instr, opts in want["fields"]:
            h = u()
            st.append((h, ids["anItemField"], call, _term(name, ids, f"A field of {code}'s items in FlowM project {project}."), "uuid"))
            if instr:
                st.append((ids["theFieldInstructions"], h, instr, "str"))
            for oname, crit in opts:
                oh = u()
                st.append((oh, ids["aFieldOption"], h, oname, "str"))
                if crit:
                    st.append((ids["theOptionCriterion"], oh, crit, "str"))
    _point(node, ids["theCurrentCall"], call, by_ent, st)
    _point(node, ids["theLastRunCall"], call, by_ent, st)
    if st:
        store.write(store.project(project)["set"], st, f"FlowM: {code}'s call{' (new)' if call not in calls else ''}.")
    return call


def record(project, n, call, pid, answer):
    """Write one paper's fresh answer to the call. Returns the new item ids, in the answer's order (many-answer), or []."""
    rows, by_ent, ids = _index()
    st = [(store.REMOVAL, r["handle"], utc_now(), "str") for r in rows if r["attribute"] == call and r["entity"] == pid]

    def quotes(on, qs):
        for q in qs or []:
            if not (isinstance(q, dict) and str(q.get("quote") or "").strip()):
                continue
            qi = u()
            st.extend([(ids["aSupportingQuote"], on, qi, "uuid"), (store.COMPONENT, qi, ids["VerbatimFromPaper"], "uuid"),
                       (ids["theDescription"], qi, q["quote"].strip(), "str")])
            if q.get("score") is not None:
                st.append((ids["theQuoteMatchScore"], qi, f"{float(q['score']):.1f}", "float"))

    made = []
    if n.get("multi"):
        comp = _term(node_def(n)["component"], ids, "")
        fields = [(f["name"].strip(), _term(f["name"].strip(), ids, "")) for f in n.get("itemFields") or [] if str(f.get("name") or "").strip()]
        for it in answer.get("items") or []:
            m = u(); made.append(m)
            st += [(call, pid, m, "uuid"), (store.COMPONENT, m, comp, "uuid")]
            for name, attr in fields:
                v = str(it.get(name) or "").strip()
                if v == "other" and str(it.get(name + "_other") or "").strip():
                    v = "other: " + str(it[name + "_other"]).strip()
                if v:
                    st.append((attr, m, v, "str"))
            if str(it.get("text") or "").strip():
                st.append((ids["theAnswerText"], m, str(it["text"]).strip(), "str"))
            quotes(m, it.get("quotes"))
    else:
        text = str(answer.get("answer") or "").strip()
        if text and not text.startswith("[the model's answer could not be read"):
            h = u()
            st.append((h, call, pid, text, "str"))
            quotes(h, answer.get("quotes"))
    if st:
        store.write(store.project(project)["set"], st, f"FlowM: {n.get('code') or n['id']}'s answer for one paper.")
    return made


def pair_ids(project, pairs):
    """The FlowMPair item for each (first, next) of papers, in order: the one already in the sets, or a new one written
    to the project's set. A pair is the same item in every project."""
    rows, by_ent, ids = _index()
    comp, first, nxt = (_term(x, ids, "") for x in ("FlowMPair", "theFirst", "theNext"))
    have = {}
    for e in {r["entity"] for r in rows if r["attribute"] == store.COMPONENT and r["value"] == comp}:
        f = next((r["value"] for r in by_ent.get(e, []) if r["attribute"] == first), None)
        x = next((r["value"] for r in by_ent.get(e, []) if r["attribute"] == nxt), None)
        if f and x:
            have.setdefault((f, x), e)
    st, out = [], []
    for f, x in pairs:
        if (f, x) not in have:
            m = have[(f, x)] = u()
            st += [(store.COMPONENT, m, comp, "uuid"), (first, m, f, "uuid"), (nxt, m, x, "uuid")]
        out.append(have[(f, x)])
    if st:
        store.write(store.project(project)["set"], st, f"FlowM: {len(st) // 3} new pair{'s' if len(st) > 3 else ''} of papers.")
    return out

"""FlowM's extraction calls and their answers, written as Trunky statements in the project's set.

A node and a call are two things. The node (component FlowMNode, found by theFlowMNodeID "<project>/<node id>") lasts
while you edit it; a call (component FlowMExtraction) is one exact way of asking: its instructions, model, input, item
component, quote policy and item fields. The node lists every call it has had (aCall), the one matching its text now
(theCurrentCall) and the one whose answers it shows (theLastRunCall). Calls are made when answers go through: a run
with text no call of the node has had makes a new call, and text an earlier call had reuses that call.

Answers use the call as the attribute: "<call> of <item> is <answer text>", or, for a many-answer extraction,
"<call> of <item> is <part>" for each part, which carries its fields, theAnswerText and its supporting quotes
(VerbatimFromPaper items with theQuoteMatchScore). Asking the same call of an item again ends its earlier answers there
(theRemovalTime); a new call leaves the old call's answers in place.
"""
import hashlib
import datetime as dt, uuid

from . import config, sources, store, vocab

VOCAB = "flowm-vocabulary.csv"
MINTED = {   # FlowM's own terms that this module mints in the vocabulary set the first time it needs them
    "aFieldOption": "Placed on an anItemField statement (by its handle): one option the field's value must be, by name. "
                    "Its criterion sits on this statement as theOptionCriterion.",
    "theOptionCriterion": "Placed on an aFieldOption statement (by its handle): what counts as that option, verbatim.",
    "FlowMPair": "An ordered pair of two items, made by a FlowM Join (pairs): theFirst, then theNext. The same two items "
                 "the other way round are another pair.",
    "theFirst": "Placed on a FlowMPair: the pair's first item (any item: a paper, a Sheet's row, a part of something).",
    "theNext": "Placed on a FlowMPair: the pair's second item (the one after theFirst).",
}
u = lambda: str(uuid.uuid4())
utc_now = lambda: dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


KNOWN = {   # FlowM's own terms, by id: names change (theInputSection is now theInputText) and needn't be unique
    "theFlowMNodeID": "88f4a800-61c8-49d4-ad27-c48d12d52fa4", "FlowMNode": "f69b4321-0364-4ae4-b81a-5b6b8fa4d794",
    "aCall": "11fd20a7-fd86-483e-b2f0-401c74f00613", "FlowMExtraction": "c5591fe1-e34e-448a-8147-9dc6d1ef3c25",
    "theInstructions": "8a9ec1f7-11cd-46cb-bb38-cdbec00b08e1", "theModel": "bedaf236-bd15-4093-ad71-be3b9acae25f",
    "theInputSection": "e6e56b95-36fb-4e83-ad41-e2c4fe7d2d75", "theQuotePolicy": "1584d948-ccc4-4e26-9b56-411e8aecebe5",
    "theItemComponent": "e5c0c362-780f-409d-b8b2-b09002f1669d", "anItemField": "73d3c104-93e4-468e-86f1-49a2ae370c92",
    "theFieldInstructions": "5dda008b-aaee-4665-8946-f20bb3bea245", "aFieldOption": "c1d215f2-95ae-41a5-9934-fe6b55492741",
    "theOptionCriterion": "7d68e971-604f-4639-9bb1-9b2292e05867", "theCurrentCall": "b1da9b47-ea70-49a0-9026-0d39ad8bda67",
    "theLastRunCall": "fc2528e6-f245-4ee6-8e5c-712aa6a4b569", "aSupportingQuote": "56096680-5019-4aa0-9040-dec59e6c51e5",
    "VerbatimFromPaper": "bf803044-4ef6-4671-ba50-910d967a175b", "theDescription": "05d61805-e171-4bdc-a770-3cf2ed75cf44",
    "theQuoteMatchScore": "22580962-230f-469a-8ae6-fc9c715abe06", "theAnswerText": "e7978ea0-06b6-47f5-849a-0218daf81600",
    "FlowMPair": "53b34a81-ff0b-494e-b9bb-994ff4d73e85", "theFirst": "2818b279-904b-4cc3-884a-3073b8edfe16",
    "theNext": "4e24372e-d633-4e6d-bee2-f9bf60198ef1",
}


def _index():
    rows = store.current()
    by_ent, ids = {}, {}
    for r in rows:
        by_ent.setdefault(r["entity"], []).append(r)
        if r["attribute"] == store.NAME and (r["value"] not in ids or r["set"] == VOCAB):   # name -> id (components and
            ids[r["value"]] = r["entity"]                                                  # fields people name)
    ids.update(KNOWN)
    return rows, by_ent, ids


def _term(name, ids, note):
    """The id of the attribute or component called name, minting it in the vocabulary set if there is none. FlowM's own
    terms (KNOWN) keep their ids; the first use names one that a new data folder doesn't have yet."""
    if name in KNOWN:
        i = KNOWN[name]
        if i not in store.names():
            store.write(VOCAB, [(store.NAME, i, name, "str"), (INTENT, i, MINTED[name], "str") if name in MINTED else (store.NOTE, i, note, "str")],
                        f"Minted by FlowM: {name}.")
        return i
    if name in ids:
        return ids[name]
    i = u()
    st = [(store.NAME, i, name, "str")]
    st.append((INTENT, i, MINTED[name], "str") if name in MINTED else (store.NOTE, i, note, "str"))
    store.write(VOCAB, st, f"Minted by FlowM: {name}.")
    ids[name] = i
    return i


INTENT = "9ca34038-1a65-4ede-88c5-1492ab4bc249"     # theIntention


UNNAMED = "(a component of its own, unnamed)"   # a many-answer extraction that names no component: its items get one


def shared(rows, component, same):
    """An existing call of this component with the same definition, from any node in any project: identical calls are
    the same call, so their answers count wherever the question is asked."""
    return next((r["entity"] for r in rows if r["attribute"] == store.COMPONENT and r["value"] == component and same(r["entity"])), None)


def source_of(nodes, edges, n):
    """What a question reads (askInput() in flow.html): ("own", text name or "attr:<id>"), ("concat", id),
    ("fill", id), ("attr", id), ("attritems", id), ("items" | "olditems", extraction id). edges: with route points
    collapsed (routes.through) and inactive nodes' edges dropped."""
    ins = [(e, nodes[e["from"]]) for e in edges if e["to"] == n["id"] and e["from"] in nodes]
    jev = n["kind"] in ("noul", "choice")
    multi = lambda m, e: m["kind"] == "extract" and m.get("multi") and e.get("port") in ("answered", "old")

    def match_src(mid):
        return next((e["from"] for e in edges if e["to"] == mid and e["from"] in nodes and multi(nodes[e["from"]], e)), None)

    def attr_items(aid):
        for e in edges:
            if e["to"] == aid and e["from"] in nodes:
                m = nodes[e["from"]]
                if multi(m, e) or (m["kind"] == "match" and match_src(m["id"])):
                    return True
        return False
    for kind in ("concat", "fill", "attr"):    # a StringFormat (concat) with a template is "filled in"; an older flow's Fill too
        e = next((e for e, m in ins if m["kind"] == kind), None)
        if e and kind == "concat" and str(nodes[e["from"]].get("template") or "").strip():
            return ("fill", e["from"])
        if e and (kind != "fill" or jev):
            return ("attritems" if kind == "attr" and attr_items(e["from"]) else kind, e["from"])   # over parts: each part (any question)
    e = next((e for e, m in ins if jev and multi(m, e)), None)
    if e:
        return ("items" if e["port"] == "answered" else "olditems", e["from"])
    mm = next((m["id"] for e, m in ins if jev and m["kind"] == "match" and match_src(m["id"])), None)
    if mm:
        return ("items", match_src(mm))
    return ("own", n.get("input") or sources.default_text("extract" if n["kind"] == "extract" else "jev"))   # one of the item's own texts


def input_desc(src, nodes, project):
    """A call's theInputText: what its question reads. The same in every project where the text is (an item's own text, an
    attribute, each answer of an extraction); tied to the node that builds it where the text depends on the flow (a
    Concatenate or Fill node), so two projects never share a call that reads different text. inputDesc() in flow.html."""
    kind, key = src   # ("own", "attr:<id>"): an attribute picked on the card, read as an Attribute node wired in would be
    return {"own": lambda: f"the attribute {key[5:]}" if str(key).startswith("attr:") else key, "attr": lambda: f"the attribute {nodes[key].get('attribute')}",
            "attritems": lambda: f"the attribute {nodes[key].get('attribute')} of each answer", "items": lambda: "each answer",
            "olditems": lambda: "each old answer", "concat": lambda: f"concatenated at {project}/{key}",
            "fill": lambda: f"filled in at {project}/{key}"}[kind]()


def with_inputs(flow, project):
    """The flow's active nodes by id, each question given "_input" (input_desc), as node_def and jev_def read it."""
    from . import routes
    nodes = {n["id"]: dict(n) for n in flow.get("nodes", []) if not n.get("inactive")}
    edges = [e for e in flow.get("edges", []) if e["from"] in nodes and e["to"] in nodes]
    edges = routes.through(list(nodes.values()), edges)
    real = {k: n for k, n in nodes.items() if n.get("kind") != "route"}
    for n in real.values():
        if n["kind"] in ("noul", "choice", "extract"):
            n["_input"] = input_desc(source_of(real, edges, n), real, project)
    return real


def node_def(n):
    """What a call of this node would be, in the terms call_def reads back from the statements."""
    multi = bool(n.get("multi"))
    return {"instructions": str(n.get("question") or n.get("title") or "").strip(), "model": config.model_of(n),
            "input": n.get("_input") or n.get("input") or "full text",
            "component": (str(n.get("target") or "").strip() or UNNAMED) if multi else None,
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
            "component": (names.get(comp) or UNNAMED) if comp else None, "quotes": one(st, "theQuotePolicy"), "fields": fields}


def _camel(text):
    """"co-presence measure" -> "CoPresenceMeasure"; a name already in that shape is kept."""
    words = [w for w in __import__("re").split(r"[^0-9A-Za-z]+", str(text or "")) if w]
    return "".join(w if w[1:] != w[1:].lower() and w[0].isupper() else w[:1].upper() + w[1:] for w in words)


def call_name(n, kind, component, ordinal):
    """A call's theName, as an attribute of its answers: multiplicity, what the values are, node code.call number
    ("aCoPresenceMeasure N17.3", "theScore N1.4", "theBestOption N5.1", "theAnswer N7.2"; items of an unnamed
    component: "anAnswer N19.1"). The number is the call's
    place among the node's calls, in the order they were made. A rename later is a new theName (names needn't stay
    current or be unique)."""
    code = f"{n.get('code') or n['id']}.{ordinal}"
    if kind == "noul":
        return f"theScore {code}"
    if kind == "choice":
        return f"theBestOption {code}"
    if not component:
        return f"theAnswer {code}"
    raw = "anAnswer" if component == UNNAMED else component                       # items of a component nobody named
    if __import__("re").fullmatch(r"(a|an)[A-Z][0-9A-Za-z]*", str(raw).strip()):   # already says it's several
        return f"{str(raw).strip()} {code}"
    c = _camel(raw)
    return f"{'an' if c[:1].lower() in 'aeiou' else 'a'}{c} {code}"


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
    call = next((c for c in calls if call_def(c, by_ent, ids) == want), None) or shared(rows, ids["FlowMExtraction"], lambda c: call_def(c, by_ent, ids) == want)
    if call and call not in calls:                # the same call asked from another node (another project): it's this one too
        st.append((ids["aCall"], node, call, "uuid"))
    if not call:
        call = u()
        st += [(store.COMPONENT, call, ids["FlowMExtraction"], "uuid"), (ids["theInstructions"], call, want["instructions"], "str"),
               (ids["theModel"], call, want["model"], "str"), (ids["theInputSection"], call, want["input"], "str"),
               (ids["theQuotePolicy"], call, want["quotes"], "str"), (ids["aCall"], node, call, "uuid"),
               (store.NAME, call, call_name(n, "extract", want["component"], len(calls) + 1), "str")]
        if want["component"] == UNNAMED:        # no component named: the node's own, unnamed (the one its earlier calls used)
            comp = next((r["value"] for c in calls for r in by_ent.get(c, []) if r["attribute"] == ids["theItemComponent"]
                         and r["value"] not in store.names()), None) or u()
            st.append((ids["theItemComponent"], call, comp, "uuid"))
        elif want["component"]:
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


def digested(st, call, entity, digest):
    """Put theInputDigest (the hash of the text the call read) on each `<call> of <entity>` statement in st, so a later
    run can tell whether the answer is still current: same call, same text."""
    if not digest:
        return st
    out = []
    for x in st:
        if x[-4] == call and x[-3] == entity:
            h = x[0] if len(x) == 5 else u()
            out += [(h, *x[-4:]), (vocab.THE_INPUT_DIGEST, h, digest, "str")]
        else:
            out.append(x)
    return out


def digest_of(text):
    """The digest recorded with an answer: as runs/latest's inputHash (sha1, 12 hex digits)."""
    return hashlib.sha1(str(text).encode()).hexdigest()[:12]


def record(project, n, call, pid, answer, recorded=None, note=None, digest=None):
    """Write one item's fresh answer to the call. Returns the new item ids, in the answer's order (many-answer), or [].
    recorded, note: when it was asked and what to say, if not now (moving earlier answers in). digest: of the text read."""
    rows, by_ent, ids = _index()
    st = [(store.REMOVAL, r["handle"], recorded or utc_now(), "str") for r in store.current(nil=True) if r["attribute"] == call and r["entity"] == pid]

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
        comp = next((r["value"] for r in by_ent.get(call, []) if r["attribute"] == ids["theItemComponent"]), None) \
            or _term(node_def(n)["component"], ids, "")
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
        if not made:                              # asked, and it found nothing: Trunky's nil UUID ("known to be absent")
            st.append((call, pid, store.NIL, "uuid"))
    else:
        text = str(answer.get("answer") or "").strip()
        if not text:
            st.append((call, pid, store.NIL, "uuid"))
        if text and not text.startswith("[the model's answer could not be read"):
            h = u()
            st.append((h, call, pid, text, "str"))
            quotes(h, answer.get("quotes"))
    if st:
        store.write(store.project(project)["set"], digested(st, call, pid, digest), note or f"FlowM: {n.get('code') or n['id']}'s answer for one item.", recorded=recorded)
    return made


def named_attr(project, n, mint=True):
    """The attribute an Ask's Writes names (one answer per item), or None: the node's terms.attr if it has one, else the
    attribute its FlowMNode defines under that name, else (mint) a new one, defined by the node (aDefinedTerm)."""
    if n.get("kind") == "extract" and n.get("multi"):
        return None
    a = ((n.get("terms") or {}).get("attr") or "").strip()
    name = str(n.get("target") or "").strip()
    if a or not name:
        return a or None
    rows, by_ent, ids = _index()
    key = f"{project}/{n['id']}"
    node = next((r["entity"] for r in rows if r["attribute"] == store.FLOWM_NODE_ID and r["value"] == key), None)
    nm = store.names()
    calls = {r["value"] for r in by_ent.get(node, []) if r["attribute"] == vocab.A_CALL} if node else set()
    got = next((r["value"] for r in by_ent.get(node, []) if r["attribute"] == store.DEFINED_TERM and r["value"] not in calls
                and nm.get(r["value"]) == name), None) if node else None
    if got or not mint:
        return got
    st = []
    if not node:
        node = u()
        st += [(store.COMPONENT, node, vocab.FLOWM_NODE, "uuid"), (store.FLOWM_NODE_ID, node, key, "str")]
    a = u()
    st += [(store.NAME, a, name, "str"), (store.DEFINED_TERM, node, a, "uuid"),
           (vocab.INTENT, a, f"What {n.get('code') or n['id']} in FlowM project {project} answers about each item: its "
                             "current call's answer, copied here (theFlowMCall of the provenance says which call).", "str")]
    store.write(store.project(project)["set"], st, f"FlowM: {n.get('code') or n['id']}'s attribute {name} (new).")
    return a


def sync_named(project, n, call, entities, fresh=()):
    """Copy the current call's answer about each entity to the attribute the Ask's Writes names. A value already there is
    replaced (aReplacement) when the call has a different answer and either the item was just asked (fresh) or the value
    came from an earlier call (theFlowMCall of its provenance); a value someone entered stays until the item is asked
    again. "Nothing found" ends the value of an item just asked. Returns how many values changed."""
    attr = named_attr(project, n)
    if not attr or not call:
        return 0
    every = store.current(nil=True)
    want = set(entities)
    prov_of = {r["entity"]: r["value"] for r in every if r["attribute"] == store.PROVENANCE}
    by_call = {r["entity"] for r in every if r["attribute"] == vocab.FLOWM_CALL}
    names = store.names()
    ans, cur = {}, {}
    for r in every:
        if r["entity"] in want:
            if r["attribute"] == call:
                ans[r["entity"]] = r
            elif r["attribute"] == attr:
                cur.setdefault(r["entity"], []).append(r)
    st, changed, now = [], 0, utc_now()
    fresh = set(fresh)
    for e in want:
        r = ans.get(e)
        if not r:
            continue
        if r["value"] == store.NIL:
            if e in fresh:
                st += [(store.REMOVAL, x["handle"], now, "str") for x in cur.get(e, [])]
                changed += bool(cur.get(e))
            continue
        v, t = (r["value"], r["value_type"]) if n["kind"] != "choice" else (names.get(r["value"], ""), "str")
        if not str(v).strip():
            continue
        old = cur.get(e, [])
        if any(x["value"] == v for x in old):
            continue
        if old and not (e in fresh or any(prov_of.get(x["handle"]) in by_call for x in old)):
            continue                                        # someone's own value: kept until the item is asked again
        h = u()
        st.append((h, attr, e, v, t))
        if old:
            st.append((store.REPLACEMENT, old[0]["handle"], h, "uuid"))
            st += [(store.REMOVAL, x["handle"], now, "str") for x in old[1:]]
        changed += 1
    if st:
        name = names.get(attr) or str(n.get("target") or "its attribute")
        store.write(store.project(project)["set"], st, f"FlowM: {n.get('code') or n['id']}'s answers copied to {name} ({names.get(call) or call[:8]}).",
                    about_provenance=[(vocab.FLOWM_CALL, call, "uuid")])
    return changed


# ---- Jev calls (noul, choice): the same node/call split as extractions, by UUID (flowm/vocab.py) ----

def jev_def(n):
    """What a Jev call of this node would be, in the terms jev_call_def reads back."""
    d = {"kind": n["kind"], "instructions": str(n.get("question") or n.get("title") or "").strip(), "model": config.model_of(n),
         "input": n.get("_input") or n.get("input") or "title + abstract"}
    if n["kind"] == "noul":
        d.update(true=str(n.get("trueCrit") or "yes").strip(), false=str(n.get("falseCrit") or "no").strip())
    else:
        d["choices"] = [(str(o["name"]).strip(), str(o.get("criterion") or "").strip()) for o in n.get("options") or [] if str(o.get("name") or "").strip()]
    return d


def jev_call_def(call, by_ent):
    from . import vocab as V
    st = by_ent.get(call, [])
    one = lambda rows, a: next((r["value"].strip() for r in rows if r["attribute"] == a), "")
    kind = "noul" if any(r["attribute"] == store.COMPONENT and r["value"] == V.JEV_NOUL_CALL for r in st) else \
        "choice" if any(r["attribute"] == store.COMPONENT and r["value"] == V.JEV_CHOICE_CALL for r in st) else None
    d = {"kind": kind, "instructions": one(st, V.INSTRUCTIONS), "model": one(st, V.MODEL), "input": one(st, V.INPUT_TEXT)}
    if kind == "noul":
        d.update(true=one(st, V.TRUE_CRIT), false=one(st, V.FALSE_CRIT))
    else:
        d["choices"] = [(one(by_ent.get(r["value"], []), store.NAME), one(by_ent.get(r["value"], []), V.OPTION_CRITERION))
                        for r in st if r["attribute"] == V.A_CHOICE]
    return d


def jev_choices(call, by_ent):
    """{option name: its JevChoiceCallChoice} of a choice call."""
    from . import vocab as V
    return {next((x["value"].strip() for x in by_ent.get(r["value"], []) if x["attribute"] == store.NAME), ""): r["value"]
            for r in by_ent.get(call, []) if r["attribute"] == V.A_CHOICE}


def jev_call_for(project, n, want=None, note=None):
    """The Jev call this node's text makes (want: a definition other than the node's current one, e.g. an older wording
    that stored answers were asked with): an earlier call of the node with the same definition, or a new one."""
    from . import vocab as V
    rows, by_ent, _ = _index()
    want = want or jev_def(n)
    key = f"{project}/{n['id']}"
    node = next((r["entity"] for r in rows if r["attribute"] == store.FLOWM_NODE_ID and r["value"] == key), None)
    st = []
    if not node:
        node = u()
        st += [(store.COMPONENT, node, V.FLOWM_NODE, "uuid"), (store.FLOWM_NODE_ID, node, key, "str")]
    calls = [r["value"] for r in by_ent.get(node, []) if r["attribute"] == V.A_CALL]
    call = next((c for c in calls if jev_call_def(c, by_ent) == want), None) or \
        shared(rows, V.JEV_NOUL_CALL if want["kind"] == "noul" else V.JEV_CHOICE_CALL, lambda c: jev_call_def(c, by_ent) == want)
    if call and call not in calls:                # the same call asked from another node (another project): it's this one too
        st.append((V.A_CALL, node, call, "uuid"))
    if not call:
        call = u()
        st += [(store.COMPONENT, call, V.JEV_NOUL_CALL if want["kind"] == "noul" else V.JEV_CHOICE_CALL, "uuid"),
               (V.INSTRUCTIONS, call, want["instructions"], "str"), (V.MODEL, call, want["model"], "str"),
               (V.INPUT_TEXT, call, want["input"], "str"), (V.A_CALL, node, call, "uuid"),
               (store.NAME, call, call_name(n, want["kind"], None, len(calls) + 1), "str")]
        if want["kind"] == "noul":
            st += [(V.TRUE_CRIT, call, want["true"], "str"), (V.FALSE_CRIT, call, want["false"], "str")]
        for name, crit in want.get("choices") or []:
            c = u()
            st += [(store.COMPONENT, c, V.JEV_CHOICE_CALL_CHOICE, "uuid"), (store.NAME, c, name, "str"), (V.A_CHOICE, call, c, "uuid")]
            if crit:
                st.append((V.OPTION_CRITERION, c, crit, "str"))
    if want == jev_def(n):
        _point(node, V.CURRENT_CALL, call, by_ent, st)
        _point(node, V.LAST_RUN_CALL, call, by_ent, st)
    if st:
        store.write(store.project(project)["set"], st, note or f"FlowM: {n.get('code') or n['id']}'s call{' (new)' if call not in calls else ''}.")
    return call


def record_jev(project, n, call, answers, recorded=None, note=None, digests=None):
    """Write Jev answers to one call, one write for all: answers [(item, answer)], the item an included item, a part or a pair.
    Noul: `<call> of <item> is <probability>`; choice: each option's probability under its JevChoiceCallChoice, and
    `<call> of <item> is <best option>`. Asking the same call of an item again ends its earlier answers there.
    digests: {item: digest of the text read}."""
    rows, by_ent, _ = _index()
    choices = jev_choices(call, by_ent) if n["kind"] == "choice" else {}
    attrs, st, said = {call, *choices.values()}, [], 0
    num = lambda x: f"{float(x):.6g}"
    for entity, a in answers:
        st += [(store.REMOVAL, r["handle"], recorded or utc_now(), "str") for r in by_ent.get(entity, []) if r["attribute"] in attrs]
        if n["kind"] == "noul":
            if a.get("noul") is not None:
                st.append((call, entity, num(a["noul"]), "float")); said += 1
        else:
            for name, p in (a.get("probabilities") or {}).items():
                if name in choices and p is not None:
                    st.append((choices[name], entity, num(p), "float")); said += 1
            if a.get("choice") in choices:
                st.append((call, entity, choices[a["choice"]], "uuid"))
    for entity, d in (digests or {}).items():
        st = digested(st, call, entity, d)
    if said:
        store.write(store.project(project)["set"], st, note or f"FlowM: {n.get('code') or n['id']}'s Jev answer{'s' if len(answers) > 1 else ''}.", recorded=recorded)
    return said


def pair_ids(project, pairs):
    """The FlowMPair item for each (first, next) of items, in order: the one already in the sets, or a new one written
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
        store.write(store.project(project)["set"], st, f"FlowM: {len(st) // 3} new pair{'s' if len(st) > 3 else ''} of items.")
    return out

"""FlowM's Trunky vocabulary for the generic refactor (docs/design/trunky-vocabulary.md), and the writes that put it in
data/sets/flowm-vocabulary.csv.

    python3 -m flowm.vocab            # what would be written
    python3 -m flowm.vocab --write    # write it (only what isn't there yet; safe to run again)

New terms get fixed ids here, so code can name them. Changes to existing terms are replacements (aReplacement of the
old statement's handle is the new one), so the old name or intention stays recoverable. Terms that come from Trunky
itself are copied with Trunky's ids. Every UUID FlowM's code hardcodes is listed as aReferencedUUID of FLOWM_CODE.
"""
import re, sys

from . import config, csvsheet, kinds, lookup, rewrite, sources, store

SET = "flowm-vocabulary.csv"
INTENT = "9ca34038-1a65-4ede-88c5-1492ab4bc249"            # theIntention
SLOT_REQ = "24762266-9337-4930-b88c-55b6af4e7642"          # aRequiredSlot
SLOT_OPT = "e8d0e88d-a8ea-4612-8e8c-a4be732d1a93"          # anOptionalSlot
REFERENCED = "9084efd2-1fcf-492e-9ec1-63ef91691f47"        # aReferencedUUID
ENUMERATED = "52f1a174-a1da-4594-9e7e-9e72fca7ba08"        # EnumeratedOptions
ENUM_OPTION = "eb7d9144-af89-4b89-9958-8bbcc533a6d3"       # anEnumeratedOption
FLOWM_QUESTION = "1a7ca18c-b2d0-44b7-ad2a-176ab4985e7b"
FLOWM_PAIR = "53b34a81-ff0b-494e-b9bb-994ff4d73e85"
FIRST = "2818b279-904b-4cc3-884a-3073b8edfe16"             # theFirst (of a FlowMPair)
NEXT = "4e24372e-d633-4e6d-bee2-f9bf60198ef1"              # theNext
OPTION_CRITERION = "7d68e971-604f-4639-9bb1-9b2292e05867"
INSTRUCTIONS = "8a9ec1f7-11cd-46cb-bb38-cdbec00b08e1"      # theInstructions
MODEL = "bedaf236-bd15-4093-ad71-be3b9acae25f"             # theModel
INPUT_TEXT = "e6e56b95-36fb-4e83-ad41-e2c4fe7d2d75"        # theInputText (was theInputSection)

JEV_NOUL_CALL = "aa582fd9-9b2b-4e25-97a6-6e91a926e6fd"
TRUE_CRIT = "838f7a5b-b5c1-4bac-9cee-7d6700b2d757"         # theTrueCriterion
FALSE_CRIT = "ddbd60f4-d69e-4c9b-8bbb-d93ac984b1c7"        # theFalseCriterion
A_CALL = "11fd20a7-fd86-483e-b2f0-401c74f00613"            # aCall (FlowMNode -> a call it has made)
CURRENT_CALL = "b1da9b47-ea70-49a0-9026-0d39ad8bda67"      # theCurrentCall
LAST_RUN_CALL = "fc2528e6-f245-4ee6-8e5c-712aa6a4b569"     # theLastRunCall

# New with the refactor
FLOWM_SHEET_COMPONENT = "44eb0fee-07d0-409e-8092-5398aa3df009"
JEV_CHOICE_CALL = "99f69263-c810-4624-bdf9-e9370c5c899d"
JEV_CHOICE_CALL_CHOICE = "c409c712-9830-4bd7-9148-ca682fb75847"
A_CHOICE = "9c2d418e-18f9-48f5-af28-8eca16defc34"
FLOWM_CODE = "39d88fa6-d2d1-4c1c-a9af-5bdc16b53b0e"
A_DEFINED_TERM = "650c40e1-7840-4a27-a33c-144ea1a51325"
THE_INPUT_DIGEST = "d528eaa5-6d23-4d80-844c-b83b18872288"
FLOWM_NODE = "f69b4321-0364-4ae4-b81a-5b6b8fa4d794"       # FlowMNode
FLOWM_CALL = "f3fb6e4c-e682-4396-9189-fa5bcb4d8be1"       # theFlowMCall (of a ProvenanceInfo)
LINK_ADDED = "98280d16-f047-438a-8f45-c073777f9f8c"       # Added (a Link's: from nothing)
LINK_DELETED = "ab14daa5-b5f8-43a6-9d59-f47d5546f430"     # Deleted (a Link's: to nothing)

NEW = [   # (id, name, intention)
    ("5eb18923-c99b-4dbd-8b95-749e3950d211", "FlowMInstance",
     "Tags an entity as one running FlowM: a server with its own data folder. What it may do is said about it, e.g. "
     "aReadableStorageDirectory. A FlowM finds itself as the FlowMInstance recorded in its own sets folder."),
    ("dec65da4-81f6-439e-b117-bf4de58f0779", "aReadableStorageDirectory",
     "A folder of Trunky set files (CSV) that this FlowMInstance may read, as an absolute path ending in /. Reading only: "
     "it never writes there unless told so elsewhere."),
    (FLOWM_SHEET_COMPONENT, "FlowMSheetComponent",
     "Tags a component made by a FlowM Sheet node for its own rows: a Sheet that has rows of its own gets one such "
     "component (unnamed until named), linked to the Sheet's FlowMNode, and every row carries it (aComponent). Its "
     "columns are attributes and its cells are values."),
    (JEV_CHOICE_CALL, "JevChoiceCall",
     "Tags an entity as one Jev 'choice' question: the exact question sent to a Jev model, carrying everything needed to "
     "re-ask it. Used as an attribute: `<call> of <item> is <choice>` records the option Jev rated most likely. Each of "
     "its options (aChoice, a JevChoiceCallChoice) is the attribute of that option's probability: "
     "`<choice> of <item> is <probability>` (0-1). Rewording the question or renaming an option makes a new call."),
    (JEV_CHOICE_CALL_CHOICE, "JevChoiceCallChoice",
     "One option of a JevChoiceCall. Its theName is the option name sent to Jev, verbatim; theOptionCriterion, if any, "
     "is the criterion sent with it. Used as an attribute: `<choice> of <item> is <probability>` (0-1)."),
    (A_CHOICE, "aChoice", "Placed on a JevChoiceCall: one of its options (a JevChoiceCallChoice). One statement per option."),
    (A_DEFINED_TERM, "aDefinedTerm",
     "Placed on a FlowMNode: an attribute or component the node defines and writes under -- a Manual or Match node's "
     "answer attribute, a Sheet's column attributes and its rows' component. One statement per term."),
    (THE_INPUT_DIGEST, "theInputDigest",
     "Placed on the statement of a call's answer (`<call> of <item> is <answer>`): the SHA-1 of the exact text the call "
     "read for that item, as 12 hex digits. The answer is current while the call is the one its node makes and the text "
     "it would read now has the same digest; an answer without one was given before digests were kept."),
    (FLOWM_CALL, "theFlowMCall",
     "Placed on a ProvenanceInfo: the FlowM call (a FlowMExtraction, JevNoulCall or JevChoiceCall) whose answers that "
     "batch's statements are. An Ask whose Writes names an attribute copies its current call's answer about each item "
     "there, so the attribute keeps one value per item across calls, and this says which call gave each one."),
    (LINK_ADDED, "Added",
     "Used with a FlowM Link node's attribute: `{attr} of Added is {item}` says the item is new, it came from nothing "
     "among the old items it was matched against."),
    (LINK_DELETED, "Deleted",
     "Used with a FlowM Link node's attribute: `{attr} of {item} is Deleted` says the old item became nothing among the "
     "new items it was matched against."),
    (FLOWM_CODE, "FlowM's code",
     "FlowM's source code (flowm/*.py, web/flow.html, tools/). Every UUID it hardcodes is listed as aReferencedUUID of "
     "this item, so a data steward can find where an item is used."),
]
SLOTS = [   # (component, slot kind, attribute): by id, never by name (names change and needn't be unique)
    (JEV_CHOICE_CALL, SLOT_REQ, INSTRUCTIONS), (JEV_CHOICE_CALL, SLOT_REQ, MODEL),
    (JEV_CHOICE_CALL, SLOT_REQ, INPUT_TEXT), (JEV_CHOICE_CALL, SLOT_REQ, A_CHOICE),
    (JEV_CHOICE_CALL_CHOICE, SLOT_REQ, store.NAME), (JEV_CHOICE_CALL_CHOICE, SLOT_OPT, OPTION_CRITERION),
    (JEV_NOUL_CALL, SLOT_REQ, INSTRUCTIONS), (JEV_NOUL_CALL, SLOT_REQ, TRUE_CRIT), (JEV_NOUL_CALL, SLOT_REQ, FALSE_CRIT),
    (JEV_NOUL_CALL, SLOT_REQ, MODEL), (JEV_NOUL_CALL, SLOT_REQ, INPUT_TEXT),
]
COMPONENTS = [(JEV_CHOICE_CALL, FLOWM_QUESTION)]   # aComponent of x is y
COPIED = [   # Trunky's own terms, copied with Trunky's ids (the intention as Trunky has it, or widened where noted)
    (store.ORDERED_LIST, "OrderedList", "Tags an entity as the head of an ordered sequence, built like a functional-language "
     "linked list. theFirst and theLast point at its end OrderedListItem wrappers; the order is read by starting at theFirst "
     "and following theNext until reaching theLast. Each wrapper's theMember is the actual listed item, so the listed items "
     "themselves carry nothing and can appear in any number of lists."),
    (store.ORDERED_ITEM, "OrderedListItem", "Tags an entity as one position (a wrapper cell) in exactly one OrderedList. It "
     "points at the listed item via theMember and at the following position via theNext."),
    (store.LIST_MEMBER, "theMember", "The item (an entity or a statement handle) that an OrderedListItem wrapper holds in its "
     "position."),
    (store.LIST_FIRST, "theFirst", "The first OrderedListItem wrapper of an OrderedList."),
    (store.LIST_LAST, "theLast", "The last OrderedListItem wrapper of an OrderedList. Lets a reader confirm that following "
     "theNext reached the true end, rather than a gap."),
    (store.LIST_NEXT, "theNext", "The OrderedListItem wrapper that comes immediately after this one in the same OrderedList. "
     "The last wrapper has none."),
    (ENUMERATED, "EnumeratedOptions", "Tags an attribute as having a fixed, closed set of allowed values, enumerated via "
     "anEnumeratedOption -- as opposed to free text. A value not among the listed options should be treated as "
     "invalid/unexpected."),
    (ENUM_OPTION, "anEnumeratedOption", "One allowed value for an attribute tagged aComponent=EnumeratedOptions: a string, "
     "or an item (an option with a name and, optionally, theOptionCriterion of its own). Multi-valued -- one row per "
     "option. (Widened by FlowM from Trunky's, which names strings only.)"),
    ("8a707bcb-7ff7-488f-b7e3-b1679f823c95", "aDesirableSlot", "Declares that entities carrying a given component are "
     "expected to have at least one statement using the given attribute; absence is worth a warning, not an error, and "
     "signals data worth completing."),
    (REFERENCED, "aReferencedUUID", "Declares that a document or piece of code hardcodes the given UUID because that's "
     "the shape best to operate on. Lets a data steward find every place an item is used -- useful for keeping items up "
     "to date, or seeing how an item is used in context."),
    ("838f7a5b-b5c1-4bac-9cee-7d6700b2d757", "theTrueCriterion", "The text passed to Jev as the noul question's "
     "`criteria.true` field, verbatim: what counts as a yes."),
    ("ddbd60f4-d69e-4c9b-8bbb-d93ac984b1c7", "theFalseCriterion", "The text passed to Jev as the noul question's "
     "`criteria.false` field, verbatim: what counts as a no."),
]
RENAMES = [(INPUT_TEXT, "theInputText")]   # (item, new name)
INTENTIONS = [   # (item, widened intention): replaces the current one
    (INPUT_TEXT,
     "What the model read as its input: the attribute whose values were sent (by its UUID), or the StringFormat template "
     "that composed the text (verbatim). The same question asked of different text is a different call, because its "
     "answers are not comparable. (Earlier calls name a part of a paper, e.g. title + abstract or full text.)"),
    (FLOWM_PAIR,
     "An ordered pair of two items, made by a FlowM Join node: theFirst, then theNext. The same two the other "
     "way round are another pair. Virtual until something is said about it, and written then, its definition in the "
     "same batch. Before writing one, look for an existing pair with the same theFirst and theNext."),
    (FIRST, "Placed on a FlowMPair: the pair's first item (any item: a paper, a Sheet's row, a part of something)."),
    (NEXT, "Placed on a FlowMPair: the pair's second item (the one after theFirst)."),
    (FLOWM_QUESTION,
     "Tags a component whose items are questions FlowM asks of items (papers, or anything else). Each such item is a "
     "call, used as an attribute of its answers: `<call> of <item> is <answer>`. A call may list further items that are "
     "attributes too (a JevChoiceCall's choices)."),
    (JEV_NOUL_CALL,
     "Tags an entity as one Jev 'noul' question: the exact question sent to a Jev model, carrying everything needed to "
     "re-ask it. The tagged entity is itself used as an attribute: `<call> of <item> is <probability>` records the noul "
     "probability (0-1 float) Jev returned when this question was asked about that item (a paper, a part of one, a pair). "
     "(Widened by FlowM from Trunky's, which names papers.)"),
    (OPTION_CRITERION,
     "What counts as an option, verbatim: placed on the option's own item (a JevChoiceCallChoice, an enumerated option), "
     "or, in earlier extraction calls, on an aFieldOption statement (by its handle)."),
]
UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")


def code_uuids():
    files = [*config.ROOT.glob("flowm/*.py"), config.ROOT / "web" / "flow.html", *config.ROOT.glob("tools/*.py")]
    return sorted({u for f in files if f.exists() for u in UUID.findall(f.read_text())})


def plan():
    """[(attribute, entity, value, value_type) or 5-tuples], and a description of each part."""
    rows = store.current()
    has = lambda a, e, v=None: any(r["attribute"] == a and r["entity"] == e and (v is None or r["value"] == v) for r in rows)
    cur = lambda a, e: next((r for r in rows if r["attribute"] == a and r["entity"] == e), None)
    out, said = [], []
    libs = sources.load()                         # each library's own terms and slots (VOCAB_NEW, VOCAB_SLOTS)
    lib_new = [t for lib in libs for t in getattr(lib, "VOCAB_NEW", ())]
    lib_slots = [t for lib in libs for t in getattr(lib, "VOCAB_SLOTS", ())]
    lib_new += [t for lib in libs for t in getattr(lib, "COPIED", ())] + lookup.VOCAB + rewrite.VOCAB + rewrite.COPIED + csvsheet.VOCAB   # Trunky's terms a library reuses; look-up slots; rewriting rules
    for i, n, t in NEW + COPIED + lib_new + kinds.VOCAB:
        if not has(store.NAME, i):
            out += [(store.NAME, i, n, "str"), (INTENT, i, t, "str")]; said.append(f"term {n}")
    for c, kind, a in SLOTS + lib_slots + rewrite.SLOTS:
        if not has(kind, c, a):
            out.append((kind, c, a, "uuid")); said.append(f"slot {c[:8]} -> {a[:8]}")
    for row in [r for lib in libs for r in getattr(lib, "VOCAB_ROWS", ())]:   # a library's own statements (fixed handles kept)
        a, e, v = row[-4:-1]
        if not has(a, e, v):
            out.append(row); said.append(f"row {e[:8]} {a[:8]}")
    for x, y in COMPONENTS + lookup.COMPONENTS:
        if not has(store.COMPONENT, x, y):
            out.append((store.COMPONENT, x, y, "uuid")); said.append(f"aComponent {x[:8]} -> {y[:8]}")
    for e, new in RENAMES:
        r = cur(store.NAME, e)
        if r and r["value"] != new:
            h = str(__import__("uuid").uuid4())
            out += [(h, store.NAME, e, new, "str"), (store.REPLACEMENT, r["handle"], h, "uuid")]; said.append(f"rename {r['value']} -> {new}")
    for e, t in INTENTIONS + [x for lib in libs for x in getattr(lib, "INTENTIONS", ())]:
        r = cur(INTENT, e)
        if has(store.NAME, e) and (not r or r["value"] != t):
            h = str(__import__("uuid").uuid4())
            out.append((h, INTENT, e, t, "str"))
            if r:
                out.append((store.REPLACEMENT, r["handle"], h, "uuid"))
            said.append(f"intention of {e[:8]}")
    known = {r["entity"] for r in rows} | {i for i, _, _ in NEW + COPIED + lib_new + kinds.VOCAB} | {m[0] for m in kinds.modules()}
    refs = [u for u in code_uuids() if u in known and not has(REFERENCED, FLOWM_CODE, u)]
    out += [(REFERENCED, FLOWM_CODE, u, "uuid") for u in refs]
    if refs:
        said.append(f"{len(refs)} aReferencedUUID backlinks")
    return out, said


def main():
    out, said = plan()
    k_out, k_said = kinds.plan(store.current())   # the node kinds and the modules' menus: their own set
    print("\n".join(said + k_said) or "nothing to write")
    if "--write" in sys.argv:
        if out:
            store.write(SET, out, "FlowM's vocabulary for the generic refactor (flowm/vocab.py).")
            print(f"wrote {len(out)} statements to {SET}")
        if k_out:
            store.write(kinds.SET, k_out, "FlowM's node kinds (flowm/kinds.py).")
            print(f"wrote {len(k_out)} statements to {kinds.SET}")


if __name__ == "__main__":
    main()

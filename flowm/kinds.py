"""FlowM's node kinds as Trunky statements: what each kind is called, its card code, its help text, which module it
belongs to, and each module's menu, in order. The page keeps only behavior; the server reads these statements and puts them
in the page it serves (window.FLOWM_KINDS).

    `<kind>` aComponent FlowMNodeKind; theFlowMKindKey "noul" (what flows and the code call it); theName "Ask · yes/no"
    (on the card); theMenuLabel "Ask" (in the menus, when it differs); theCardCodePrefix "N" (N1, N2...); theIntention
    (the card's help); theDescription (the menu's one-line help); theFlowMModule <module>
    `<module>` aComponent FlowMModule; theName "Core"; theMenuOrder <an OrderedList of its kinds> (a kind not in it isn't
    offered in the menus: e.g. Jev choice, made by changing an Ask's shape)

The seeds below are what FlowM's vocabulary writer (`python3 -m flowm.vocab --write`) records, in the set
flowm-node-kinds.csv, when a kind isn't in the store yet. Each kind's UUID is fixed (KIND_IDS), so every data folder
has the same kind items; a folder that minted its own before has `aReplacement of <its own> is <the fixed one>`; once recorded, the statements are what count (rename a kind with a new theName and an aReplacement). A
library adds its own kinds as KIND_SEED with its module as KIND_MODULE (flowm/papers.py).
"""
import json, uuid

from . import sources, store

FLOWM_NODE_KIND = "59289fe9-c551-4440-8544-bae067bbf934"   # FlowMNodeKind (component)
FLOWM_MODULE = "ec59987f-d887-4811-a083-af425c7cc738"      # FlowMModule (component)
KIND_KEY = "85eda50a-0283-4752-9b35-fad886dbb3ca"          # theFlowMKindKey
CODE_PREFIX = "31908c56-0a7a-4097-a762-9db277c8a853"       # theCardCodePrefix
MENU_LABEL = "b630d129-3b41-4105-bdfc-c2d379bb6a00"        # theMenuLabel
MODULE = "2499421e-6268-4967-a6ed-e5959f3c3c73"            # theFlowMModule
MENU_ORDER = "e5fc9067-2822-4fde-a754-83701ac8d334"        # theMenuOrder (an OrderedList)
INTENT = "9ca34038-1a65-4ede-88c5-1492ab4bc249"            # theIntention
DESCRIPTION = "05d61805-e171-4bdc-a770-3cf2ed75cf44"       # theDescription

SET = "flowm-node-kinds.csv"                               # the set describing the node kinds (shared by every data folder)
NODE_KIND = "f3f9d8f5-d0db-4b01-bf70-26ebb1457e03"          # theFlowMNodeKind (a FlowMNode -> its FlowMNodeKind)
FLOWM_NODE = "f69b4321-0364-4ae4-b81a-5b6b8fa4d794"         # FlowMNode (component): one node of one project's flow
CORE = "dec66298-eee1-4ce3-9ea5-3d2332e66b97"              # the module "Core"
TRUNKY = "95d3413a-1ae4-4f24-8417-b78df171d23f"            # the module "Trunky"

VOCAB = [
    (FLOWM_NODE_KIND, "FlowMNodeKind", "Tags an entity as one kind of node in FlowM (Ask, Sheet, Filter...). What the kind does is "
     "FlowM's code, found by its theFlowMKindKey; what it is called, its card code and its help are said here."),
    (FLOWM_MODULE, "FlowMModule", "Tags an entity as a group of FlowM node kinds offered together under one heading in the menus "
     "(Core, a library such as the papers library). Its theMenuOrder lists the kinds it offers, in order."),
    (KIND_KEY, "theFlowMKindKey", "The key a FlowMNodeKind has in flows and in FlowM's code (e.g. noul, sheet, tset), verbatim. "
     "The code finds a kind's behavior by it; names can change, this can't."),
    (CODE_PREFIX, "theCardCodePrefix", "The letters a FlowMNodeKind's new cards are numbered after (V for Attribute: V1, V2...)."),
    (MENU_LABEL, "theMenuLabel", "What a FlowMNodeKind is called in the Add a node menus, when that differs from its theName "
     "(Ask, where the card says Ask · yes/no)."),
    (MODULE, "theFlowMModule", "The FlowMModule a FlowMNodeKind belongs to: the menu heading it is offered under."),
    (NODE_KIND, "theFlowMNodeKind", "The FlowMNodeKind a FlowMNode (one node of one project's flow) is, by the kind's fixed UUID. "
     "Written when the flow is saved; a node whose kind changes (an Ask changed to a choice) gets a new statement and an "
     "aReplacement of the old one."),
    (MENU_ORDER, "theMenuOrder", "An OrderedList of the FlowMNodeKinds a FlowMModule offers in the menus, in the order shown. A kind "
     "left out is not offered there (it is made another way, e.g. by changing an Ask's shape)."),
]

# (key, theName, theMenuLabel if different, theCardCodePrefix, theIntention, theDescription)
CORE_SEED = [
    ["noul", "Ask · yes/no", "Ask", "N", "A model answers a yes/no question about each item that reaches it, reading one of the item's texts or a text wired in. Its answer, with P(yes), sends the item on the yes or no port. Calls a model.", "A model answers about each item: yes/no, a choice, or an extraction (pick on the card)"],
    ["choice", "Ask · choice", "Jev choice", "N", "A model picks one of the options worded on the card for each item that reaches it, reading one of the item's texts or a text wired in. Each option is a port; value carries the item whatever it picked. Calls a model.", ""],
    ["extract", "Ask · extraction", "Extraction", "N", "A model lists, for each item that reaches it, every thing the question asks for, with the fields worded on the card, read from one of the item's texts or a text wired in. Each thing listed is a new item, a part of the item it was found in. Calls a model.", ""],
    ["join", "Set · or", "Or", "R", "Passes when any arrow into it fires. No call.", "Passes when any arrow into it fires"],
    ["and", "Set · and", "Set", "A", "Passes only when every arrow into it fires. No call.", "The items in every input (and) or in any input (or): pick on the card"],
    ["concat", "StringFormat", "", "C", "Makes a text for each item that reaches it. With no template: each input one after another, under its code and title. With a template, its slots filled in for each item: {N3} (what N3's wire carries), {title}, {theAbstract} or any attribute the item has, {first.title} and {next.abstract} for a pair, {whole.theName} for what a part belongs to. A question wired from it reads that text, once per item. No call.", "A text for each item: the answers wired in one after another, or a template ({N3}, {title}, {first.title}…)"],
    ["sketch", "Note", "", "S", "A placeholder for a step not built yet. No call: it passes whatever reaches it.", "A placeholder: title and free notes, no call"],
    ["manual", "Manual", "", "M", "A question for a person: each item that reaches it waits in its queue until someone answers it (yes/no, a choice, text or an upload). The answers are statements, read like a model's.", "A question for you: each item that reaches it waits in its queue for your answer or upload"],
    ["sheet", "Sheet", "", "W", "A small spreadsheet: the items that reach it are rows, and rows added on the card are new items of a component the Sheet mints. Each column is an attribute and each cell a statement; each column is a port carrying that cell.", "A little spreadsheet: the items that reach it are rows; add columns of free text. Each column is a port carrying that cell"],
    ["map", "Recode", "", "T", "Turns each value coming in into another. A row matches the port an arrow arrives from (yes → no), or a value a wire carries for each item (an Attribute's, a Sheet column's: CS 415-01 → in person; + Row per value adds a row for each value not mapped yet); the item leaves on the port its row maps to. A value with no row stops here. No call.", "Turns each value coming in into another, e.g. yes → no and no → yes"],
    ["rank", "Calculate", "", "K", "Scores everything that reaches it (each item, or each part when a wired question is asked per item) with a formula over the values wired in, by code, and sorts them: N3 is what N3's wires carry (a yes/no's P(yes), a choice's wired options added up, else the answer as a number); N5.synchronous is one option's probability. Use + − × ÷, parentheses, min(), max(), log(), abs(). With no formula: the product of the wired yes/no and choice values. Uses the stored answers of every item, whatever the gates say. No call; ▶ Run asks the questions it needs on all of them.", "Scores and orders what reaches it by a formula over the values wired in"],
    ["attr", "Attribute", "", "V", "Passes the items wired in on, each with one attribute's values, read from the store: anything recorded about them, a path one step through an item-valued attribute (aCoPresenceMeasure N17.1 → theAnswerText), or, on parts, the whole each came from (whole by N17). It only reads: it never asks a question. An item-valued attribute can go into Follow. Wire its text into a Manual node, a concatenation or a question. With nothing wired in, everything passes. No call.", "One attribute of each item from the store (e.g. its abstract), passed on as text"],
    ["cluster", "Cluster", "", "X", "Sorts every item that reaches it into cells by the answers of the nodes wired in. Pick which is rows, columns and facets; ↑ moves one up the nesting. Tap a count to list its items. No call.", "A table: items sorted into cells by the answers wired in, as rows, columns and facets"],
    ["match", "Link", "", "H", "Links an extraction's old results to its current items, one item they're about at a time (or any two sets of items): drag from an old item's dot to the current item it became (one old item can become several, several can become one), or to Deleted; drag from Added to a current item that's new. Every item should be accounted for. Its items port carries the current items; a Manual board wired from it shows an old item's answer on the item it became.", "Link items to the items they became: an extraction's old results to its current ones, or any two sets; which became which, and what was added or deleted"],
    ["pairs", "Join · pairs", "", "D", "The older form of Join (every pair of the items reaching it). Not offered in the menus: a flow that has one opens it as a Join.", ""],
    ["fill", "StringFormat · pairs", "", "F", "The older form of a StringFormat over pairs (a template filled in for each pair). Not offered in the menus: a flow that has one opens it as a StringFormat.", ""],
    ["embed", "Embed", "", "E", "Turns each text reaching it into a vector (an embedding) and compares every two by cosine similarity: near 1, they say much the same thing. Reads what's wired in (an Attribute or Concatenate node's text, each answer of an extraction, each pair of a Fill); with nothing wired in, each item's own text (what an Ask reads by default). Vectors are kept, so a text is embedded once per model.", "A vector for each text reaching it (e.g. each abstract), and the cosine similarity of every pair"],
    ["dendro", "Dendrogram", "", "G", "Hierarchical clustering of what an Embed node compared (wire its similarity port in): similar texts join low in the tree, and how far right two branches join shows how different they are. Wire in one more value (e.g. a Manual board's answer) to color each leaf's text by it. No call: changing the linkage redraws it at once.", "A tree of what an Embed node compared: hierarchical clustering, with a choice of linkage"],
    ["plot", "Plot", "", "Y", "Plots the items reaching it. Every value wired in (citations, a date, an answer, a Sheet column…) is a variable: pick which goes on x, y and color. Numbers, dates and categories each get their own kind of axis. No call.", "A scatter or line plot of values wired in: pick what goes on x, y and color"],
    ["route", "Route point", "", "J", "A point on a wire to bend it around: it carries whatever its one wire in carries and changes nothing.", "A point to bend a wire around: it carries whatever its one wire in carries. Right-click a wire to put one there"],
    ["limit", "Limit", "", "I", "Passes only the first N of what reaches it (items, or an extraction's answers). With an order wired in (pick it above), it sorts by that value (numbers as numbers, anything else as text); without one, a seeded shuffle: the same seed always keeps the same ones.", "Passes only the first N items: by a value wired in, or a seeded shuffle"],
    ["filter", "Filter", "", "U", "Tests each item's value on a wire coming in (an attribute, a library node's value, a Sheet column, an extraction's answer): pass goes on where the test holds, fail where it doesn't. An item has only its own values: one the tested wire doesn't carry has none. Fed a Sheet's own rows, it tests a column of each row and passes the rows on. An item with several values (e.g. an attribute with two) passes if any of them does (\"is none of\" and \"is not\": if none does). Numbers compare as numbers. No call.", "Passes or fails each item by a value wired in: an attribute is one of…, a number is at least…"],
    ["follow", "Follow", "", "FW", "Passes on the items that the items wired in point to, each once: along an item-valued attribute (an Attribute node wired in; \"whole by N17\" goes from an extraction's answers up to what they're about), or along a Sheet's reference column picked here. No call.", "Rows of a Sheet → the rows one of their reference columns points at"],
    ["reverse", "Reverse", "", "RV", "Points back along an item-valued attribute of the items wired in: pick the attribute (an enrollment's person, say) and name the new one (theActiveEnrollment); once each item it reaches is reached by just one, Write puts `<new attribute> of <that item> is <the one that reached it>` in the store. Write again after the input changes: it changes only what differs (new, replaced, removed). Passes on the items reached. No call.", "A new attribute pointing back along an item-valued one, written to the store"],
    ["set", "Set · minus", "Set (rows)", "ST", "Two sets: from minus take away (what's in the first and not the second), in both, or in either. Items, their parts, a Sheet's rows or a component's items: whatever comes into the first input, it passes on; a part goes with its whole (take a whole away and its parts go too). Wire each set into its own input at the top. No call.", "Two sets of rows: minus, in both, in either"],
    ["rjoin", "Join", "", "JN", "Pairs items: every pair of what comes in (nothing on the right: the left with itself; ordered, so (A, B) and (B, A) are two), or only the pairs whose picked attributes agree. Each pair is an item, virtual until something is said about it. Formerly also: Pairs every left item with every right item whose picked attributes agree (two item-valued attributes agree when they point at the same item; text, ignoring case). Wire a Sheet's rows into each side; a Sheet wired from its pairs port gets a row per pair. No call.", "Pairs of items: every pair of one set, or of two sets, or only those whose attributes agree"],
    ["csv", "CSV sheet", "", "CV", "An uploaded table: each row becomes an item of the component named here, each cell a statement about it. Tick the key (the columns that tell one row from another; uploading again finds a row by them), the columns its name is made of, and, for a column of another system's ids, which items they are ids of (an ExternalIDRule turns each into that item). Write saves what differs from the store, so the same file again writes nothing. The file stays in this project. Each column is a port. No call.", "An uploaded CSV file: rows become items, cells statements"],
    ["items", "Items by component", "", "IC", "Every item of one component (what aComponent says an item is) in this project's statements: e.g. every pair, every coded measure. Each attribute they have is a column port. No call.", "Every item of one component in the store: pairs, coded measures…"],
    ["item", "Single item", "", "SI", "One item from the store, found by name or pasted as a UUID. Each attribute it has is a column port. No call.", "One item from the store, by name or UUID"],
]
CORE_MENU = ["noul", "concat", "and", "sketch", "items", "item", "manual", "sheet", "csv", "map", "rank", "attr", "match", "cluster", "embed", "dendro", "plot", "route", "limit", "filter", "follow", "reverse", "set", "rjoin"]
TRUNKY_SEED = [
    ["tset", "Trunky set", "", "TS", "Reads one Trunky set, read only: every current statement as a row (statement, attribute, entity, value), each item as {abcd:its name}. Statements, Attribute, Entity and Value send its statements on (the last three each carrying that part, for a Filter or Recode); All items sends every item they mention. Which folders it can read is said in Trunky: aReadableStorageDirectory of this FlowM.", "One Trunky set, read only: its statements as rows, sent on as statements, their attributes, entities or values, or every item they mention"],
]
KIND_IDS = {   # each kind's fixed UUID: the same in every data folder, so rules and other sets can name a kind
    "noul": "a9db3d5a-7967-417c-9f65-609ed1df4305", "choice": "d53c6e18-6721-490b-9c03-dbc890aab36d",
    "extract": "358bdc98-ce01-4b3a-976e-735b5f473018", "join": "b2565005-e999-4fb3-b930-92e052847099",
    "and": "854bb029-0ad4-456b-a895-8397bd1c315e", "concat": "5090cb67-d7de-4ee7-9b16-3ed97e009508",
    "sketch": "e532dd1b-191d-407a-b27d-7b957448511b", "manual": "8dbc490d-b6ae-4d80-b035-21630e599dfb",
    "sheet": "3a26d068-426c-4f83-abf3-722fe88c7cda", "map": "c009e390-e760-482d-8283-2999ad87a3d1",
    "rank": "4705ae8e-ef88-4473-9000-37b3d3ca9b51", "attr": "65483b49-b854-4895-876d-95df601baa41",
    "cluster": "471a7a49-049b-45ac-8896-3ab47c400867", "match": "b1c135a9-5ac1-4d88-a81b-6050bddda0c2",
    "pairs": "375c4f1c-aa13-408a-9f2a-1985926615a7", "fill": "e7c190b7-a8da-41b3-be60-536faf72e911",
    "embed": "9c153aef-f9d8-489f-9520-af89c2b6bd7c", "dendro": "3ca6df53-c39d-4531-8bf6-8bd5a9df40c6",
    "plot": "cd476601-3938-4cfe-8cce-6fe2cf540c73", "route": "ce4c4f99-1da1-45fc-813b-0f0188db1847",
    "limit": "1b5f7c86-23ff-49a1-b918-5b2a4d4dc53a", "filter": "fe51190a-80c4-465c-854c-1459b34c39b4",
    "follow": "089eec3b-29b0-453f-894b-3894e80961ac", "reverse": "749f9127-1948-4461-a565-f8076520aea0",
    "set": "62b9ade6-a228-40d8-a32d-35ad03bc98b8", "rjoin": "4b74944d-3c7f-4c00-980d-042d5691e250",
    "csv": "4ab07c0c-cbf0-4ec8-a817-9b50b0d85c5d", "items": "8035125d-57bb-45a7-90fd-3a3f25a16dc3",
    "item": "61079ed2-927b-4892-add7-e05a94307511", "tset": "f71e51f5-efa3-4201-8cf7-47c51145d2e6",
}
MODULES = [(CORE, "Core", CORE_SEED, CORE_MENU), (TRUNKY, "Trunky", TRUNKY_SEED, [r[0] for r in TRUNKY_SEED])]


def kind_ids():
    """{kind key: its fixed UUID}: the core's and each library's (KIND_IDS)."""
    out = dict(KIND_IDS)
    for lib in sources.load():
        out.update(getattr(lib, "KIND_IDS", {}))
    return out


def modules():
    """[(module id, name, seed rows, menu keys)]: Core, Trunky, then each library's (KIND_MODULE, KIND_SEED, KIND_MENU)."""
    out = list(MODULES)
    for lib in sources.load():
        if hasattr(lib, "KIND_SEED"):
            mid, name = lib.KIND_MODULE
            out.append((mid, name, lib.KIND_SEED, getattr(lib, "KIND_MENU", [r[0] for r in lib.KIND_SEED])))
    return out


def _index(rows):
    about = {}
    for r in rows:
        about.setdefault(r["entity"], []).append(r)
    one = lambda e, a: next((r["value"] for r in about.get(e, ()) if r["attribute"] == a), None)
    replaced = {r["entity"] for r in rows if r["attribute"] == store.REPLACEMENT}   # a data folder's own kind items, replaced by the fixed ones
    kinds = {r["entity"] for r in rows if r["attribute"] == store.COMPONENT and r["value"] == FLOWM_NODE_KIND} - replaced
    by_key = {one(k, KIND_KEY): k for k in kinds if one(k, KIND_KEY)}
    return about, one, by_key


def plan(rows):
    """Statements recording what isn't recorded yet: the modules, each seeded kind (found by its key), and a module's menu
    order (written when it has none; a new kind is added to the end of an existing one)."""
    about, one, by_key = _index(rows)
    out, said, fixed = [], [], kind_ids()
    for mid, name, seed, menu in modules():
        if not one(mid, store.NAME):
            out += [(store.COMPONENT, mid, FLOWM_MODULE, "uuid"), (store.NAME, mid, name, "str")]; said.append(f"module {name}")
        new = []
        for key, nm, label, code, note, help_ in seed:
            if key in by_key:
                continue
            k = by_key[key] = fixed[key]; new.append(key)        # KeyError: a new kind needs its UUID in KIND_IDS
            out += [(store.COMPONENT, k, FLOWM_NODE_KIND, "uuid"), (KIND_KEY, k, key, "str"), (store.NAME, k, nm, "str"), (MODULE, k, mid, "uuid")]
            out += [(a, k, v, "str") for a, v in ((MENU_LABEL, label), (CODE_PREFIX, code), (INTENT, note), (DESCRIPTION, help_)) if v]
            said.append(f"kind {key}")
        have = store.list_members(MENU_ORDER, mid, about)
        if have is None:
            out += store.ordered_list(MENU_ORDER, mid, [by_key[k] for k in menu if k in by_key]); said.append(f"menu of {name}")
        elif [k for k in new if k in menu]:
            old = next(r for r in about[mid] if r["attribute"] == MENU_ORDER)
            lst = store.ordered_list(MENU_ORDER, mid, have + [by_key[k] for k in new if k in menu])
            h = str(uuid.uuid4()); out += [(h, *lst[0]), (store.REPLACEMENT, old["handle"], h, "uuid")] + lst[1:]
            said.append(f"menu of {name}, with {len(new)} new")
    return out, said


def read(rows=None):
    """{kinds: {key: {name, menu, code, note, help, module}}, modules: [{name, kinds: [keys in menu order]}]} from the
    statements; a seeded kind not recorded yet is read from its seed, so a new data folder works before the vocabulary is."""
    rows = store.current() if rows is None else rows
    about, one, by_key = _index(rows)
    key_of = {v: k for k, v in by_key.items()}
    kinds, mods = {}, []
    for mid, name, seed, menu in modules():
        for key, nm, label, code, note, help_ in seed:
            k = by_key.get(key)
            kinds[key] = {"name": nm, "menu": label or nm, "code": code, "note": note, "help": help_, "module": name} if not k else {
                "name": one(k, store.NAME) or key, "menu": one(k, MENU_LABEL) or one(k, store.NAME) or key, "code": one(k, CODE_PREFIX) or "",
                "note": one(k, INTENT) or "", "help": one(k, DESCRIPTION) or "", "module": one(one(k, MODULE), store.NAME) or name}
        order = store.list_members(MENU_ORDER, mid, about)
        mods.append({"name": one(mid, store.NAME) or name, "kinds": [key_of[x] for x in order if x in key_of] if order is not None else list(menu)})
    return {"kinds": kinds, "modules": mods}


_seen_nodes = {}   # project -> the (node id, kind) pairs last made sure of, so a save that changes neither writes nothing


def ensure_nodes(project, flow):
    """Every node of a project's flow is a FlowMNode item (theFlowMNodeID "<project>/<node id>") with theFlowMNodeKind.
    Items made earlier (by a call, a defined term, a CSV) are kept; a missing one is minted; a changed kind is replaced.
    Run after each save of the flow. Returns how many statements were written."""
    nodes = (flow or {}).get("nodes") or []
    if isinstance(nodes, str):
        nodes = json.loads(nodes)
    fixed = kind_ids()
    want = {(n["id"], fixed[n["kind"]]) for n in nodes if isinstance(n, dict) and n.get("id") and n.get("kind") in fixed}
    if _seen_nodes.get(project) == want:
        return 0
    rows = store.current()
    item = {r["value"]: r["entity"] for r in rows if r["attribute"] == store.FLOWM_NODE_ID and r["value"].startswith(project + "/")}
    has = {r["entity"]: r for r in rows if r["attribute"] == NODE_KIND}
    st = []
    for nid, kid in sorted(want):
        key = f"{project}/{nid}"
        node = item.get(key)
        if not node:
            node = str(uuid.uuid4())
            st += [(store.COMPONENT, node, FLOWM_NODE, "uuid"), (store.FLOWM_NODE_ID, node, key, "str")]
        old = has.get(node)
        if not old:
            st.append((NODE_KIND, node, kid, "uuid"))
        elif old["value"] != kid:
            h = str(uuid.uuid4())
            st += [(h, NODE_KIND, node, kid, "uuid"), (store.REPLACEMENT, old["handle"], h, "uuid")]
    if st:
        store.write(store.project(project)["set"], st, "FlowM: the flow's nodes as items, each with its kind.")
    _seen_nodes[project] = want
    return len(st)

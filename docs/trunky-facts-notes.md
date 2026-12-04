# Trunky facts: running notes

Branch `trunky-facts`. Goal: every fact FlowM keeps is Trunky data; the flow's layout need not be (yet).
Mark's tentative decisions, newest last. "Trunky" means the data format unless the program is meant.

## 2026-12-01

Method: walk an existing flow (ismar-2026) depth-first, pre-order, and type each node and edge as it comes, rather
than writing a mapping from nothing.

First node and edge: P1 (Papers, kind `source`) → M1 (Manual yes/no "Smallset") on port `papers`.
How P1 gets its 216 papers today: `project.json` names review item 7b0624fe…; the papers are that item's
`anInclusion` values (216 statements in sets/ismar-2026.csv, provenance "Imported from Trunky (ismar-ids.txt)").
Item 7b06 has no component and no other statements; the title "ISMAR 2026" is only in project.json.

Tentative:

1. **Nodes are composite nodes.** A node can contain smaller nodes.
2. **Papers is a composite**: inside it, the review item is "nodecoded" (hard-coded in the within-composite view),
   feeding a sub-node whose nodecoded attribute is `anInclusion`; the Papers box's output is the values of that
   SAEV query.
3. **Output typing**, tentatively one of:
   a. a set of items,
   b. a set of Papers,
   c. PaperReview Inclusions.

Primitives under consideration:
- **Item**: outputs one item (by UUID).
- **Query**: four inputs and four outputs, in SAEV order (statement, attribute, entity, value). Mark: "that's just a
  query grammar", sensible but not insightful.
- Also floated: UI elements (**Textbox**, **Chooser**) and **Write** as basic nodes.

Edge ontology (from Mark, before the walk): at the first level an edge carries a set of items plus its derivation,
so "paper + attribute" and "set of papers" are both of that kind.

4. **A type can be desired, not guaranteed.** E.g. the Papers output is "desired to be ResearchPaper"; items that
   don't match get some UI mapping. **Needs confirmation:** that the check itself can be built from the primitives
   (Item, Query, …). Checked data: all 216 included items have aComponent ResearchPaper.
5. What matters about types will be decided by walking the flow, not up front.

6. **M1 (Manual yes/no "Smallset") is a new, probably anonymous, attribute** {91a7}:
   - theFlowMTitle of 91a7 is "Smallset"; theFlowMName of 91a7 is "M1"
   - aFlowMOption of 91a7 is 6618 (theName "yes"); aFlowMOption of 91a7 is 105e (theName "no")
   - {91a7} of somePaper is 6618
   Vocabulary check: theFlowMTitle, theFlowMName, aFlowMOption don't exist yet. **Mark must map these existing names
   before conversion:** theFlowMNodeID, FlowMNode, aFieldOption (also present: FlowMExtraction, FlowMQuestion,
   FlowMPair, anOptionalSlot, theOptionCriterion).
7. **The migration should abstract away "edge grain"**: what a wire's unit is gets inferred from the graph, not from
   the page's hard-coded edgeGrain/unitOf rules.

M1 shows no abstract: the queue row is P#, short id, title, PDF and paper links, the question, and one "why" line per
wire in ("P1 Papers → papers"). The board's card text skips Papers wires entirely. A Manual node shows a value only if
one is wired in.

### What goes into Manual nodes today (all projects, 2026-12-01)

| Input, as a path | Nodes |
|---|---|
| Paper | ismar M1, M9 (P1); M6 ← M1.yes; M8 ← M6.yes; three-body/triads F1 ← R1 pass (+ K1 order) |
| Paper > theAbstract | cory M1, M2; ismar M2, M5; three-body M4; triads M4; mobility-abstract M2 |
| Paper > theVenue | mobility-abstract M1 |
| Paper > a concatenation | ismar M3 (C2: Sheet W1 column + V2), M4 (C9: W1 column, plus V3 theAbstract); three-body/triads M1 (C2: N7 + N8 answers), M2 (C3 "All measures": N17 answers) |
| Paper, gated by an extraction's category | three-body/triads M3 ← N13 (anOutputDevice) category "other" |
| Paper > HumanSubjectsDataSource > theTiming | ismar M7 ← V4 ← N16 each answer (unit: the item) |
| Paper > extracted item (no target set) | triads M5 ← N19 each answer (related-work citations) |

No MotionMeasure input exists in these flows; ismar M7 (HumanSubjectsDataSource items) is the item-grain case.

ismar M7, checked: its answers are about the HumanSubjectsDataSource item, not theTiming. manual/answers stores them
as {paper id: {items: {item id: {value, at, by, via, label}}}}, and the item ids are HumanSubjectsDataSource items
(e.g. 21e9af52 "Demographics", aComponent HumanSubjectsDataSource). theTiming (via V4) is only the text shown on the
card. Each answer also keeps a "label" snapshot, which isn't theTiming either: for 21e9af52 it's theAnswerText, for
e6b99dc0 it's theName.

8. **Manual nodes apply to sourced items** (the items on the wire), at least M7. Feels right.
9. **No "get me all X related to Y" node is needed so far**: a multi-answer extraction already does that. So an
   **Attribute node is an "attribute hint"** (what to show or read for each item), not "run this query and return the
   values". This supports **sets of UUIDs (or something representing them)** as the way to talk about what's on a wire.
10. **Smart default for shown content** (worth noting): a Manual node shows theName by default, or, if the item's
    component says so, another attribute, e.g. `theFlowMManualNodeDefaultContent of ResearchPaper is theAbstract`.
    (theFlowMManualNodeDefaultContent doesn't exist yet.)

### How a Concatenate node's text is formed today (checked 2026-12-01)

Runner `text_for` (flowm/runner.py:461–502). Per paper (Group by offers only "paper"), one part per incoming wire
whose source reached that paper, joined by blank lines:
- an extraction or question: `<code> <title or question>:\n<its answer>`;
- a Sheet column: `<code> <column name>:\n<the cell>`;
- an extraction's old-results port: `<code> <title> (earlier answers):\n- …`;
- an Attribute node: its values for the paper.
The parts are ordered by the **source nodes' positions on the canvas** (y, then x; runner.py:258), so layout, which
isn't Trunky data, decides the order of the text.
Example, ismar C2 → M3: W1 (Sheet) column "Technical Novelty" + V2 theAbstract, where V2 is itself wired from that
same column port, so it fires only for papers whose cell is filled. The joined text is built at run time and not
stored; M3's answers are keyed by paper.

### Concatenate → Manual specifically (ismar C2 → M3; checked 2026-12-01)

Connection: one wire, C2's `text` port → M3. Concatenate is a gate that fires when any wire into it fires, so a paper
reaches M3 once C2 is reached; the unit is the paper and M3's 9 answers are keyed by paper
(`{value, at, by, via: "board"}`). Nothing records which text was on the card when an answer was given.
What M3 shows: the page builds the text itself (`concatText`, web/flow.html), not the runner. One part per wire into
C2, sorted by the source nodes' canvas position (y, then x), each headed `<code> <title>:`:

    W1 Technical Novelty:
    <that paper's cell>

    V2 theAbstract:
    <the abstract>

(W1 at y 2434 comes before V2 at y 3294.) The board card shows the whole text (`cardInput`); the queue row shows its
first line and up to four more (`whyHtml`).
Inconsistency: M4 has C9 *and* V3 wired straight in. `cardInput` stacks those in the order the edges are stored in
the file (C9, then V3), not by position, while inside a concatenation the order is by position.

### Typing notation (draft, 2026-12-01)

- `Set[T]`: a set of item ids whose desired component is T (`Set[Item]` when untyped). The type is desired, not
  guaranteed (decision 4).
- `A × B`: a labeled cross product; each element is a tuple with named slots, e.g. `(first: A, next: B)`.
- `T ↦ Str`: one string for each item of a `Set[T]`, keyed by the item (the item set travels with it).
  `T ↦ [V]`: zero or more values per item.
- `Str`: a single string, the same for every item (a constant, e.g. a template or a query).
- `f : inputs → outputs`; a node with several output ports lists them as `{port: type, …}`.

**Attribute vs `T ↦ V` (Mark's question, 2026-12-01): two different things.**
- A Trunky attribute A is stored and global: a relation, the set of (entity, value) pairs over every entity, with any
  number of values each. It's extensional: it is its statements.
- `T ↦ V` is a function on one particular item set, from wherever it comes: A restricted to T, a path
  (`theAbstract ∘ theFirst`, Fill's `{first.theAbstract}`), or something computed (Concatenate, Fill, Map). It's
  intensional: it can be a recipe with no statements behind it.
- Every attribute gives a `T ↦ [V]` by restriction; not every `T ↦ V` is an attribute. Going the other way means
  materializing: minting an attribute and writing `a' of t is f(t)`, which is what an Extraction's call does with
  model answers.
- **Read positions can take any `T ↦ V`; write positions need an attribute.** You can read a concatenation, but you
  can't write into one. Writing "through" a path or a computed mapping is the database view-update problem: it's
  ambiguous which statements should change.
- Possible notation: `Attr[T, V]` for a stored, writable attribute, a subtype of `T ↦ [V]`. Extraction would then be
  `Set[T], T ↦ Str (read), Attr[T, Str] (write), Str (prompt) → …`.

**Does every `T ↦ V` input come with a `Set[T]` input? (Mark's question, 2026-12-01.)** Not in the passes so far:
- With one: Cluster, Extraction (read), Manual (display).
- Without one: Concatenate (my guess), Embed, Sheet's wired columns. Today the runner's Concatenate joins whatever
  reached it (any wire fires), so its items are the union of its inputs' domains.
- In today's flows, one wire carries both: V1 → M2 decides which papers reach M2 *and* what M2 shows.
Consistent reading: a derived `T ↦ V` already includes its item set, its domain `dom(f) : Set[T]` (a set of items
with a value-derivation attached, matching "set of items plus derivation"). A separate `Set[T]` is needed only when
the items should differ from the domain: Cluster counting items with no value; Manual, where display is optional;
and every **`Attr[T, V]`**, which is global (all entities that have the attribute), so writing to one needs a `Set[T]`
saying which items.

**Mark's proposal: nodes take `Set[T]`; the user picks the `T ↦ V` options inside the node once T is known.**
Works for stored attributes and paths, found from the data (today's Attribute node already lists what the items
have; Fill's template and Cluster's dimensions are the same idea), and more `T ↦ V` become pickable as facts move
into Trunky (an extraction's call, M1's {91a7}, item fields). The Attribute node then mostly becomes an in-node
choice. Limits:
1. Virtual functions (Concatenate, Fill text, Map) have no statements: they need a wire or materializing.
2. **Run order**: the runner's `settled`/`reach` follow wires. A picked attribute that another node produces hides
   that dependency; either dependencies are worked out from picks, or a pick implies a hidden edge.
3. **Not-yet-written attributes** (a call that hasn't run, an unanswered Manual node) don't show up in a list built
   from the data, unless the producing node declares its attribute up front (a node-coded or spec'd `Attr`).
4. An extraction has several calls (aCall, theCurrentCall, theLastRunCall): "N16's answer" needs a rule for which.
2 and 3 both point to producing nodes declaring the attribute they fill.

### Which items a node works on today (runner `reach`, runner.py:405)
| Rule | Node kinds |
|---|---|
| Union of what's wired in | Or, Concatenate, Map, Rank, Match, Pairs, Fill |
| Intersection across source nodes (any wire from one node, every node) | default: Sheet, Manual, questions, Full text |
| Everything | any node with no wires in (also Attribute, Citations, Embed, Sketch when unwired) |

Mark's first pass, written in it. **Only Papers, Pairs and Fill are Mark's (formalized); the Concatenate, Manual and
Attribute rows are my guesses, not yet his.** Type checking like the list below is wanted, but **at the end of
everything**, once all nodes have a first pass.

| Node | Type |
|---|---|
| Papers | `() → Set[ResearchPaper]`, built as Item(7b06) → Query(_, anInclusion, 7b06, ?v) → ?v |
| Pairs | `Set[A], Set[B] → Set[A × B]` (the full crossing; today's node is the special case A = B, one input, no self-pairs) |
| Fill | `Str, Set[T] → T ↦ Str`, where the template Str holds slots, each a path into T then an attribute (`{first.theAbstract}` = slot `first`, then theAbstract) |
| Concatenate | `(T ↦ Str)ⁿ → T ↦ Str` (n inputs joined; looks like Fill with a fixed template) |
| Manual (M1) | `Set[T] → {option o: Set[T] for each o}`, writing `{91a7} of t is o`; shown content `T ↦ Str`, optional |
| Attribute | `Set[T], attribute → T ↦ [V]` (an attribute hint, not a query: decision 9) |

More first passes from Mark:

| Node | Type |
|---|---|
| Cluster | in: `Set[T]` and an "attribute set"; out: none. Refined: `Set[T], (T ↦ [V])ⁿ → ()` (Mark proposed `Set[T], Set[T ↦ V]` or `(T ↦ Str)ⁿ`; ⁿ because dimensions are ordered and have roles, V because M1's value is an option item; roles live in settings). **Mark: only attributes with one value per entity**,
so `Set[T], (T ↦ V)ⁿ → ()`. **Ordering**: could live in the Cluster node or not, so it should accept its dimensions
already ordered, in case something upstream orders them. |
| Extraction (single answer) | in: `Set[T]`, `T ↦ Str` (the input attribute: what's read), `T ↦ Str` (the output attribute: what's filled), `Str` (the prompt); out: whatever is convenient, probably `Set[T]`, maybe `Set[T]` with the preferred attribute. Mark: "the complexity is definitely greater than that" (see the pointer chain below). Note: here the output attribute is an *input*; today the node mints its call (= that attribute) itself. |
| Extraction (multi-answer) | deferred: like single extraction, except a Component needs minting. "Messy messy" (targets named like attributes, a missing target, mixed field names; option ports carry papers, not items) |
| Jev yes/no, Jev choice | specific cases of extraction |
| Manual | in: `Set[T]`, the output spec `Attr[T, V]`, optional `T ↦ Str` (display); out: mostly writing. Categories can be created when the user works with it, so the node writes, but those aren't truly inputs. (Its option ports, M1 yes → V1/M6, would be the E-column query on that Attr.) |
| Full text | in: `Set[T]`; the attribute (theFullText) node-coded; UI for uploading PDFs, then processing. Checked: there is no theFullText attribute today. Upload writes `thePDFLocation of paper is "pdfs/<file>"` (a statement); the text is a file, data/fulltext/<first 8 of id>.txt, found by filename, with no statement. Ports `got` / `cannot`. |
| And / Or | Mark: `(Set[T], Set[T])` or `(U → Bool, U → Bool)`? Not a per-item map like most nodes, which is OK since the wire is still a set. Unless the inputs are known to share a type, the result is `Set[T1 ∪ T2]`. Written as sets: Or `Set[T1], Set[T2] → Set[T1 ∪ T2]` (union); And `Set[T1], Set[T2] → Set[T1 ∩ T2]` (intersection). The predicate view is the same thing (a set is its yes/no function) but needs a shared universe U. Check case: today And/Or work on papers, and option ports carry papers, so And(papers, an item port) works; with grain inferred from derivations, And of a Set[Paper] and a Set[HumanSubjectsDataSource] would be empty unless something is both. Mark: "enough to be confident in wire types". |
| Attribute | deferred: Mark calls it the most ambiguous one |
| Match | deferred: "deliciously complex", adds a layer of fun; Mark is sure it can be articulated |

On Cluster's "attribute set" (no notation for it yet). Two readings, from the notation and the data:
- **As attribute items**: attributes are items (named by theName), so `Set[Attribute]`, or rather an ordered list
  with a role each: `[(Attribute, row|col|facet)]`. Under decision 6, a wired Manual node (M1, M2) *is* an attribute
  ({91a7}), so this fits them. A Map (T1) isn't modeled as an attribute yet.
- **As values**: each dimension is `T ↦ [V]` (the page's `dimValue(node, paper)`), so Cluster is
  `Set[T], [(T ↦ [V], role)]ⁿ → ()`.
The first reading means a wire can carry an attribute itself, not a set of items or strings: a new kind of edge.
Today: X1's wires come from M1, M2 and T1's `value` ports; no wire carries the `Set[T]`, which is implicitly every
paper in the project; roles and nesting order are in the node's settings.

Checked against how they connect:
1. **Fill's output has to be keyed strings, not bare strings.** N17's answers are recorded per pair; with a bare
   `Set[Str]` the answer has nothing to attach to. Hence `T ↦ Str`.
2. **The cross product needs named slots.** Fill's template says `{first.…}` / `{next.…}`. Today a pair is a reified
   item (FlowMPair with theFirst, theNext), so "first" is really the attribute theFirst. Open: is `A × B` a tuple
   type, or a set of reified pair items, `Set[FlowMPair]`, whose slots are attributes?
3. **Self-pairs**: the full crossing `Set[A] × Set[A]` includes (p, p); today's Pairs drops them. Dropping them
   would be a filter after the crossing.
4. **Zero or many values**: an attribute can have none or several values (anAuthor), so a slot reads `T ↦ [V]`
   while Fill needs one string. Today Fill writes "none" when there is no value.
5. **Template slots use FlowM aliases**: `{first.title}` and `{first.abstract}` are not attribute names (theName,
   theAbstract).
6. **Concatenate's inputs are ordered by canvas position**, so `(T ↦ Str)ⁿ` is an ordered list whose order today
   comes from layout.

### The parts already in Trunky: one pattern (2026-12-01)

Mark: Extraction is the most Trunky-native already; "it's the extra stuff that's probably the parts that need
Trunkifying."

Everything already stored as statements has the same shape: **the node owns an attribute `a`, writes
`a of t is v` for each input item t, and its output ports are the two columns of one SAEV query
`(_, a, t ∈ input, ?v)`**:
- **V column (the values)**, when the values are items: Papers (a = anInclusion, t = the review item 7b06);
  Extraction `answered` (a = the call, v = the new HumanSubjectsDataSource items).
- **E column, filtered by value**: an extraction's option-field ports (a = the field, on the items). Not stored
  yet but the same shape under Mark's modeling: Manual M1's option ports (a = {91a7}; port "yes" = the t whose value
  is 6618) and Jev yes/no's ports (a = the call, value a score, filtered by the threshold).
- Checked in code: the runner writes statements only for **extraction** answers (`calls.record`, both multi and
  single-answer: `call of paper is <text>`) and for **Pairs** (`calls.pair_ids`). Jev yes/no and choice answers and
  Manual answers are not statements.
- Extraction's **old-results** port is the V column over the node's earlier calls (each call is its own
  attribute), hence paper × call × item.
- Item fields are attributes on the new items: `theTiming : C ↦ Str` (one value).
- Pairs fits too if pairs stay reified: its output is the FlowMPair items p with theFirst p ∈ A and theNext p ∈ B,
  an E-column query.

This matches Mark's edge ontology ("a set of items plus its derivation"): the set is one column of the query, and
the derivation is the query itself (which attribute, over which input set, which column, which filter). Paper ×
item grain falls out of it: an item knows its paper through `call of paper is item`, so the wire can be just
`Set[C]` with that derivation, with no grain carried separately.

Not covered by the pattern (not stored as statements): Fill and Concatenate texts (built at run time), Sheet
cells, Manual answers and Match links (in manual/answers), Cluster (shows only), Embed vectors (cache).

### Extraction's pointer chain as already stored (flowm/calls.py; 2026-12-01)

Mark: input is `T ↦ Str` plus the attribute being filled (A), "but there's more … node to call to value".

```
node   (aComponent FlowMNode; theFlowMNodeID "ismar-2026/nnqbbac", a string key)
 ├─ aCall ──────────▶ every call the node has had
 ├─ theCurrentCall ─▶ the call matching the node's text now
 └─ theLastRunCall ─▶ the call whose answers it shows
call   (aComponent FlowMExtraction)  ← this is A, the attribute being filled
 ├─ theInstructions, theModel, theInputSection ("full text"), theQuotePolicy : Str
 ├─ theItemComponent ─▶ C (HumanSubjectsDataSource)
 └─ anItemField ─▶ a field attribute (theTiming)        [on that statement's handle h:]
       ├─ theFieldInstructions of h : Str
       └─ aFieldOption of h : Str (an option *name*)     [on that statement's handle oh:]
             └─ theOptionCriterion of oh : Str
answers:  call of paper is item        (multi)   |   call of paper is Str   (single answer)
item   (aComponent C)
 ├─ <field attribute> of item : Str     (theTiming …)
 ├─ theAnswerText : Str
 └─ aSupportingQuote ─▶ quote (VerbatimFromPaper; theDescription : Str; theQuoteMatchScore : float)
```
Re-asking the same call of a paper puts theRemovalTime on its earlier answers; a new call leaves the old answers.

As types: the node is `FlowMNode`; the call is both `FlowMExtraction` and the attribute `T ↦ [C]` (or `T ↦ Str`);
each declared field is an attribute `C ↦ Str`; quotes are `C ↦ [VerbatimFromPaper]`.

Inconsistencies found:
1. **The call records its input as a string, not a pointer.** theInputSection is "full text" (the node's setting,
   default "full text"), even when a text wire (Concatenate, Fill) is what the model actually read: `node_def`
   doesn't look at wires. So the `T ↦ Str` input isn't recorded.
2. **Field options are strings** (aFieldOption … is "Once"), while under decision 6 Manual options are items
   (6618 "yes").
3. **The node is found by a string key** (theFlowMNodeID "<project>/<node id>"), which ties the item to the
   layout file's node id.
4. **Fields and options sit on statement handles** (anItemField's handle carries theFieldInstructions and the
   options), so the call is a three-level structure: call → field statement → option statement.

### Next session: nodes that deal in strings rather than item sets (listed 2026-12-01)

Mark stopped here; this is where he resumes.

Make strings:
- **Concatenate (C)**: one joined text per paper, built at run time, never stored.
- **Attribute (V)**: passes an attribute's values on as text (per paper, or per item on an item wire).
- **Sheet (W)**: free-text cells; each column port carries its text.
- **Fill (F)**: a template filled in per pair (`{first.title}`, `{next.theAbstract}`).
- **Extraction (N)**: answer text; multi-answer items are text plus fields.
- **Manual, answer kind "text"** (ismar M2, M5): a typed string per paper.
- **Map (T)**: rewrites values (yes → no); its ports are the output strings.

Read strings as content:
- **Jev yes/no, Jev choice, Extraction**: title + abstract, full text, or the text wired in.
- **Embed (E)**: embeds whatever text reaches it.
- **Manual and Sheet**: show wired text (display only; answers are keyed to items).
- **Cluster (X)**: uses attribute values and answers as category labels.

Take typed strings as input:
- **OpenAlex search (Q)**: the query.
- **Citation list (B)**: pasted text.
- **Sketch (S)**: notes only; passes what reaches it.

Strings standing in for items: option and group names (Manual choice/board options, Jev choice options, Map
outputs, Cluster categories) are strings in the node's config today; under item 6 they'd become items
(6618 "yes").
Item-set nodes for contrast: Papers, And/Or, Rank (order), Pairs, Match, Citations, Full text (got/cannot).

Open:
- **What is M1's precise input, and how is it known that the answer is about the paper, not the abstract or the
  abstract statement?** Today it isn't known; it's a default. The page's `edgeGrain` (web/flow.html:1227) returns
  ["paper"] for every wire except a few special sources (multi-extraction "each answer", Match, Pairs/Fill, an
  extraction's old results); `unitOf` falls back to "paper". Answers in manual/answers are keyed by paper id. An
  Attribute node's output (V1 theAbstract) also has grain ["paper"], so a Manual fed by V1 would also key to the paper.
  No wire ever has an abstract or a statement handle as its unit.
- Item 7b06 has no component; type (c) needs a PaperReview component (none in FlowM's sets yet).

## Edge kinds and visual encoding (Mark, 2026-12-02)

- Edges are one of: `Set[T]`; `Set[T]` + a materialized (stored) `T ↦ V`; `Set[T]` + a virtual `T ↦ V`.
  A `T ↦ V` on its own means nothing without a `Set[T]`.
- Visual encoding so far:
  - Cross `A × B` (e.g. paper × measure): a twisted wire.
  - And-types `T1 ∩ T2`: lengthwise colored stripes, one per type.
  - Or-types `T1 ∪ T2`: dotted, alternating the types' colors.
- Open: how to show the three edge kinds.
- Problems reported:
  - Twist, dots and stripes all mix two hues on one thin line.
    Twist and dots both repeat along the length, so they may read as the same thing at normal zoom.
  - Dashes are already in use on today's canvas:
    - order wires, `10 8`;
    - temp, `6 5`;
    - off, `4 5`;
    - nofire, `7 7`.
    Dotted or-types would clash with these.
  - Hue for T allows about 8 distinct components. The components in use may already exceed that.

### Edge grammar, Mark's four forms (2026-12-02)
Mark's edge types:
- `Set[T]`
- `Set[T1 × T2]`
- `Set[T1] + Attr[T1 → T2]`
- `Set[T1] + T1 → T2` (virtual)

First passes that don't fit them yet:
- **Inputs that aren't wires** (parameters, which the grammar has no place for):
  - Fill's template `Str`;
  - Extraction's prompt `Str` and its write target `Attr`;
  - Manual's output spec `Attr`;
  - Full text's node-coded theFullText.
- **A bare `T ↦ V` with no `Set[T]`.** These fit once the domain is bundled:
  - Fill's output;
  - Concatenate's inputs and output;
  - Extraction's read input;
  - Cluster's dimensions;
  - Attribute's output.
- **`∪` and `∩` (And/Or)**: not in T yet.
- **Fill's output is keyed by pairs**: `Set[A × B] + (A × B → Str)`.
  So × must be allowed inside T, not only in `Set[T1 × T2]`.
- **Codomain is a value, not a component**: Str, number, or an option item.
  `T1 → T2` reads as component to component.
- **Many values per item**: Attribute gives `T ↦ [V]`, and an Attr can hold several values.
  Cluster wants exactly one.
- **Ordered input lists `ⁿ`** (Concatenate, Cluster): a property of ports, not of an edge type.
- **Cluster outputs `()`**: no edge.
- **Cluster's "attribute set" read as `Set[Attribute]`**: fits as `Set[T]` with T = Attribute. But then the wire carries attributes as items.

### Grammar refinements (Mark, 2026-12-02)
1. **Distinguish V from [V].** Multiplicity, as in database cardinality:
   - `V`: exactly one value;
   - `V?`: at most one (partial);
   - `[V]`: any number.
   Trunky values are unordered, so `[V]` is a set of values, not a list.
   Order (Concatenate, Cluster dimensions) comes from somewhere else.
2. **Functions can be partial** (`T ⇀ V`, i.e. `V?`).
3. **Pairing depends on what does it:**
   - **Extraction is a partition.** Each T2 item (AuthorStatedContribution) belongs to one T1 (paper).
     Attributes are written about T2; T1 is kept for grouping.
     The pair needs no new item, because the T2 item already identifies it: the projection to T2 is one-to-one.
     The parent link is the call attribute read backwards: `(_, call, ?p, asc)`, i.e. ASC ⇀ Paper.
     Today's Manual answers are already keyed by the ASC id (under the paper).
   - **The Pairs node is many-to-many.** Answers are about the pair, so the pair must be reified:
     FlowMPair, with theFirst: Pair → A and theNext: Pair → B, each exactly one.
   - **General rule:** a product needs reifying unless one projection is one-to-one, in which case that item is already the key.
     In Trunky, a product is a component whose items carry projection attributes (a span).

### The parent link is lost when an attribute is selected (Mark, 2026-12-02)
Problem (Mark): `Set[ASC] + (ASC → Paper?)` fits the grammar, but the one function slot is also where a selected
attribute goes, so selecting another attribute (e.g. V3's quotes) drops the link to the paper.

Claude's suggestion, **not yet Mark's**: two separate slots. The link belongs to the set, as part of its derivation.
- `S ::= T | T ▹ (slot: S, …)` ("T over its parents"); `E ::= Set[S] | Set[S] + Attr[T, M] | Set[S] + (T → M)`.
- ASC ▹ (paper: Paper); FlowMPair ▹ (first: A, next: B). Parents are exactly one each, so no `?`.
- Selecting an attribute or filtering keeps S; extracting from T items gives New ▹ (T ▹ …).
- Open: And/Or of sets with different parents; following an attribute to items that can have several parents
  (is a VerbatimFromPaper ever shared by two ASCs? not checked).

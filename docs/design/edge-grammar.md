# Edge grammar: what a wire carries

Status: decisions as of 2026-12-04, from Mark's sessions of 2026-12-01 to 12-04. The earlier running notes are on
the `trunky-facts` branch (`docs/trunky-facts-notes.md`). The visual studies are in `wire-cues/`, next to this file.
What's built so far, on `trunky-facts`, is listed in `refactor-plan.md` (Progress).

The aim: research papers become one kind of thing FlowM handles, not the shape of the whole program. Every fact
FlowM keeps lives in Trunky statements. Paper-specific nodes (Full text, OpenAlex, Citations) become a library (done in
step 7: their own menu heading and code section; the core reaches them through hooks and accessors only).

## A wire is a set of items

- A wire carries a **set of item ids** (Trunky UUIDs), plus **at most one mapping** riding on it.
  - No wire in the seven projects carries more than one mapping (checked 2026-12-03).
  - Several mappings meet only at a node, each on its own wire (Concatenate, Cluster, Plot, Dendrogram).
- **A mapping is a function from the set's items to values** (`T → V`):
  - a stored attribute (`theAbstract`, a Manual node's answers), which can be written to;
  - a virtual one (a Fill template, a Map recode), which can only be read.
- **Mappings never travel alone.** A mapping always rides on a set, so there are no bare `T → V` wires.
- **A node works on whole sets.** What reaches it is the intersection (all inputs) or the union (any input) of the
  sets on its incoming wires, not a yes/no test run on each paper in turn.

## Types

Every wire has a type. It's inferred from the graph (each node kind gives a rule from its input types to its output
types), refined by the data (the components the items actually have), and shown as an ambient cue. **A type never
stops you from making a connection.** A connection that makes no sense type-wise is drawn as mixed. This follows
Trunky's attitude: formalize as far as it goes, and don't limit what can be said.

```
C ::= <Component> | Item
T ::= C | T × T | T ▹ T | T and T | T or T
V ::= Str | Num | Date | Bool | Vec | <option item> | C        with multiplicity V (one), V? (at most one), [V] (any)
E ::= Set[T]  |  Set[T] + (T → V)
```

- **Precedence**, tightest first: `▹`, `×`, `and`, `or`. Types are worked out by the system, not typed by hand, so
  precedence only decides where parentheses go when a type is shown.
- **`and` and `or`** are intersection and union of item sets: an item that has both components, or either.
  `T and T` simplifies to `T`.

### Products: × and ▹

- **`A ▹ B` is part-whole, written whole ▹ part:** `Paper ▹ AuthorStatedContribution`. Chains read from the whole
  down: `Paper ▹ ASC ▹ Quote`.
  - The unit of analysis is the part. The whole is its context: an ASC means nothing without its paper.
  - **Part-of comes from how the item came about**, in the flow, not from a statement in the data. A multi-answer
    extraction's items are parts of the paper they were extracted from, because the extraction made them that way.
- **`A × B` is whole-whole, by combination**: a pair of papers, a head-to-head record. **Ordered by default.**
  - A pair is **virtual until something is said about it**. Pair and Join can produce any number of them for free;
    they write nothing themselves.
  - Its Trunky id is created like any other item's (a random UUID, not a hash of its parts). So before minting one,
    look for an existing pair with the same first and next.
  - When the first statement about a pair is written, its definition goes into the same batch: aComponent,
    theFirst, theNext.
  - This replaces today's `calls.pair_ids`, which writes every pair the moment a Pairs node runs (33 papers would
    make 1,056 items).
- **Some whole-whole things have their own identity**, too.

## Mappings

- **A mapping is picked inside the node, or arrives riding on the wire.**
  - An Attribute node is how you put a stored attribute on a wire.
  - A StringFormat or Calculate node is how you put a virtual one on.
- **An Attribute node gets its type from the set wired into it.** The list of attributes it offers is what those items
  have, plus the attributes nodes in the flow own.
- **StringFormat (today's Fill and Concatenate) matches its inputs by item and takes the union by default.** Each item appears once, with
  each slot's value or nothing. Today's ismar C2 takes the union too: papers with an empty Sheet cell still pass.
- **A node that makes judgments owns an attribute.** This covers Manual, a model question and a Sheet column. It
  writes `A of t is v`, and its ports are queries on A over its input set: one port per option (options are items),
  plus a port carrying the answers as a mapping.

## Results versus running order

- **The sets define the results; a planner decides the work.** Every wire must end up with the value the set rules
  give it, but the runner may change the order and grouping of calls to spend less, as long as it asks for exactly
  what's needed or slightly more.
- What the planner does, most of it already in today's runner:
  - **Rounds:** settle what's known (stored answers, set nodes), then the calls whose input sets are settled, and repeat.
  - **Batching:** questions that read the same text about the same item go into one call (keyed by item, input text and
    model, so pairs and parts batch like papers).
  - **Speculation:** ask about an item before its gate is known when the extra cost is small (Jev bills the input once);
    wait when it would mean a new call.
  - **Caching:** reuse a stored answer while the question's signature and the input text's hash are unchanged.
  - **Whole sets up front:** with Limit 10 in front of an Ask, exactly 10 calls are needed.
- **Answers asked ahead** (about items outside the set that reached the node) are written like any other, and shown
  inactive, as today.

## Visual cues

The flow is read at about node scale, so the cues only need to work there, not zoomed far out.

| What | Cue | Study |
|---|---|---|
| `Set[C]` | a plain wire in the component's color | |
| `T × T` (and three-way) | strands twisted round each other (today's `twistPaths`) | `wire-gallery-2` B |
| `T and T` | the wire split lengthwise, one lane per component | `wire-gallery-2` B, first row |
| `T or T` | colors take long turns along the wire | `wire-gallery-2` B, first row |
| `T ▹ T` | Tether: the part's wire, with a hairline of the whole beside it | `wire-gallery-3` #3 |
| a mapping | a ribbon on both sides of the wire, under it, in the attribute's color | `wire-grid-2` 17c |

- **Mappings are colored by attribute**, so the same color means the same mapping. A virtual mapping takes the
  color of the node that defines it.
  - Hues are given out per flow so they never collide with component hues, as `grainColor` does today.
- **Stored and virtual mappings look the same** for now. Opacity was tried and rejected: it competes with the set
  cues.
- **Glow** (a soft-edged ribbon) was the close second.
- **Ruled out:** companion lines (the attribute line beside the wire), because they're too easy to confuse with
  Tether's hairline. Also Hollow tube and Double rail, which hide the "and" split and tangle the twist.
- **If Glow or a ribbon goes under a twist,** the twist's over-under gap has to be cut out with a mask instead of
  painted in the canvas color (see `wire_gallery2.py`).

## Where statements are written

- **Default: one Trunky set per project.**
- It gets tricky beyond that: shared nodes, linked copies, papers that belong to several projects, private versus
  shareable sets. Mark wants a UI that shows which set each write goes to before deciding further. **On hold.**

## Settled in the node table (2026-12-04)

- **Set operations drop the mapping** (And, Or, minus). Can be revisited.
- **A Manual card shows one thing.** Two inputs aren't allowed; put a StringFormat in front (ismar M4).
- **A Sheet column's port carries only the rows with a filled cell**, as today.
- **A Sheet with nothing wired in** mints a component when you start adding rows, unnamed until you name it.
- **Note (Sketch) keeps its pass-through.**

## Items only, and what a run is (decided 2026-12-04, later)

- **Every node works on items only.** Papers are items of ResearchPaper, a Sheet's rows are items of its component, a
  pair is a FlowMPair item. No kind of item is special.
- **No universe.** Each node works from the wires into it; a set starts only at a node that makes one (Items by
  component, Single item, a Sheet's own rows, a search). A node with nothing wired in has no items. (ismar's E1 is the
  only node today relying on "every paper" with nothing wired in: the migration wires it from Papers.)
- **Answers are statements, as stored.** The page indexes statements by item and by attribute; an Ask's answer about t
  is what its current call (`theCurrentCall of node is call`) says about t. Nothing else organizes them.
- **A part's whole** is found through the wire's type, not carried on it (superseded the same day: see "A wire is ids
  and a type" below). The item says its own component with aComponent; the call names it with theItemComponent.
- **A run** is a set of nodes, closed upward (picking N brings in everything above it), optionally narrowed at a
  source (some of an Items by component node's items, e.g. one selected paper). A source is the only place narrowing
  is always well defined, so it's the only place offered.
  - It ends when every Ask in it has an answer from its current call about every item on its input wire, for the text
    it reads now. An answer from an earlier call doesn't count, so that item is asked again. (Finer handling of stale
    answers: later.)
  - So **an Ask makes at most as many calls as there are items on its input wire**: a Limit 10 near the top caps every
    Ask below it at 10 items (for parts, the parts of those 10).
  - A Limit ordered by an Ask's answers needs that Ask on Limit's whole input first; that follows from the rule above.
  - A question may ride along on a call made anyway (same item, text and model); it never causes a call.
  - It goes in rounds, each asking what the answers so far let through, until a round has nothing to ask.
- **runs/latest goes.** Pair text and Fill (StringFormat) text are computed; whether a paper has a PDF or full text is
  a fact about files, which the papers library asks the server for; embeddings stay in their on-disk cache (one vector
  is 21,848 characters as base64, about 15 abstracts); run times and cost are a run log.
- **Embed is keyed by item, and its similarities are computed when asked for** (decided 2026-12-04) from the vector
  cache, for the items on its wire now; nothing but the vectors is kept.

### A wire is ids and a type (decided 2026-12-04, later still)

- **A wire is (a set of item ids, a type).** Nothing else rides on an item: no parent, no "paper". The evaluator has no
  notion of a paper; the word doesn't appear in it.
- **A ▹ type names how to go from smaller to bigger**: `Paper ▹ OutputDevice (by N13)` means each id is an
  OutputDevice, and N13's current call relates it to a bigger item by `{call} of {bigger} is {smaller}`. Whoever needs
  the bigger item (a tag like P8.3, a Follow up the ▹) looks it up through that call; the wire doesn't carry it.
- **Part and whole are relative.** A Sheet's row or a component's item is a whole in itself; it is a part only on a
  wire whose type says ▹.
- **An item has only its own values.** Nothing falls back to a bigger item's value, and nothing rolls a smaller
  item's values up into a bigger one implicitly.
- **Mixed inputs are allowed and say so.** A node whose inputs carry different types (e.g. a Cluster with dimensions
  over Paper and over Paper ▹ OutputDevice) works on their union by default (type `Paper or Paper ▹ OutputDevice`); an
  item a dimension doesn't see is "not reached" there. Cluster (and Plot) offer union or intersection.
- **Attribute and Follow** (decided 2026-12-04, replacing "roll-up is Follow up a ▹" from earlier the same day):
  - **Attribute** takes `Set[T]` and puts out `Set[T] + (T → [V])`: each item's own values, as stored. It only reads:
    a path through an Ask's call never asks that Ask or waits for it (which items would it ask about?). If the Ask
    runs anyway, a later round reads what it wrote.
  - **Follow** is the image of a set under an item-valued mapping: `Set[T] + (T → [C])` gives `Set[C]`, each item
    once. The mapping rides in from an Attribute or is picked in the card (a Sheet's reference column).
  - **Going up a ▹ is a mapping too**: on `Set[Paper ▹ C]` an Attribute offers "whole by N17" (`C → Paper`, read
    backwards from N17's call statements); Follow then gives `Set[Paper]`.
  - **Roll-up is a path**: on papers, "N17 → text" gives `Paper → [Str]` (a StringFormat slot joins the values, one per
    line). Steps through stored attributes first; steps through computed mappings (a Recode's output) later, once
    it's decided what happens to items that never reached that node along the wires.
  - StringFormat works per item; nothing rolls up implicitly.

## Open

- **Old results** of an extraction: their type, given that each earlier call made its own items.
- The type of each node kind: a working table is in Mark's notes (Obsidian, `-Inbox/FlowM node types.md`).

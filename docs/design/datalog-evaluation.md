# Datalog evaluation: flows, validity and cues as Trunky statements

Status: design note, 2026-12-12. Nothing here is built. It adapts the handoff Mark brought from another chat (written
against the public code of 2026-12-04, `origin/master` f757a3f) to master as of 192beb8, and adds what came up after.
Read it with `edge-grammar.md` and `trunky-vocabulary.md`.

Markers: **Decided** (Mark said so), **Proposed** (Claude's suggestion, not confirmed), **Open**.

Diagrams (in `~/dataflow`, rules in `dataflow-diagram-rules.md`; blue is proposed, black exists today):

- `flowm-system-proposed.pdf`: where things run and what moves between them, with the stages in database terms
  (redrawn 2026-12-12).
- `flowm-plan-proposed.pdf`: what happens when a run is requested.
- `flowm-node-proposed.pdf`: one node, from the edges into it to the nets out of it and how they're drawn.

## Goals

1. **One evaluation model, Datalog, written as Trunky statements.** (Decided: "a Datalog intermediary: Trunky
   statements representing Datalog logic", chosen for speed over a home-grown formalism.)
2. **Node information lives in statements**, not the `flows/flow` JSON. (Decided)
3. **Comprehensive.** (Decided) The move off "papers are everything" left paper assumptions to be found after the
   fact. This time every place a meaning is decided in code is listed (the inventory below) and either moves into rules
   or is named as a primitive. Examples Mark gave: which statements are currently valid; which wire signature gets
   which named cue ("twist these", "this one in this color"). How a cue is drawn (SVG, CSS) stays code.
4. **The internals only need to be correct and predictable.** (Decided) How the rules are layered is an
   implementation detail. Predictable here means: the same statements and flow give the same sets, types and cues,
   on any device, every time.
5. A complete rewrite of the evaluation logic is allowed. (Decided)
6. **Every interface is Trunky statements.** (Decided, 2026-12-12, from several answers: storage, run policy,
   the statements protocol: "I want all of that back-and-forth to be Trunky statements so that all these interfaces
   can work the way people might want them to.") Whatever crosses a boundary (page and server, page and a service,
   a module and its configuration, a person or agent and the system) is a statement set. Code is left with the
   interpreter, the services' insides and the renderers. Each piece is then modular: replaceable, inspectable,
   queryable, and usable by an agent without a special API.

Constraints from the earlier design chat (Decided): query statements are usable as data as they are (no defusing); no
content-hashed ids; a statement is a three-legged span (entity, attribute, value) with its own identity; statements
are items and belong to several sets; for and/or, usability over mathematical consistency; "automatic conversion only
drops columns" is a rule to try; verification later, with Alloy.

## System: where things run

(Decided, 2026-12-12) All planning and execution happen in the page. A node with an execution of its own (a model
question, an embedding, a lookup) calls a service on another machine, effectively a lambda. What moves between them is
always a set of Trunky statements, so any part can later move across the network. Server-side planning and editing
are not built now.

```
browser (the page)                         FlowM machine                    service machine(s)
  flow + rules + statements                  data/sets/*.csv                  model questions (keys here)
     -> evaluate -> nets -> draw               -> what a project may read       embeddings, GROBID,
     -> plan a round -> asks ---------------------------------------------->   OpenAlex, Canvas
     <- answers (statements) <----------------------------------------------
     -> append (statements) ---------------> append, with provenance
     <- read (what this reader may read) <-- (the storage service; a set's theStorageService says which)
```

Consequences (Proposed unless marked):

- **The evaluator is JavaScript, in the page.** Proposed: its own file, `web/tql.js`, served next to flow.html, no
  build, no dependencies, and loadable by Node so its tests run without a browser (`node tests/tql.test.js`). The
  handoff's Python evaluator is dropped. A second implementation can come later; rules are data, so the tests (rules
  and statement sets in, sets out) carry over.
- **Services are stateless.** A service gets a statement set (the call's definition, the item, the text it reads)
  and returns a statement set (answers, with `theInputDigest`). It doesn't read or write the store. The page appends
  what comes back. Keys stay with the services; the page never sees them (as today).
- **The FlowM machine keeps the store and access control.** Who may read what can't be decided in the page.
  (Decided, 2026-12-12: "Access control to even *get* the statements is a server-side thing. That's its own
  "service" or "lookup" protocol, I'd think.") So the page gets its statements the way a node gets a service's
  answers: it asks, and the FlowM machine answers with a statement set. Proposed: that answer is the rows of the sets
  the project may read, narrowed for size (today's `project_statements` walk;
  the live store is 158k rows, 24 MB), and the narrowing is only ever a superset of what the rules may read. Everything
  finer (validity, scope inside the project, a stricter universe for a node that calls an untrusted service) is rules
  in the page. Sending a statement to a service is the page's decision; that's where a per-node universe applies.
- **A run needs an open page**, as today between rounds (`runs/status` "waiting for a page"). Now the calls within a
  round are made from the page too. Each answer is appended as it arrives, so a closed tab loses at most the calls in
  flight; the next Run skips what's answered.
- Today's split moves: `flowm/execute.py` (grouping into calls, skipping answered asks) and `answers.py` (the editing
  copy read back) go; `runner.py`'s call functions become the model service.

## Stages, in database terms

(Decided, 2026-12-12: Mark wants regular database terms.) The page runs the usual pipeline. Steps 1–4 read only the
catalog (the vocabulary, the node kinds, the rules, each node's current call, the flow), never a data row, so they
can run on every edit and put errors on the cards before anything is evaluated, the way a syntax check does.

| step | in FlowM | errors caught ahead of time |
|---|---|---|
| 1. parse | the flow (JSON) and the rule statements into nodes, edges and rules | malformed flow; a rule with no head; a pattern position neither constant nor variable |
| 2. bind | resolve every id against the catalog; each port's type from the node's settings and its kind's rules | unknown kind; an edge from a port or into a slot that isn't there; a cycle; an unsafe rule; recursion through negation. A type mismatch stays a cue, never an error |
| 3. rewrite | each node becomes rules with its settings filled in; route points collapse; several edges into a slot become an Or; validity rules wrap every read, like views | |
| 4. plan | an order (strata, then nets in flow order); only what's shown or asked for, and everything upstream | |
| 5. execute | semi-naive evaluation of the local rules | runtime only |

A run adds a remote step. Its needs are a query that does read data: an OnRequest node's input items, minus those
already answered from the same text (an anti-join against the stored answers, which are the cache). Then grouping
into calls, riders and a cost estimate, before any money is spent: like planning over a slow, costly foreign table.
Rounds then work like a recursive query whose step calls a remote function, until a round has nothing to ask.

**Samples** (Mark, 2026-12-12): a run on a sample runs on a sample of the base table: the source that has the items
sends only them (`narrowTo` today). It should also be possible to sample in the middle, when what's above is already
done. Mark can say more if the implementation needs it.

## Services, and when a node runs

(Decided, 2026-12-12) Every node's work is a **call to a service**, and some services are local: And and Or are calls
too, made in the page. Storing statements is a service as well ("an important one, but at least configurationally,
one that should be able to change where it gets stored"). When nodes run is **Trunky configuration** that names node
kinds by their ids. The default: a node whose work is simple runs eagerly, on every change; a node that needs an API
call doesn't, until it's selected.

Proposed:

- **Each node kind says which service does its work**: `theService of ⟨kind⟩ is ⟨service⟩`. A service has
  `theServiceLocation`: `ThePage` (the evaluator in the page: And, Or, Set, Filter, Follow, Join, Limit, Recode,
  StringFormat, Attribute, Items by component…) or a machine (model questions, embeddings, GROBID, OpenAlex, Canvas).
  A library's kinds name its own services.
- **When a node runs is derived, with a stored override.** `theEvaluation of ⟨kind or node⟩ is Eager | OnRequest`.
  The default comes from one rule in the rule set: "a kind whose service is in the page is Eager; any other is
  OnRequest". A stored `theEvaluation` about a kind, or about one node (its `FlowMNode` item, which exists today),
  wins over the default. So "run this embedding eagerly" or "don't recompute this big Join on every keystroke" is one
  statement, not code.
- **Eager** means the node is evaluated whenever what it reads changes. **OnRequest** means its output is what's
  already stored (earlier answers), and what it would still need waits as needs until you select it and Run. "Until
  selected" is read here as "selected to run": selecting a card alone doesn't spend money.
- **Local calls aren't stored; remote calls are.** A local call's result is virtual (recomputed every time, as rules
  are). A remote call's answers are appended, with `theInputDigest`, so the next evaluation reads them instead of
  calling again. This is "virtual or materialized per rule" with a default by location.
- **Storage is a service with two operations**: read (the statements of the sets this reader may read; access control
  lives inside the service) and append (with provenance; refuses a term). Which service holds a set is a statement:
  `theStorageService of ⟨set⟩ is ⟨service⟩`. Today every set is on the FlowM machine; another Trunky store (the
  `~/trunky-v0.7` one, say) becomes a second storage service by answering the same two operations. The documents that
  stay outside Trunky (`flows/flow`, layout, `runs/status`) are a third operation of the FlowM machine's service for
  now.

## Statements and validity

- The evaluator reads **raw rows**: `st(handle, attribute, entity, value, set)`, every row of every set it was sent.
- **The current view is rules** (Decided that it moves into the query language; the rules below are Proposed),
  replacing `store.read_current` and `store.current`:
  - not current: the entity of an `aReplacement`, `anErratum` or `aRewriting`; a statement whose `theRemovalTime` has
    passed; an empty value;
  - the nil UUID is "known absent": current, but left out of ordinary reads (a rule `known_absent`), kept where it
    means something (Full text's "can't get it").
  - The Trunky set node's "every statement" mode (each row with its state) reads the same rules instead of its own copy.
- **Rewriting rules become rules.** `rewrite.py`'s ExternalIDRule is already "if a string value names an item, read it
  as that item". Proposed: a derived rule, materialized (written) as today, so other systems see the item.
- **Reader-chosen replacements** (Trunky's "each reader chooses which replacements to honor"): Open. Proposed: the
  current-view rules take the set of honored sources as an input from the start, defaulting to all.

## The query language (from the handoff, adjusted)

- **Queries are Trunky statements that still read as data.** (Decided; kept 2026-12-12: variables are tagged, and
  the believed-true view cuts every statement with one, see One set). A pattern is ordinary rows describing an
  example; one item Q says which items are unknowns. Answering is finding every way to map the pattern onto the data.
  - and = more rows; filter = a constant where a variable was; or = several patterns; not = a negated sub-pattern.
- **Q's statements** (Proposed names): `aRow of Q is {handle}`, `aNegation of Q is N` (Mark: "the best idea I've had so
  far"), `aVariable of Q is X`, `theOutput of Q is X`, `theScope of Q is …`. A pattern row's own handle is always a
  variable. Explicit or inferred variables: Open.
- **Composition**: evaluating Q gives virtual statements `aResult of Q is X`; another query matches them like any row.
  (Decided)
- **Semantics**: stratified Datalog with negation, plus recursion (walking `aReplacement` chains). (Decided) No
  recursion through negation; no new values built inside recursion; counting and totals as a separate layer. (Proposed)
- **No derived handles, anywhere.** (Decided, 2026-12-12: "no derived handles ever are used in any permanent store";
  so none at all.) This replaces the handoff's UUID5 handles.
  - A derived statement has no handle. In memory it is identified by a term, `{made: <rule>, of: [matched handles]}`
    (see Virtual items).
  - To say something about a derived statement, or to keep it (a materialized rule), it is written as a new statement
    with a random handle, its provenance naming the rule and the statements it rests on. Before writing, look for one
    already written from the same rule and statements (as pairs are looked up today). (Proposed)
  - Virtual or materialized per rule (Decided); the default is virtual.
- ~~**Patterns** live in a shared `patterns` set, kept out of everyday views.~~ Ruled out by "rules and facts in one
  set" (2026-12-12); see One set: patterns are quoted instead (Proposed).
- **Queries about queries** are a goal (Decided). Patterns are data, so ordinary queries can find queries by content,
  check containment, or find what an attribute replacement affects.

## Node kinds as Trunky items

(Decided, 2026-12-12) Not everything about a node becomes Trunky, but each node kind gets a UUID, a name and an
intention. Each specific node is its own item too: a `FlowMNode` (`theFlowMNodeID "<project>/<node id>"`), with
`theFlowMNodeKind` naming its kind. Done 2026-12-12: the server makes sure of both on every save of the flow
(`kinds.ensure_nodes`); a node whose kind changes gets a new statement and an `aReplacement`. Before, a node only
became an item when it first wrote something (a call, a term, a CSV).

- Done for names: all 37 kinds (29 core, 1 Trunky, 7 from the papers library; `flowm/kinds.py`, `flowm/papers.py`) are `FlowMNodeKind` items with `theName`, written by `python3 -m flowm.vocab --write`.
- Done 2026-12-12 for intentions: the 9 kinds that had none (Ask · yes/no, choice and extraction, Manual, Sheet,
  Route point, Full text, and the two older kinds Join · pairs and StringFormat · pairs) now have `theIntention`, in
  the seeds and in the live store.
- Done 2026-12-12: **fixed UUIDs, in one set describing the node kinds.** Each data folder had minted its own
  (Ask · yes/no was `a9db3d5a…` live and `ecd75674…` in the repo's `data/`). Now:
  - `KIND_IDS` in `flowm/kinds.py` (and a library's `KIND_IDS`, `flowm/papers.py`) fixes each kind's UUID: the live
    store's. A new kind needs one there.
  - `flowm-node-kinds.csv` holds the kinds, the modules and their menu orders, the same file in every data folder. In
    the live store the rows moved there from `flowm-vocabulary.csv` with their handles kept.
  - The repo's `data/` has `aReplacement of <its own kind item> is <the fixed one>` for each kind, and of its own
    menu orders by the shared ones; `kinds._index` skips a replaced kind item.
  - `store.read_current` counts a statement found in several sets (the same handle) once. The live store already
    had 221 such rows (Trunky imports shared between projects).

## One set: rules, flow and data together

(Decided, 2026-12-12) "It should be possible to pack up both the rules and the facts in the same set and not make
anything break." Until Mark says otherwise: taking every statement of the rule set, the flow set and the data together
must give correct results. Exceptions, if any are needed, are reported to Mark rather than built in.

So an evaluation has one input, a set (with its included sets), and it applies every current rule in it to every
current statement in it. Packing the sets together is the configuration; nothing separately says "apply these rules to
this data".

### Why the handoff's patterns can't be packed as they are

The handoff's patterns are ordinary rows that "still read as data": `{p1}: theSampleSize of {somePaper} is
{someNumber}`. Packed with the data, that row is a sample-size statement. Every reader that doesn't know about rules
(Trunky's `view.py`, the explorer, `check.py`, FlowM's own code today) would take it as a fact, and so would a rule
that reads `theSampleSize`. The handoff kept patterns in a separate `patterns` set for this reason, which is the
separation this decision rules out.

Two ways out:

- **Quote the pattern** (Proposed). A pattern row is an item that describes a statement shape without being one:
  `thePatternAttribute of P1 is theSampleSize`, `theEntityVariable of P1 is "paper"`, `theValueVariable of P1 is "n"`.
  No row of a rule uses a data attribute as its attribute, so no reader, old or new, can mistake it for data. Costs:
  a pattern row takes 3–5 statements instead of 1, and "reads as data" becomes "renders as data" (the page shows P1 as
  `theSampleSize of ?paper is ?n`). Queries about queries still work, more directly: "rules that read
  theSampleSize" is `thePatternAttribute = theSampleSize`. Checking one query against another (containment: run Q2 over
  Q1's pattern as if it were data) needs an explicit step that unquotes Q1's pattern into a scratch set.
- **Keep patterns as rows and mark them**: `aPatternRow of Q is {p1}` makes p1 not asserted, the way `anErratum` does.
  This keeps "reads as data", but every reader must honor the marker, including Trunky's own tools, so it changes
  Trunky's current view, not only FlowM's.

**Decided (Mark, 2026-12-12): neither; variables are the question mark.** "It can be very easy for a reader to look
at a sentence and understand from context that a question is being asked rather than a statement being made. ... In
addition to the replacement logic in order to produce a set of statements of what is believed to be true, it would be
very easy to simply cut away as a separate filter all the statements that have a UUID tagged as a variable (it's kind
of the linguistic equivalent of a question mark)."

So patterns stay plain rows that read as data (the handoff's decision holds), and:

- A variable is an item tagged `aComponent of ?x is TrunkyVariable` (Proposed name).
- **The believed-true view** is the current view minus every statement that has a variable in any position. It's a
  filter next to the replacement logic, and, like it, written as editable rules (below).
- A pattern row's own handle is tagged as a variable too, so a pattern made only of constants ("filter = a constant in
  place of a variable") is still a question, never a claim.
- The tagging statements mention the variable, so they're filtered as well: the filter reads the tags before
  anything is cut. A variable's name (`theName of ?paper is "some paper"`) is part of the question and is cut too.
- Readers that don't apply the filter yet (Trunky's `view.py`, the explorer, `check.py`) see pattern rows as facts
  until they do. Adding it to Trunky is one more rule there, the same one.
- This settles open question 6: variables are explicit, by tag.

### The vocabulary (Proposed names; search before minting, reuse Trunky's where it has one)

Superseded in part by the decision above: there are no quoted patterns. `TrunkyPattern` and the
`thePattern…`/`…Variable` attributes in the table below go; a rule's `aBodyPattern` names a pattern row by its handle
(the handoff's `aRow`), and its variables are items tagged `TrunkyVariable`. The rest of the table stands.

Rules:

| name | what it says |
|---|---|
| `TrunkyRule` (component) | A rule: whenever its body matches the current statements, its head holds. `theIntention` is required: the rule in words. |
| `theHead` | Rule → the pattern it concludes. What it derives is virtual: no handle, a term in memory. |
| `aBodyPattern` | Rule (or negation) → a pattern that must match. Several: all must match (and). |
| `aNegation` | Rule → a group of patterns that must not match together (the handoff's name). Its variables that also appear in the rule's body are shared. |
| `aTest` | Rule → a builtin test over bound variables (compare, contains, date order, hash order for Limit's shuffle). |
| `TrunkyPattern` (component) | A statement shape. For each of the four positions plus the set, a constant or a variable: |
| `thePatternAttribute` / `theAttributeVariable` | attribute position |
| `thePatternEntity` / `theEntityVariable` | entity position |
| `thePatternValue` / `theValueVariable` | value position (a constant keeps its value_type: an item, or a literal) |
| `theHandleVariable` | the statement's own handle, for statements about statements (validity, provenance) |
| `thePatternSet` / `theSetVariable` | the set a row came from, for a rule that should read one set only |
| `theEntityTerm`, `theValueTerm` | in a head: a virtual item, `{made, of}` (a pair); `theTermMaker` and `theTermArguments` (an OrderedList) |
| `TrunkyBuiltin` (component) | A test or function implemented in code, named by its item (`aReferencedUUID` backlinks from the code). |

Several rules with the same head make an or. A query is a rule whose head is `aResult of Q is ?x` (the handoff's
composition, unchanged).

Sets (Trunky has most of this already):

| name | from | what it says |
|---|---|---|
| `StatementSet` | Trunky (`a99e42d0`) | A named file of statements, loaded, shared and permissioned as a unit. |
| `anIncludedSet` | Trunky (`e270e670`; its intention says "this Export"; widen it to any set) | This set's statements include that set's. Packing = one set including the rule set, the flow set and the data sets, without copying a row. This is also an explicit answer to "a statement in several sets". |
| `aReaderGroup`, `anEditorGroup` | Trunky | Who may read and edit the set; read by the storage service. |
| `theStorageService` | new | The service that holds the set and answers read and append for it. |

### What can and can't be made to hold

Holds, with the variable filter:

- A rule that names a data attribute matches only believed-true statements: pattern rows have a variable, so they're
  cut before any data rule reads them.
- Adding the rule and flow sets doesn't change a negation over data (`not anOutputDevice …`) for the same reason.
- The same rule set in two packs, or one statement in two included sets, is one statement (`store.read_current`
  counts a handle once since 2026-12-12).

Correct, but answers change, and you may not want them:

- **Rules that range over every attribute**: validity rules, the Trunky set node's "every statement", "every
  attribute these items have". They see rule and flow statements that are believed true (a rule's name, its
  intention). Correct for the set as packed; to read the data only, anchor the pattern to a set or a component.
- **Rules that start from nothing** ("items with no theName"): the evaluator can warn about a rule whose body names no
  component, attribute or set.

**The current view is editable rules too** (Decided, Mark 2026-12-12: "the 'current' view of the data should be
described with editable statements, just like everything else"). Replacement, erratum, removal time and the variable
filter are rules in the rule set, not code. That makes them self-referential: they decide which rules, themselves
included, are current. Handling it (Proposed):

- The evaluator is a fixed interpreter: code that knows what the rule vocabulary means (patterns, variables,
  negation, heads). That much can't be statements (Trunky's README: "self-descriptive, not self-interpreting").
  Everything it runs, validity included, is data it reads.
- Deciding which rules are current and running them is one program over the finite set, so contradictions can be
  found in reasonable time. Stratification is a check on the rules' dependency graph, fast. Where rules truly refer to
  themselves through negation ("this rule is current only if it isn't"), the **well-founded semantics** still gives
  one answer in polynomial time: the statements caught in the contradiction come out *undefined* rather than true or
  false, and the page reports exactly those.
- Two passes in practice: (1) work out which rules are current (the validity rules applied to the rule set,
  self-reference included); (2) compile the current rules and run them over the data (compile, plan, execute above).
  Pass 1 is small: rules are few.

### What a rule is, concretely

A rule is a few ordinary statements in a set: a `TrunkyRule` item with an intention, a body (pattern rows that must
match) and a head (the pattern row it concludes). The run-policy default, written out (`?` marks an item tagged
`TrunkyVariable`; `R7` and the handles are illustrative):

```
{r1}  aComponent   of R7   is TrunkyRule
{r2}  theIntention of R7   is "A node kind whose service runs in the page is evaluated eagerly"
{?b}  theService   of ?k   is ThePage          (body: a pattern row; its handle ?b is a variable)
{?h}  theEvaluation of ?k  is Eager            (head)
{r3}  aBodyPattern of R7   is ?b
{r4}  theHead      of R7   is ?h
{r5}  aComponent   of ?k   is TrunkyVariable    (and the same for ?b and ?h)
```

The interpreter reads rules from the current view (replacements applied); data rules read the believed-true view
(the current view minus statements with a variable). Evaluated over the vocabulary, R7 produces `theEvaluation of
⟨Or⟩ is Eager`, `theEvaluation of ⟨Filter⟩ is Eager` and so on: in memory, with no handle, used by the planner, never
stored.

Where rules are used (each replaces code listed in the inventory):

| rules | say | example |
|---|---|---|
| validity | which statements are current, and which are believed true | a statement is current unless something replaces it |
| node kinds | what reaches a node of the kind and what each port carries, for **any** node of that kind | "an item on a Filter node's input whose value passes the node's test is on its pass port" |
| types | each port's type from the node's settings and its input types | an extraction's answers are parts: `{part: [input, the call's component]}` |
| cues | which named cue a net's type gets | a part gets Tether |
| needs | what a run still has to ask | an item on an OnRequest node's input with no answer from today's text |
| policies | defaults people change | R7 above; "anything spending money needs Run" |

A kind's rules range over nodes (`?n` with `theFlowMNodeKind ?n is ⟨Filter⟩`), and each node's settings are read as
statements about its item. So no per-node rules are generated: a node is data that the kind's rules match. That's
what every node being a `FlowMNode` item (done 2026-12-12) is for.

**What counts as writing a rule** (Mark: "Obviously there will be programs that do this"): appending its statements
to a set through a storage service, with a handle and provenance, by anyone: a person in an editor, an agent, the
vocabulary writer seeding FlowM's own rules (as it seeds the node kinds now), a flow node that writes rules. The line
isn't person versus program; it's stored versus produced inside one evaluation.

- **Written** rules have handles, provenance and replacements, can be shared, and run when current.
- **Produced** statements come out of an evaluation, in memory, without handles. One can describe a rule (queries
  about queries) but can't be one, since a pattern row is known by its handle and produced statements have none.
- So a program that wants a produced rule to run appends it; the next evaluation runs it. One evaluation never runs
  rules it produced itself, which keeps it finite and its answer single.

## Nets

(Decided) A **net** is a variable: a port with every edge out of it. The PCB analogy holds: a net is the connection,
an edge (trace) is one drawn line. Each net's set is **the answer for that net over its upstream cone only**; solving
the whole flow as one query would let a downstream Filter narrow what an upstream wire shows.

(Decided, 2026-12-12) **Several edges into one slot are the Or of their sets**, always. Today's "from the same node:
any; from different nodes: all must fire" was a holdover. Later: a small Or badge drawn above the slot when more than
one edge lands there, so it's visible. "All must fire" is an And node.

### What a net holds

Mark: "good enough", with the caveat that pairs may not be the only virtual items.

```
Net     = { ids: [ItemRef, ...], type: T, map?: Path }

ItemRef = "<uuid>"                                  a real item
        | { made: "<uuid>", of: [ItemRef | literal, ...] }   a virtual item: what would make it, from what

T       = { c: "<component uuid>" }                 a component (by UUID, never by name)
        | { pair: [T, T] }                          whole-whole, ordered
        | { part: [T, T], by: Path }                whole ▹ part; by goes from the whole to the part
        | { and: [T, ...] } | { or: [T, ...] }

Path    = [Step, ...]
Step    = { attr: "<uuid>" } | { attr: "<uuid>", inverse: true }    a stored or derived attribute
```

- **Values never ride on a net.** A `map` (the mapping riding on a wire) and a `▹`'s `by` are paths; the evaluator
  answers them from statements. A Recode's or StringFormat's output is a derived attribute (a rule's head), so `map`
  is always a path.
- **`T` and `ItemRef` both mention pairs at different levels.** `{pair: [T, T]}` is the kind of thing each unit is;
  `{made: FlowMPair, of: [a, b]}` is one particular pair that has no UUID yet. A minted pair is a plain UUID on a net
  of type `{pair: …}`.
- **Showing a type**: the text comes from `T`, with names looked up for display:
  `{part: [{c: ⟨ResearchPaper⟩}, {c: ⟨SocialPresenceMeasure⟩}], by: [{attr: ⟨N17's call⟩}]}` shows as
  "ResearchPaper ▹ SocialPresenceMeasure (by N17)". The path alone can't give the components; the type alone can't
  give the "by". Both are kept.
- **A node's current call is resolved when the net is computed.** (Proposed; this replaces the `current` step of the
  first draft.) Nets are recomputed from the current statements every time, so a path can name the call UUID directly.
  Before a node's first call exists, its paths lead nowhere and its items show up as needed.
- Fixes this implies: `compType` puts component names in `c` today (`web/flow.html` `compType`); it becomes the UUID.

Example values, from the example project (`sereno-table4`); model answers are illustrative:

| wire | net |
|---|---|
| e1: P1.papers → N1 | `{ids: [1dc33bed, 06de7be7, 28fb4fd3, … 65], type: {c: ⟨ResearchPaper⟩}}` |
| e_output: N1.yes → N6 | `{ids: [28fb4fd3, …], type: {c: ⟨ResearchPaper⟩}}` |
| e_x2: V1.text → X1 | `{ids: [… 65], type: {c: ⟨RP⟩}, map: [{attr: ⟨theCollaborationSpace⟩}]}` |
| e_x1: N2.value → X1 | `{ids: [28fb4fd3, …], type: {c: ⟨RP⟩}, map: [{attr: ⟨N2's call⟩}]}` |
| N6.answered (many answers) | `{ids: [d:7a1e, d:91c0, …], type: {part: [{c: ⟨RP⟩}, {c: ⟨OutputDevice⟩}], by: [{attr: ⟨N6's call⟩}]}}` |
| a Join of N1.yes with itself | `{ids: [{made: ⟨FlowMPair⟩, of: [28fb4fd3, 06de7be7]}, …], type: {pair: [{c: ⟨RP⟩}, {c: ⟨RP⟩}]}}` |

### Type rules per node kind

Each kind gives its output types from its input types and settings (Proposed shape; this is the per-kind type table
in Mark's notes, `-Inbox/FlowM node types.md`, made into rules):

- Papers, Items by component: `{c: component}`. A Sheet's own rows: `{c: its component}`.
- A gate (yes/no, choice option, Filter pass/fail, Set): its input type. Set operations drop `map`.
- A question's value port: its input type, with `map: [{attr: its call}]` (or the Writes attribute).
- A many-answer extraction's `answered` and `field=value` ports: `{part: [in, {c: its item component}], by: [{attr: its call}]}`.
- Join: `{pair: [a, b]}`. And: `{and: …}` simplified. Or (and several edges into a slot): `{or: …}`.
- Follow along A: the component A points to, refined from the data; along theFirst/theNext of pairs: that side.
- Attribute: its input type with `map: [path]`.

### Virtual items

A virtual item is a **term**, not a handle: it names what would make it and from what. ("Term" as in Prolog: a
compound term, a name applied to arguments, such as `pair(a, b)`. Two terms are the same exactly when the name and the
arguments are the same. Plain Datalog has only constants and variables; compound terms are the one extension used
here, and only nodes and rules build them, from the finite sets upstream, so evaluation still ends.) It lives only in memory; the
store refuses it (a write must mint first). It can't be mistaken for a handle because it isn't a UUID string. It is
needed because the page reevaluates on every edit, and a virtual pair has to stay the same item across reevaluations
(the focused item, a half-typed answer, Limit's seeded order, which hashes ids).

When the first statement about it is written, it gets a random UUID, after a lookup for an existing item made the same
way (for a pair: the FlowMPair with the same theFirst and theNext). `made` names whatever its identity rule belongs to:
FlowMPair (any Join making the same pair means the same item) or a node (something only that node makes).

What exists today, and what each becomes (the old forms, with the term that covers each):

| today | where | becomes |
|---|---|---|
| `"a~b"`, and `"(a~b)~c"` for a pair of a virtual pair | `pairIdOf`, `splitPair` (flow.html) | `{made: FlowMPair, of: [a, b]}`, nested |
| `"first~next"` in a run request's asks | `execute.py` | the same term (in the page, now) |
| `"a~b"` keys in `manual/answers` | the editing copy, **saved to disk** | goes: a stored derived id breaks "no derived handles". The editing copy is dropped, or keyed only in memory |
| `` `${x}:#${i}` `` for a part with no id | `partsAt` | `{made: ⟨the extraction node⟩, of: [x, i]}` if old answers still need it; else dropped |
| `"attr:<node>/<column>"`, a Sheet column not minted yet | `wireMapping`, `virtualMapping` | `{made: ⟨the Sheet node⟩, of: ["column", c]}`, an attribute term |
| "a new thing named X" (Writes, options, a Sheet's component before its first row) | `ensureTerms`, `calls.named_attr`, `calls._term` | `{made: ⟨the node⟩, of: [role]}` until minted |
| a derived statement (`aResult of Q is X`) | (new) | `{made: ⟨rule⟩, of: [matched handles]}` |

Open: other virtual items as they come up (a group in a pivot, `Set[V]`).

## Planning a run

(See `flowm-plan-proposed.pdf`.) The rules stay as decided in `edge-grammar.md` ("Items only, and what a run is"); what
changes is that they're rules, and that the page does all of it.

1. **The run's scope**: the nodes asked for, closed upward, optionally narrowed at a source.
2. **Evaluate the nets** in that scope from the current statements.
3. **Needs** (a rule per question kind, Proposed): an item on an Ask's input that has no answer from the Ask's current
   call that read the same text (`theInputDigest`). The run mode changes the rule: `performed` (as said), `missing`
   (no value in the Writes attribute), `force` (every item).
4. **Hold and ride**: an Ask below one still waiting asks nothing this round; a Jev question on the same text may ride
   along on a call made anyway, never causing one. Embed waits until nothing above it can change.
5. **Group into calls** by (family, model, item, digest): every Jev question on one text in one Jev call, every
   extraction on one text in one extraction call.
6. **Call the services**; append the answers; evaluate again. The run ends when a round has no needs.

This replaces `askRoundOf`, `askScope`, `answeredWith` (flow.html) and `execute.plan` (Python), which duplicate each
other today. A call's identity (`nodeSig`/`ASKED_WITH` in the page, `runner.sig` in Python) becomes one definition.

## One node

(See `flowm-node-proposed.pdf`.) For each node:

1. The edges into each slot → the Or of their nets.
2. The node's statements (its kind, settings, current call) and its kind's rules → the type of each output port.
3. The kind's rules over the input nets and the statements → each output port's net.
4. Whatever the rules read and didn't find, for a node that fills it → a need (to the planner).
5. Cue rules over each output net's type and map → named cues (Tether, Twist, Lanes, Turns, Ribbon, Stripes, and hue
   assignments) → the page's renderer for each cue draws it.

A node whose kind is a composition of other nodes (a group) is the same: its rules are its inner nodes' rules, with
the inner nets hidden and the slots and ports on its boundary exposed. Lifting an inner control to the group is a
statement saying which inner setting the group's control sets. (Proposed)

## Inventory: what moves out of code

Every row is a place where code decides a meaning today. Each phase ticks the rows it moves, and a row is done only
when the code path is deleted, not when a rule exists beside it.

| area | today | becomes |
|---|---|---|
| Validity | `store.read_current`, `store.current(nil=)`; the Trunky set node's states (`trunky_sets.py`, `tsLoad`) | current-view rules |
| Scope | `store.project_statements` walk; `theDataProtection`/`theRequiredProtection` (`lookup.py`); protected sets hidden (`trunky_sets.py`); per-node universes (planned) | server: sets a project may read; page: scope rules |
| Rules that write | `rewrite.py` (ExternalIDRule, `aRewriting`); Writes (`calls.sync_named`); Reverse (`reverseChanges`); `papers.cited_to_items` | materialized rules |
| Reach | `evalSets`/`inOf`/`out` branches; `SET_UNION`/`SET_ALONE`/`SET_NONE`; `setMeet`/`setMinus` through `biggerOf`; `limitSet`, `limitOrder` (seeded); `matchOut`; `ownIds`; `partsAt` | node kinds' rules over nets |
| Ports | `portTest` (threshold, options, `/^not stated/`, "any" for many answers, Sheet cells, Map, Filter); `portsOf`; `answerFires` (LIBK) | port rules |
| Values | `edgeValue`; `ansOf`/`answerOf`; `answersFromStatements` and `answers.py`; `manual/answers`; StringFormat paths `{a\|b}` (`fillSlot`, `formatText`); Calculate (`calcParse`, `calcEval`); Recode (`mapPick`); Filter (`filterTest`, `argOn`); Attribute paths; `sources.py` texts | derived attributes and paths; builtins for strings, numbers, dates |
| Types | `wireType`, `passType`, `typeOr`, `followType`, `setType`, `attrTargetType`, `compType` (names) | type rules |
| Cues | `typeColor`, `grainColor` (`GRAIN_PIN` names one project's attribute, `aCoPresenceMeasure`), `mapColors`, `wireMapping`, `virtualMapping`, the cue choice in `drawType`, `edgeGrain`, `unitHtml` | cue rules; renderers stay code |
| Labels | `tagLetters`, `itemTag` (P3.2, P3→P7), `itemTitle`, `pairLabel`, `grainName`, `libTitle` | label rules |
| Planning | `askRoundOf`, `askScope`, `answeredWith`, `askTexts`, `askInput`, `itemAskText`, `embedTexts`, `ROUNDS`; `execute.plan`; `nodeSig`/`ASKED_WITH` and `runner.sig`; `calls.call_for` (a new call when wording changes) | need rules, one call identity |
| Flow | `flows/flow` JSON; route points (`thru`, `routes.py`); slots (`slotsOf`, `slotOf`); link groups; `flows/additions`; `history/`; `terms` bookkeeping (`ensureTerms`, `renameTerms`) | flow statements |
| Libraries | about 40 LIBK hooks; `libIds`, `libType`, `libText` and the other accessors | a library contributes rules, builtins, services and renderers |
| Kinds | `kinds.py` holds wording only; behavior is the `kind ===` branches (about 230 in flow.html) | a kind is rules (or a composition of other kinds) plus a renderer |

Primitives that stay code: the matcher (join, negation, fixpoint), builtins (string building, comparison, dates,
numbers), ordering and aggregates, the service calls, and the renderers.

## What changed from the handoff

- **The duplication it targets is gone.** `runner.reach()`/`passes()` no longer exist: since refactor step 5 the page
  alone evaluates and `execute.py` only makes calls. What's duplicated now is page ↔ `answers.py`, `askRoundOf` ↔
  `execute.plan`, `nodeSig` ↔ `runner.sig`.
- **Where it runs**: the handoff put a Python evaluator on the server. Now the page evaluates, plans and executes, and
  services make the calls.
- **The parity check** is against the page's `evalSets`, with `tools/snapshot.py` (every node's and port's set across
  all projects), not `runner.reach()`.
- **`papers(?x) :- anInclusion REVIEW` is out of date**: there is no universe. Sets start at Items by component,
  Single item, a Sheet's rows, CSV sheet, the Trunky set node, a search, and a library's `ids`.
- **The current view was an input to the handoff**; now it is rules.
- **Derived handles (UUID5) are out**: terms in memory, random UUIDs when written.
- **"Page-only kinds become rules once rows are items"**: rows are already items.
- **Not in the handoff**: scope and protection, types and cues, Writes, run modes, lookup slots, rewriting rules, the
  CSV sheet, Canvas, Reverse, Calculate, Recode's value ports, Filter's `argOn`, virtual pairs' theFirst/theNext, and
  the `FlowMNodeKind` items that already exist (`kinds.py`), which `theNodeKind` can point to.
- Its vocabulary for the flow (`aNode`, `theNodeKind`, wires with `theSource`/`thePort`/`theTarget`/`theSlot`) still
  fits, with "wire" read as edge; a net is computed, not stored.

## Phases (Proposed)

1. **Evaluator** (`web/tql.js`, generic): raw rows in; rules with negation and builtins; stratification check with
   clear errors; semi-naive fixpoint; terms for virtual items and derived statements. Tests in Node on hand-made
   statement sets: a replacement chain, each layering violation, a virtual pair minted later.
2. **Validity as rules**: the current view's rules; parity with `store.read_current` on copies of every project's sets.
3. **Nets, types and ports**: compile `flows/flow` into nets and each kind's rules; parity with `evalSets` and
   `wireType` through `tools/snapshot.py` on a copy of the live data. Differences are listed for Mark, not settled
   silently.
4. **The page reads the evaluator**: delete the inventory's Reach, Ports, Values and Types code; then Cues and Labels
   as rules, with the renderers kept.
5. **Planning and services**: need rules; the model service (from `runner.py`); the page makes the calls and appends
   the answers; delete `execute.py`'s planning and `answers.py`. Real calls only on one or two items, with Mark's OK.
6. **The flow as statements**: a converter on a copy; the page saves by appending; additions, history and linked
   nodes rethought (Open questions 2–4).
7. **Later**: kinds as compositions; groups and lifted controls; rules as pattern statements for queries about flows;
   counting and totals.

## Open questions

1. **The statements protocol.** Decided in outline, 2026-12-12: access control is the storage service's; requests and
   answers are statement sets; it's modular. Mark: "I imagine sending a request to the server with a Trunky
   statement, getting back the sets and descriptions, and then requesting certain sets as useful. That would be
   starting from scratch. If a new project is opening, then either it's got locally saved data or it's got an explicit
   list of sets to load or it can just go through the regular process and ask specifically about a project."
   Open: the request vocabulary (a request is a query, so it can be a rule: "the sets I may read about project P").
2. ~~Layout~~ Decided 2026-12-12: stays out of Trunky (changes a lot, no history).
3. **Which set** flow statements go to. Tied to "which set each write goes to", on hold in edge-grammar.md.
4. **Concurrent edits**: once saves are appends, two devices replacing one statement fork it. Mark, 2026-12-12: stays
   as it is for now (the server refuses a stale save); not getting into it yet.
5. **Reader-chosen replacements** as an input to the current view, and the chain case (s1→s2→s3 with s3 out of view).
6. ~~Variables~~ Decided 2026-12-12: explicit, items tagged as variables (One set).
7. ~~Terms~~ Decided 2026-12-12 ("Yes, definitely"): terms for virtual items are within "no derived handles".
8. **Old results** of an extraction: their type (open in edge-grammar.md).
9. ~~A run without a page~~ Decided 2026-12-12: plan for a headless page; an agent can start a headless browser.
   Mark: "I'm hoping the system can be interoperable enough that adding agents is really easy."
10. ~~Quoting patterns~~ Decided 2026-12-12: no quoting; variables are tagged and filtered out of the believed-true
   view (One set).
11. ~~"Until selected"~~ Decided 2026-12-12: "In my default configuration, anything spending money requires a run
   button, but that configuration should be within Trunky statements and should be something that can edit." Per-node
   overrides as well as per-kind: yes.

# Refactor plan

Status: proposed, 2026-12-04. Branch `trunky-facts` (worktree `~/flowm-trunky`). Design: `edge-grammar.md`,
`trunky-vocabulary.md`.

## The check

- `~/flowm-snapshots/data-2026-12-04`: a frozen copy of the data (no PDFs, history or queued runs).
- `~/flowm-snapshots/before`: what reaches every node and wire in all eight projects, from master's code on that copy
  (`tools/snapshot.py`). Stable across runs.
- After each step: take a snapshot from the branch on the same copy (migrated, once the data moves) and `compare`.
  Every difference is either a bug or a decision already written down (for example, option-field ports carry items,
  not papers). Differences that are decisions get listed in this file as they're accepted.
- `tests/smoke.py` keeps passing.

## Order: evaluator first, data second

Each step leaves a FlowM that works, so the snapshot can check it.

1. **The set evaluator in the page, on today's data.** A new section of flow.html: for each wire, a set of item ids
   plus at most one mapping, computed per node kind from its input sets. Item ids are what the data already has:
   paper ids, Sheet row keys, extraction item ids, pair ids. Mappings read today's results and answers. The old
   `reaches()`/`arrowFires()` stay, and a probe compares the two on every project until they agree (or differ only by
   decision). Nothing visible changes.
2. **The page uses the evaluator.** Chips, counts, boards, Cluster, Plot and Sheets read wire sets; `reaches()`,
   `arrowFires()`, `edgeGrain()`, `unitOf()` and `rowUnits()` go. The type of each wire is inferred here (the grammar),
   ready for drawing.
3. **Statements in the browser.** A server endpoint serves the project's current statements (after replacements,
   errata and removals) and one appends statements (provenance and lock on the server, as `store.write` does). The
   vocabulary from `trunky-vocabulary.md` is minted, on the copy first.
4. **Data moves into statements.** A migration, run on the frozen copy first, then (with your OK) on the live data:
   Manual answers, board items, Sheet rows and cells, Jev answers (noul, and choice as JevChoiceCall), extraction
   results not already written by `calls.py`. The evaluator's mappings switch from JSON to statements, and the page
   writes statements instead of `manual/answers`. The snapshot compares the migrated copy against `before`.
5. **The runner becomes an executor.** The page works out each round and sends exact (item, call) lists; the server
   groups them (same item, text and model in one call), makes the calls and writes answers as statements. Rounds
   continue from the page; with no page open, a run waits between rounds. `reach()`/`passes()` in runner.py go.
6. **The new UI.** Wire drawing from the inferred types (twist, split, alternate, Tether, the mapping ribbon). Node
   renames and merges (Items, Item, Set with an op, StringFormat, Recode, Calculate, Ask). Sheets as a Trunky editor.
   New / fork / select for a node's attribute; "new thing named X" turning into "existing thing named X" after the
   first run.
7. **The papers library.** Papers, Full text, OpenAlex data, Citations, OpenAlex search and Citation list move to their
   own section of the menu and code; nothing in the core mentions papers.

Then: `docs/nodes.md`, `docs/data.md` and AGENTS.md updated; linked nodes checked; merged to master with your OK.

## Progress

- **Step 1** (ef48385): `evalSets()` beside the old rules; matched `before` everywhere.
- **Step 2** (2323f1b, 01732d1, and the types commit): the page reads only the evaluator. `reaches()`, `arrowFires()`,
  `mapValues()`, `filterOk()`, `pidOf()` and the old `limitKeep()` are gone; a wire's items and rows are worked out from
  the sets upstream (`itemsOn()`, `rowUnits()` read them); each wire has a grammar type (`wireType()`: component, `▹`,
  `×`), and `edgeGrain()` is a view of it for drawing. Same sets, card text and wires as master on all eight projects.
  - `before` is master plus the Map card fix (f757a3f): master itself crashed drawing any project with a Map node.
- **Step 3**: `GET /api/statements` serves what a project's page needs (everything reachable from its review item and
  its FlowM nodes, without provenance, each statement once: 0.1 to 1.6 MB per project); `POST /api/statements` appends
  to the project's set with one ProvenanceInfo per batch, validating ids. The page loads them (`loadStatements()`,
  refetched only when the store's version changes) and can write (`writeStatements()`); nothing reads them yet.
  `flowm/vocab.py` holds the new terms' ids and writes the vocabulary (`python3 -m flowm.vocab --write`, rerunnable):
  tried on a scratch copy of the frozen data; the live data gets it with step 4's migration.
- **Step 4a**: `tools/migrate.py` moves what people entered (Manual answers, board sorting, Sheet rows and cells, Match
  links) into statements, on a copy only (it refuses the live folder); `migrate.py check` reads them back and compares
  with `manual/answers`: every answer the same on all eight projects, and a rerun writes nothing. Choices made:
  - A node's Trunky ids go in one field, `terms` (`{attr, options: {name: item}, columns: {column: attr}, component,
    rows: {row key: item}}`). A key that is already a UUID is the item itself; new rows use their item id as their key.
  - **Linked copies share their attributes** (Mark, 2026-12-04): the first copy in a link group mints the terms, the
    others take the same ones (and say `aDefinedTerm` too); an answer given in both projects is written once. `terms` is
    a setting linked copies compare and copy; a copy without terms takes its group's before minting; Copy here keeps
    them. Readers place only the project's own papers, their parts, Sheet rows and pairs. No answers disagreed.
    - Accepted differences: an answer given in one project shows in the other where the paper is in both (three-body
      M4 waits on 37, not 38); the link dot for "new answers" there goes away (one attribute, nothing to take).
  - **A Sheet column named `theName` is Trunky's theName** (Mark, 2026-12-04): used, not defined (no `aDefinedTerm`),
    so the rows are named by it. Readers keep a Sheet's columns to its own rows (theName is about everything). Later:
    renaming a column must never rename an attribute the node doesn't define.
  - `aDefinedTerm` (new) links a FlowMNode to the attributes and component it defines.
  - Each answer is recorded at the time it was given, with a note naming who and where (Trunky's ProvenanceInfo has no
    "who" term). `store.write` takes `recorded=` for this, and shares a ProvenanceInfo between batches with the same note
    to the same set recorded within 10 minutes of it (Mark, 2026-12-04): the migration makes 446 instead of 1,015.
  - Yes/no answers are option items (yes, no), like choices. An answer that is no longer one of the options stays text.
  - Sheet cells keyed by a pair of rows (from a row join, `a~b`) are about a FlowMPair of the two row items.
  - Not moved: Full text answers (PDFs on file; step 7) and answers of deleted nodes (they stay in the JSON).
  - Accepted difference: Attribute cards now list the migrated answer attributes their papers have (e.g. ismar's V1:
    "Technical Novelty · 11 of 216").
  - `theDescription` columns (two paug-meta Sheets) are Trunky's theDescription too (Mark, 2026-12-04). paug-meta's
    `theTiming` is not: the only theTiming is a field calls.py minted by name for an ismar extraction (when a measure was
    collected), with no description; it stays a new attribute.
- **Steps 4b and 4c** (together: reading from statements while still writing JSON would lose new answers): a node with
  `terms` reads its answers from statements (`answersFromStatements()` in the page, `flowm/answers.py` for the runner and
  `/api/peer`), and `saveManual()` writes what changed since that read (`syncAnswers()`): a changed value is a new
  statement plus `aReplacement`; a cleared one gets `theRemovalTime`; a several-valued column or Match adds and removes
  values; a node's first answer, a new option, column or row mints its terms. A Manual answer's note is `aNote` of its
  statement. Full text answers stay in `manual/answers`; a node with terms keeps its old entry there untouched.
  - Checked: the migrated copy gives the same snapshot as before reading from statements, and still does with the moved
    entries deleted from `manual/answers`; a headless write test (board change and clear, a text answer with a note,
    Sheet cells, a fresh node's first answer, a board item, a Match link removed, rows added and deleted, a reference
    cell) reads back the same in a fresh page and in the runner's reader. Unmigrated data still matches `before`.
  - New rows take a UUID as their id (the row is that item). Undo never undoes `terms`; Copy here drops them.
  - Removal times are the server's (a phone's clock can run ahead), and `store.current()` reads again when a pending
    removal time passes (its cache didn't).
  - Later: renaming an option makes a new option item today; renames as `theName` replacements (options, columns, a
    node's title) come with step 6. Two devices answering the same thing at once: the last write wins, as before.
- **Step 4d**: stored model answers become statements too. `calls.py` gains Jev calls (`jev_call_for`, `record_jev`):
  JevNoulCall `<call> of <item> is <probability>`; JevChoiceCall with a JevChoiceCallChoice per option, each option's
  probability under its choice, and `<call> of <item> is <best choice>`; asked again, earlier answers end. The runner
  writes fresh Jev answers this way (beside runs/latest, as it already did for extractions). `migrate.py results` moves
  what runs/latest holds (Jev answers, per item too, and extraction answers from before calls.py, whose items get ids),
  recorded when each paper ran; `migrate.py check-results` reads every one back: all the same. runs/latest is left as it
  is: the page reads it until step 5.
  - `calls.py` names FlowM's own terms by id (`KNOWN`), not by name: the theInputText rename broke it otherwise.
    Components and fields people name are still found by name (open item: minting by name). A many-answer extraction
    that names no component gets one of its own, unnamed, kept across its calls (no shared ExtractedItem).
  - Removal times are compared as moments (they came with different offsets).
  - Accepted difference: Attribute cards list the Jev calls papers now have, by id prefix as extraction calls already
    were on master. Labeling a call by its node belongs with step 6.
  - **Identical calls are the same call** (Mark, 2026-12-04), in any node of any project: `call_for` and `jev_call_for`
    look for an existing call with the same definition before minting, and the node lists it (`aCall`). 12 of the 19
    calls are shared between three-body-problem and triads-xr; their answers are written once.
  - For step 5: the call logic stays as calls.py has it (theCurrentCall: the call the node's text makes now, reusing an
    earlier one if the text goes back to it; theLastRunCall: the one last asked). A paper not yet asked with the current
    call shows its earlier call's answer, marked stale, as today. The runner should reuse an answer a shared call already
    has, whichever project asked it (today it reuses only its own runs/latest).
  - Kept as today, to change in step 6 with the new drawing: an Or (and other union nodes) passes papers, not the items
    that came in; under the grammar its type would be `T or T`. `unitOf()` (the card's unit label) is unchanged.

- **Step 5a**: the page reads model answers from statements (`resultsFromStatements()`): for each Jev or extraction node
  with calls, each paper shows the answer of the call written last about it or its parts; it's stale when that call's
  definition (`callKey()`, as calls.py's `call_def`) isn't the one the node's text makes now (`nodeCallKey()`, as
  `node_def`); an extraction's other calls are its "old" answers. Per-item answers come back in the order written; a pair
  item's text still comes from runs/latest (it's computed, not answered). A node with no calls keeps runs/latest's.
  - An extraction that found nothing now writes Trunky's nil UUID (`<call> of <paper> is nil`): calls.py for new runs,
    `migrate.py results` for stored ones (one, in ismar). `store.current()` drops nil unless asked (`nil=True`); the
    page's statements keep it, and include everything under the project's calls.
  - Checked on the migrated copy: same snapshot as reading runs/latest, except the extraction items moved by the
    migration (they have ids now), which also makes triads-xr's M5 board show its 2 items (master skipped items with no
    id). Write test and smoke test pass.

- **Step 5b**: `flowm/execute.py` makes exactly the calls a request lists (`asks`: node, entity, paper, and the paper
  text to read or the exact text the page assembled; `rider` for an ask that may only share a call being made). It
  skips an ask whose node's current call already has an answer about the entity that read the same text, groups the
  rest by entity, text and model (one Jev call, one extraction call), drops groups only riders would make, and writes
  answers through calls.py. The server runs it for a request with `asks`, and passes `run`/`round` and its summary
  (`done`: calls, cost, skipped, errors) to `runs/status`, for the page to plan the next round.
  - `theInputDigest` (new term) goes on each answer statement: the SHA-1 of the text the call read (12 hex digits, as
    runs/latest's inputHash). An answer without one (from before digests) counts as current for its call. `migrate.py
    results` carries inputHash over. Per-item answers had one hash for all of a paper's items: the migration rebuilds
    that joined text from the items runs/latest holds; if the hash matches, each answer gets the digest of the text the
    page sends for its item now (`new_state`, as `itemState()`), else a digest no text has (stale). All 309 were
    current, and a planned run asks none of them again.
  - On a shared call, the more recent answer stands (triads-xr asked two papers after their abstracts changed;
    three-body-problem's older answers were moved first and now end).
  - Checked, no calls: for every stored answer that read a paper's text (three-body 209, triads 61, ismar 8,
    human-duplex 7), the executor skips it. Real calls on a copy: two (one Jev call for two questions, one extraction),
    $0.00008; the same asks again make none.

- **Step 5c**: the page plans runs (`askRound()`): for each paper in the run, every question in scope that the paper
  reaches gets an ask with the text it reads (paper text by name; a Concatenate node's joined answers, an Attribute
  node's values, each answer's state, built as the runner built them, so their digests match); Jev questions on the
  paper's text it doesn't reach ride along. An ask whose text depends on a question still to be asked (or a reached
  question below one, whose gate may change) waits for a later round. Each round goes to the executor; when its status
  comes back done, the page reads the new statements and plans the next round, until one has nothing new (at most 8).
  `runs/plan` (written by the page) holds the run between rounds, so any open page continues it; with none open, it
  waits.
  - **A call's input says what its question reads** (calls.py `input_desc`, `inputDesc()` in the page): the paper text
    (the Input field, as before), `the attribute <id>`, `each answer`, or, for a Concatenate or Fill node's text,
    `concatenated at <project>/<node>`. three-body-problem's N18 reads an Attribute node (theAbstract) while triads-xr's
    reads the title and abstract: they had one shared call, so each project's answers replaced the other's.
  - Checked, no calls: planning a whole run on each migrated project, the executor would ask only what was never asked
    (one new paper, and triads-xr's N19 extraction, never run). Same snapshot as `before` but the accepted differences.
    Real calls on a copy, one paper of triads-xr, every node: round 1 one Jev call (N1, N18, with N3 and N5 riding)
    and N19; round 2 the four extractions N1's answer let through, in one call; round 3 nothing: 3 calls, $0.00045.

- **Step 5d**: the runner no longer plans. A round can also list work that isn't a question (`derive`): Pairs (the page
  says which papers pair up, once nothing above the Pairs node can change for any paper; the server mints the pair
  items), Fill (the server fills the template from the store's values, and keeps the template with the result so the
  page can tell when it changed) and Embed (the page says what each paper's units read; the server embeds them and
  writes the similarity doc). Results go into runs/latest as before, which the page reloads before planning a round.
  `runner.py` keeps only the calls (`jev_round`, `extract_round`), `text_of`, and the old signature for the migration;
  `reach()`, `passes()` and its planning loop are gone. A run request without asks (an agent's) waits in `runs/status`
  ("waiting for a page") until an open page plans it.
  - Checked: the same snapshot as before; planning a whole run on each project lists the same asks; a whole run of
    ismar-2026 refills its 17 papers' pair texts (identical) and redoes E1 from cached vectors: no calls.

- **Timing** (real time, headless Chrome without its virtual clock, a copy): a one-paper run of triads-xr, every
  node, took 15 s for two rounds and three calls. Each round on the server took 5 to 7 s (a Jev call 0.4 s, an
  extraction 2 s, the rest starting Python and writing); the page saw a round finish 1.4 to 2.2 s later (the 2 s status
  poll) and reloaded statements in 0.5 to 0.8 s. Planning a whole run of ismar-2026 (216 papers) takes 0.16 s.
  `planTimes` in the page keeps these per round.

- **Step 6a**: wires are drawn from their type (`drawType()`): a component is a plain wire in its color; `×` twisted
  strands; `▹` Tether (the part's wire, a hairline of each whole beside it, nearest first); `and` lanes and `or` long
  turns (drawn, though no rule makes those types yet). A wire carrying a mapping (`wireMapping()`: an answer, a Sheet
  column, an attribute, a Rank's order, OpenAlex data) gets a ribbon under it, in a hue of its own: the same mapping,
  the same hue, given out per flow in wire order from the hues no component uses (no greens or blues). Screenshots in
  `wire-cues/built/`. The snapshot differs only in how wires are drawn.

- **Step 6b**: the node table's names, as a layer over today's kinds: Ask (yes/no, choice or extraction, picked on the
  card), Set (and/or, picked on the card; the rows-only Set is "Set (rows)" until Set works on any items), StringFormat
  (Concatenate; Fill is "StringFormat (pairs)"), Recode (Map), Calculate (Rank), Join (pairs: "Join (pairs)"), Link
  (Match), Note (Sketch). The menus offer one Ask and one Set. Switching a setting fills in what the new kind needs (a
  choice's options, an extraction's fields, the model and input defaults when going between Jev and extraction) and
  drops wires from ports the new kind hasn't (undo brings them back). The kind strings underneath are unchanged, so
  the planner, the store and linked copies are too. The snapshot differs only in the card labels.
  - Still to do in step 6: Set on any items (minus included), Items and Item, StringFormat as one template-based kind,
    Calculate with its own formula, Join making pairs virtual until something is said about one (today every pair is
    minted when Pairs runs), Link beyond extractions' old results, new / fork / select for a node's attribute, and
    renames as `theName` replacements.

- **Step 6c**: Calculate takes a formula over the values wired in, by code (`N3 * (N5.synchronous + N5.both)`;
  `+ − × ÷`, parentheses, `min max log abs`), parsed by the page (`calcParse`, no eval). A bare code is what its wires
  carry; `N5.option` / `N3.no` pick one value; a Manual, extraction, Attribute or Recode value counts as a number. No
  formula means the old Rank product, shown as the field's placeholder; on every project the scores are unchanged.
  Per-item scoring takes the item's answers and falls back to the paper's. Names decided: Items → "Items by
  component", Item → "Single item".

- **Step 6d**: Items by component (`items`, IC) and Single item (`item`, SI). Items by component sends every item of
  one component in the project's statements; Single item sends one item, found by name (or first text) or pasted as a
  UUID. Their items travel as rows do (`{sid: the node, key: the item}`, type `C` with the component's name), so Filter,
  Set (rows), Join, Limit, Sheets and Manual boards take them unchanged; their columns are the attributes the items
  have, read-only (`sheetCols()`, `itemCells()`), each a column port with a ribbon of that attribute. Answers given
  about them are statements about the items themselves; a board's answers come back under the node they came from
  (`itemSrcsAbove()` on the page, `answers.item_sources_above()` for `/api/peer`). Questions don't take them yet: rows
  never reach a model call (that is step 7's generic input). Tested by a round trip on a copy (board sorts and a Sheet
  cell on 60 co-presence measures, read back on the page and in Python); existing flows' snapshot is unchanged.

- **Course correction** (Mark, 2026-12-04): rereading the grammar, steps 1 to 6d departed from it. The evaluator's
  units are three kinds (a paper, a paper's item, a Sheet row), not item ids; 6d made a component's items pose as Sheet
  rows; Set and Ask got the table's names but not its meaning. The decisions that fix it are in `edge-grammar.md`,
  "Items only, and what a run is".
- **Step 6e (next)**: the evaluator on item ids only. Sources make sets (Papers is Items by component on
  ResearchPaper); a unit is an item id, with its whole for a part; Sheet rows are items of their component; answers
  are read per item from statements (no paper → node table); runs follow the run rule; runs/latest goes. 6d's rows
  shim and the uncommitted Set-on-any-units change are folded in. Checked with the snapshot, as every step.

- **Step 6e, stage 1**: `ansOf(node, item)`, every answer indexed by the item it is about (`buildAnswers()`, in
  `remerge()`): statements for nodes with calls (the last call's answer about each item), runs/latest for the rest (a
  per-item answer under its item), what people entered (manual/answers keys turned into items: a Sheet row key into its
  row's item, `a~b` into the pair's item, or that key while the pair is virtual). Built beside run.results: on all
  seven projects with answers, every answer agrees (`antest.py`). Set (the kind) now works on any units, minus
  included, and its picker offers and / or / minus.
  - Accepted difference: what "reaches" a Set node is its result, as for And and Or (paug-meta ST1: 2 rows, not the 8
    coming in); the wire out is unchanged.

- **Step 6e, stage 2**: a wire's set is worked out unit by unit. A node passes on the units that came in, each tested on
  its own answer (`ansOf`; a question asked of the whole answers for its parts), so items keep going through Or, And,
  Recode, Filter, Manual and questions; only nodes that make parts (a many-answer extraction, Link, Pairs, Fill, an
  Attribute over items) turn a unit into its parts (`makesParts()`). Concatenate groups by paper, so it passes on the
  wholes. A pass-through node's wire has the type of what comes in (`passType()`; several: `T or T`). A Sheet row on a
  wire is its item. The union of two wires keeps what each knew about a unit (Link's "came from").
  - Accepted differences (the papers each wire fires for are unchanged): option-field ports carry the items and the Or
    and Recode nodes below them pass them on (three-body and triads: s_output's ports, R nodes, T1); ismar's N17 (asked
    per pair) passes the pairs on its yes port; human-duplex's similarity wire carries the embedded items; M3 in
    three-body and triads now gets output devices, not papers (it has no answers).

- **Step 6e, stage 3a**: cards list units, not papers (`chipUnits()`, `chipFor(n, id, unit, passed)`): the items on the
  node's input set with their own answers, then answers asked ahead about items that didn't reach it (inactive); a gate
  lists what came in and marks what passed. Tags: P3 for a paper, P3.2 for its second part on the flow, P8→P32 for a
  pair, R4 for a row. `focusFor`/`detailFor` read one item, or the selected paper's parts on that card.
  `knownUnits()` (every unit on the flow, and the papers) and `paperNum()` support them.
  - Accepted: unreached papers no longer show as "–" chips (no universe); a per-item question shows a chip per item.
- **Step 6e, stage 3b**: wire viewers list the units a wire carries, each with the value riding on it, headed by the
  wire's type and its count ("23 Human Subjects Data Sources; 2 papers"); `edgeValue(e, src, id)` takes any item (an item
  on a wire of parts: its own value; a paper there: all its parts, as before), so its ten callers work for items too.
- **Step 6e, stage 3c**: a Manual lists the units on its input set (`boardUnits`, `manualQueue`), not papers that reach
  it; a queue fed items lists their papers, as before. The editing buffer (`manualAns`) keeps its shape: it is
  page-local, and the writer already turns it into statements about items. Same snapshot.
- **Step 6e, stage 4a**: pairs are virtual. The page makes them (`pairsOf()`: every ordered pair of the papers reaching
  a Pairs node, none with itself; its id is the existing FlowMPair item, else `first~next`), fills a Fill node's template
  from the statements (`fillOf()`, `fillSlot()`: the server's rules, names and values), and sends no Pairs or Fill work
  to the server. The executor finds or mints a pair's item when it writes the first answer about it. Checked on ismar:
  all 272 pair ids and texts and all 272 filled texts are identical to what the server made; a planned whole run still
  makes no calls there (three-body: 2, triads: N19 and one new paper, as before).
  - Not quite the grammar: the pair's definition is written just before the answer, in its own batch, not the same one.
- **Step 6e, stage 4b**: a run on selected papers is narrowed at its source (`narrowTo` in `askRound()`): the sets are
  worked out as if the Papers node sent only those, so a Limit or a ranking sees the narrowed input, and nothing outside
  it is asked (not even as a rider). Embed's similarities still cover every paper reaching it in the whole flow.
- **Step 6e, stage 4c**: items that aren't papers or their parts (a Sheet's rows, a component's items) pass through
  every node and reach Asks; the planner asks about each item itself (`entity` = its item, no paper), reading the
  column wired in, else all its columns (`itemAskText()`); question cards list them. Checked on a copy with one real
  Jev call (an Ask wired from paug-meta W3's rows): the answer is written about the row's item, the page reads it back
  through `ansOf`, its yes wire carries the row, and a second plan asks nothing. The snapshot changed in one place:
  paug-meta's Join → Sheet wire now carries its 7 pairs onto W6's input set (the card already showed them).
  - Small: such an answer's `input` label still says "title + abstract" (`buildAnswers()` assumes it).
- **Step 6e, stage 4d (checked, no change)**: the cap holds. With a Limit 3 put between Papers and N1 in three-body (in
  memory), a planned whole run asks each Ask about at most 3 items (the full-text questions 1, as their gates let
  through); the riders it lists on other papers can't make calls (the executor drops groups of riders alone).
- **Step 6e, stage 3d**: `run.results` is gone. Every reader goes through `ansOf(node, item)` or `resOf(item)` (every
  node's answer about one item, from the same index); `remerge()` only builds that index, and the per-paper builder
  (`resultsFromStatements`) is removed. Calculate scores the items on its input set: ismar K1, wired from N17's yes
  port, now scores the 2 pairs that pass it, not all 272 answered (same top pair and score). A dendrogram's colors read
  a board's answers per item. Otherwise the same snapshot.
- **Step 6e, stage 3e: a wire is ids and a type.** A set is `{ids, type, rows}`; nothing rides on an item. The ▹ in a
  type names its node (`by`), and `biggerOf(type, id)` finds the bigger item through that node's calls; `rowOf(type,
  id)` finds a row through the Sheet (or Items node) its type names; `itemOf(id)` is what an extraction's item or a
  pair says. Those are caches of lookups (statements, answers, the Sheet), keyed by id. The evaluator has no notion of
  a paper (no "paper" in its code): only nodes that make items start a set (a Sheet, an Items node, Follow, the Papers
  node, whose items come from `sourceIds()`), and a node with nothing wired in has nothing.
  - The planner goes through each Ask's input items (`askTexts(n, id)`); blocking is per node, not per paper (a
    question below one still being asked waits a round). Checked offline: a planned whole run makes the same calls as
    before on ismar (0), three-body (2) and triads (7 N19 full-text calls, and the new paper's two).
  - A Manual's queue lists its own items (a queue fed devices lists the devices). Pairs no longer pose as their first
    paper. An option port (`category=HHD`) carries only the parts with that value, not every part of a paper that has
    one. Part tags follow the extraction's order (P2.1 is P2's first device).
  - ismar E1 (Embed, nothing wired in) now has no items; the planner won't send it an empty derive. It needs the wire
    from Papers (stage 5).
  - Still rolling parts up into their bigger item, to decide: (StringFormat: done in 3f; Attribute: done in 3g) the embed doc keeps its units by paper (a pair by its first); a board's and a Link's
    editing buffers are keyed by the bigger item (looked up through the type).
- **Step 6e, stage 3f: roll-up through Follow, StringFormat per item.** Follow fed parts goes back up the ▹: each
  bigger item once, carrying its parts' values (`followVals()`; the value is what put it on the wire, through Filters,
  Limits, Sets and Ors: `valueWire()`). StringFormat passes items through one by one and reads a Follow slot as a list
  under the name of the node the values came from. Without rewiring, three-body's and triads' C3 now give M2 one card
  per measure; rewired through Follow (an additions item, since replaced by 3h's `rollup-c3-path.json`, applied on a
  copy with the server's own merge), C3's text is identical for every paper reaching M2, and M2's and X1's cards are
  unchanged. Live, that item is applied when the refactor is deployed, not before (master's code has no Follow up).
- **Step 6e, stage 3g: Attribute per item; union or intersection.** An Attribute gives an item only its own values
  (`attrValsFor` is `attrValsOf`): a question wired from an Attribute over parts asks about each part, an extraction too
  (`calls.py` agrees). No flow has an extraction there, so no signature changes. Cluster and Plot take the items of any
  input (union, default) or of every input (intersection), the `combine` setting: on three-body's X1 (measures and
  papers) intersection shows nothing; on human-duplex's Y1 it keeps 7 of 15 papers. Snapshot: only the new control.
- **Step 6e, stage 3h: calls named; Attribute reads its wire; Follow along a mapping.** `calls.py` names each new call
  ("aCoPresenceMeasure N17.3": multiplicity, what the values are, node code.call number; `migrate.py name-calls` names
  the 20 made before, on the copy). An Attribute lists and reads what the store says about the items on its input wire
  (`POST /api/attrs/of`, `/api/attr/of`: any items, no runs/latest), plus "whole by N17" on parts; it only reads.
  Follow takes an item-valued Attribute and passes on the items it points to, each once, carrying nothing; 3f's
  Follow (up) is gone. C3, rebuilt on a copy as N17 answers → Attribute (whole by N17) → Follow → Attribute
  (aCoPresenceMeasure N17.1 → theAnswerText) → C3, gives the same text for every paper (9 in three-body, 7 in triads)
  except the header line, which names the Attribute (V3) instead of N17. Snapshot: only Attribute menus and counts
  (now out of the items on their wire); planned runs make the same calls (0, 2, 9). Migration item:
  `tools/migrations/rollup-c3-path.json`.
- **Stage 5a–5c: runs/latest goes.** The papers come from GET `/api/papers` (the store's papers and their files) into
  `PAPERS`; the run log is `runs/log` (written by the executor: when, calls, cost, `itemRanAt` by item); `store/changed`
  is the signal to read statements and papers again (after a round, an upload, a paper added, statements posted).
  Answers come only from statements and Manual answers (runs/latest's results aren't read). Embed: a run's derive is
  `{node, units: [{id, text | source}]}`, which only fills the vector cache; the card and Dendrogram ask
  `/api/embed/sim` and `/api/dendro` with the items they read now, so nothing is stored and nothing is keyed by paper.
  Asks lose `paper`; a paper's own text ("title + abstract", "full text") is read for the ask's entity. Pairs and
  Fill derives are gone from the executor; the old `/api/attrs`, `/api/attr`, `/api/embeddings` are gone.
  `migrate.py run-log` starts runs/log from runs/latest (left on disk, unread). Snapshot: only Embed and Dendrogram
  cards (human-duplex: same similarities, now labeled by item, P14.4; ismar E1: nothing wired in, so nothing).
  Planned runs make the same calls (0, 2, 9, and human-duplex 0; its Embed's 20 texts are all cached).
- **Stage 5d: types from the store.** No hardcoded paper type: the papers library's nodes give their papers' own
  component (`libType()`: what the papers' aComponent statements say, ResearchPaper); an extraction's parts are parts
  of whatever it was asked about (`passType(src) ▹ C`), a Pairs node pairs whatever comes in, and a node with nothing
  wired in is Item. The card's unit label is its type, written as the type cue writes it (`unitHtml`), not "paper ×
  X". Snapshot: only card labels (ResearchPaper ▹ ConversationalMetric where it said paper × ConversationalMetric).
- **Stage 5e, step 1: a row is its item.** A Sheet's row id is its item; older flows' short keys (`terms.rows`) are
  turned into items when the page loads a flow (`rowsAsItems`, which also rekeys a board's positions), and the next
  save writes them. `flowm/answers.py` reads both, so no migration is needed. Snapshot: same ids everywhere.
- **Stage 5e, step 2: no row type.** A Sheet's own rows are items of its component (type: the component's name, as
  the store says); an Items node's are of the component picked. No row type, no `rows` flag on sets, no `rowOf`.
  Filter has one body: it tests a wire's value or one of the items' own attributes (`itemAttrs`, `attrValsAt`: a
  Sheet's cells as typed, else the store). Follow without an Attribute follows an item-valued attribute picked on the
  card; Join pairs any items whose picked attributes agree and now carries pair ids (it passed its input rows through
  before: JN1 6+1 rows -> 4 pairs, which W6 already listed). A Sheet lists its own rows or whatever comes in, with the
  columns of the Sheets those items are rows of. A Manual sorting rows or an Items node's items keeps each answer under
  the item (it nested them under the Sheet or node: same statements, flat buffer; answers.py too). An Ask with the
  built-in paper input reads any other item as its Sheet row's columns, else its attributes. Pair text names its two
  items whatever they are. Fixed on the way: "+ row" did nothing on this branch since 4b (a comment swallowed it).
  Checked: snapshot ids identical except JN1; planned calls 0/2/9/0; a save round trip on a copy (rows stored by
  item, no terms.rows, a typed cell is one statement about the row's item, nothing else rewritten).
- **Stage 5e, step 3: tags per component.** An item's tag is a letter for its component, the first letter of the
  name's last word (P for ResearchPaper, N for Needs, E for "Reporting Events", K for "Node kinds"), with more letters
  when two components in the flow would share one (papers' component first, then Sheets', then Items nodes'), and a
  number: papers in the library's order, a Sheet's rows in the Sheet's order, other items in the order the store says
  what they are. Parts keep their whole's tag and place (P3.2), pairs both tags (O1→E1). A Sheet's rows with no
  component yet (never saved) are R1, R2. Snapshot: only tags changed (R1 → N1, O1, E1, K1).
- **Stage 5f: the selection is an item; Pairs pair anything.** `focusItem` (was `focusPaper`) can be any item: it's
  cleared only when the item is gone, an Items by component card has the same picker as Papers, and a run narrowed
  to it narrows the source that has it (a source without it sends everything). Pairs pairs whatever reaches it, in
  item order; Fill's `{first.title}` is any item's name (a paper's title as before, so texts and digests are the same).
  The Dendrogram's selected leaf is found by item. Snapshot: same.
- **Stage 5g: readers over items, not the paper list.** Calculate (Rank) lists what the questions it reads were asked
  about (it listed every paper; same lists today), the And/Or table counts what reaches the nodes wired in (it counted
  every paper), and Manual's answered list is what reaches it plus the items it has answers about (not every paper).
  Counts and tags say what the items are ("13 Research Papers", O1→E1), not "papers". Snapshot: wording only.
- **Stage 5h: Link and linked answers by item.** Link lists the items its extraction was asked about (it listed every
  paper with items): ismar H1 now shows 1 paper with old results, not 3; the other two have old results from N16 but
  don't reach N16 now (their links are kept). Linked nodes compare answers about any item both projects have, not only
  papers (checked on a copy with a planted difference: old and new find the same ones).
- **Stage 5i: Ask reads a picked attribute** (Mark, 2026-12-05: "Ask should list attributes if not provided one").
  With nothing wired in that says what to read, an Ask's Reads list (and Embed's) offers the papers' two texts (when
  papers come in), "everything it has" (when other items come in) and every attribute the Attribute node would list
  for the same wire (loaded when the list is opened, so cards don't each ask the server on load). A picked attribute
  is read as that Attribute node would read it, and its call's input is `the attribute <id>` (page and calls.py), so
  it is the same call: on a copy, three-body's N18 rewired from P1 with theAbstract picked, instead of through V1,
  has the same call key and the same text for all 52 papers. Full text is not a Trunky attribute: it is a file made
  from the PDF (`thePDFLocation` is the statement), a cache the papers library reads. Snapshot: only the Reads lists;
  planned calls 0/2/9/0.
- **Stage 5j: no "Paper:" text** (Mark, 2026-12-05: "Do the rest"). An Ask fed an extraction's answers reads each
  as it reads any item (`itemAskText`): its own attributes, item-valued ones by their whole text (a quote in full),
  one value as "name: value", several as a list; never an Ask's answers about it (`callIdsAll()`), which would change
  the text each round. An Attribute over parts gives its values alone. `itemState()` is gone (migrate.py keeps its
  copy for the old digests). Only N16 in three-body and triads read the old text (inactive; one shared call, 37
  answers): turned on again, it asks them again, about $0.0005. Snapshot: card notes only; planned calls 0/2/9/0.
- **Stage 5k: one Join.** Pairs and Join are one kind (`rjoin`, "Join"): **every pair** or **pairs that agree on**
  picked attributes, never an item with itself unless asked; with nothing on the right, the left is paired with itself.
  A Pairs node in an older flow becomes a Join with every pair when the page loads it (`pairsAsJoin`, also for linked
  copies' agreed versions and the other projects' copies), and the next save stores it: no migration (only ismar's D1).
  A new Join starts with every pair. A StringFormat (Fill) reads any Join. Pair ids are `pairIdOf` either way, so
  stored answers stay. Checked: same ids on every wire (D1 272 pairs, F1 272 texts, JN1 4); a headless round trip
  on a copy of ismar (self-pairs 289, back to 272; saved as `rjoin`); planned calls 0/2/9/0. PEERS no longer carries
  a papers set.
- **Stage 5l: the pair terms say items.** theFirst and theNext were "the pair's first paper"; FlowMPair named the Pairs
  node. `flowm/vocab.py` widens all three (a new theIntention each, replacing the old with aReplacement): on a copy, 6
  statements, and a second run writes nothing. Live, it goes in with `python3 -m flowm.vocab --write` at deploy (the
  live store still has the first FlowMPair intention, "two different papers").
- **Tag letters** stay as built in 5e step 3 (Mark, 2026-12-05).
- **Testing server** (Mark, 2026-12-05: test freely on separate files before production). `flowm-test.service` (user
  systemd) serves this worktree on the Tailscale address, port 8745, over `~/flowm-test-data`: a copy of the live data
  made 2026-12-05, migrated as the deploy will be (`migrate.py --write` with the vocabulary, `results --write`,
  `name-calls --write`, `run-log --write`, then the two items in `tools/migrations/` applied with the server's own
  merge). Checks on it: answers 152/142/87/38/37/20/12 the same (human-duplex's board reads the same 23 answers flat,
  which `check` still expects nested), results 405/280/102/7/1 the same, no page errors in any project, and a whole
  planned run would make three-body 2 calls, triads 9, the rest 0. Settings in `~/flowm-trunky/.env` (gitignored).
  - The C3 item read the frozen copy's N17 call (5a3bfaa9); live has 3be66945 (aCoPresenceMeasure N17.1): fixed.
    New item `wire-ismar-e1.json` (E1 from P1).
  - The server rereads `web/flow.html` on every page load: edits to this worktree go live on the testing server.
- **Step 6f: StringFormat is one kind.** Concatenate and Fill are one StringFormat (`concat`): no template gives each
  input one after another (Concatenate's text, unchanged); a template is filled in for each item that reaches it, its
  slots paths (`formatSlot`): a wired code (`{N3}`), the item's own values by name (`fillSlot`, as Fill had them),
  `first`/`next` to a pair's items, `whole` up the type's ▹, any item-valued attribute along the way. A Fill node
  becomes a StringFormat with its template when a flow loads (`pairsAsJoin` does both); a question reading a template
  reads it "filled in at" (page and calls.py), one reading joined answers "concatenated at", so every existing call
  stays: ismar's N17 still has all 272 answers current. The canvas order still sets the no-template text (its digest);
  a template sets its own order. Development moved to a second worktree (`~/flowm-trunky-dev`, branch `trunky-dev`):
  the testing server's worktree is fast-forwarded to it after each checked step. Snapshot: card text only (F1's kind
  label, StringFormat previews, N17's note).
- **Step 6g: renames and new / fork / existing.** A node's terms are named after the card (attribute: title, else
  question; Sheet component: title; columns and options: their names). `terms.named` keeps the name the node last gave
  each; when the card's differs, the next sync writes a `theName` replacement, for terms the node defines (its
  aDefinedTerm, and the options of an attribute it defines). The first time, the name found is only remembered, so
  deploying writes nothing. An option renamed in place (same number of options) keeps its item (`terms.optionOrder`).
  A Manual card's **Writes** row: new (minted at once), fork (a new attribute with copies of the statements about the
  items in view, sharing the option items), or an existing attribute (its options become the card's; never renamed
  from here). Round trip on a copy of ismar (M3): title rename written; option None → Nothing keeps its item and its
  3 answers; fork copies all 9; back to the old attribute shows its 9; new starts empty. Snapshot: only the Writes rows.
- **Step 6h: Sheets as a Trunky editor.** A Sheet column is its own attribute or an existing one the rows' items have
  (`colAttrChoices`: single-valued, not answers: calls and their choices, which `callIdsAll()` now includes, so
  "everything it has" leaves out choice probabilities too). Its cells then show the items' values and edits replace
  them. Checked on a copy of three-body: a Sheet wired from Papers, a column on theVenue shows all 52 venues; editing
  one writes one statement replacing it; back to its own gives a fresh attribute, the venue kept. Snapshot: the column
  choice on paug-meta's Sheets; planned calls 0/2/9/0.
- **Step 6i: Link beyond extractions.** With no extraction wired in, a Link takes two inputs (old, new: `slotsOf`),
  matched within each whole of their items (`biggerOf`), or all together (key `*`) when they aren't parts; its items
  port carries the new side and its type. Added and Deleted were the strings "added" and "deleted" in the store, not
  items; they are vocabulary items now (`LINK_ADDED`, `LINK_DELETED` in flowm/vocab.py), the page and
  flowm/answers.py read either. `tools/migrate.py link-ends --write` rewrites the old ones (ismar: 7) with
  replacements; on a copy, ismar's answers check stays 152 same. Checked on a copy of paug-meta: a Link from W2's rows
  to W3's, one link and one Deleted, both stored and read back. Only the "all together" grouping is exercised there.
- **Step 7a, 7b: the papers library's menu and code.** The Add menu and the menu a dragged wire opens list the 21 core
  kinds, then a "Papers library" heading with its 6 (Papers, OpenAlex search, Citation list, Citations, Full text,
  OpenAlex data); Link joins the wire menu, where it was missing. Everything that knows about papers moved, unchanged,
  into one section of flow.html ("Papers library", before "adding"): the paper list (`loadPapers`, `sourceIds`,
  `paperNum`, `paperTitle`, `libType`), adding a work, the Papers card, OpenAlex data, Citations, OpenAlex search,
  Citation list and Full text upload. Snapshot: same.
- **Step 7c, 7d: nothing in the core mentions papers.** The core asks a library kind only through `LIBK` hooks
  (declared near `KINDS`; the library registers its six kinds, their codes, notes and menu heading at the end of its
  section) and reads papers only through `lib*` accessors (`libIds`, `libNum`, `libTitle`, `libText`, `libHasTexts`,
  `libType`, `libReady`…). Moved into the library with them: the full-text controls of a Manual card (arXiv, upload,
  batch upload: `fullTextBind`, the `fulltext` kind's `bindAnswer`), Citations' cache reset when an item is added
  (`fresh`), Calculate's "hide what's on file" (`libHave`, shown only when papers come in), the board card's PDF and
  links (`libCardLinks`). An Ask's own-text input is `kind: "own"` (was "paper"). The run panel lists the library's
  items ("Items and runs"; its leftover chat-mode branches are gone); `/api/attrs/of` says `count`, not `papers`.
  Core wording says items (notes, titles, cost lines); comments too. StringFormat's one-option "Group by paper" select,
  which did nothing, is gone. Data names shared with the server and agents still say papers: `runs/request` and
  `runs/status` `papers`, the Papers node's `papers` port, the runner's `paper` progress field. Snapshot: wording only;
  planned calls 0/2/9/0; headless: both menus, every library kind added from its button, the run panel, Calculate,
  boards, a Full text card's controls bound.
- **Step 6e, what's left** (working list; each stage checked with the snapshot and probes):
  - Stages 3 and 4 are done for the evaluator, cards, wire viewers, Manual, Filter, Limit, Recode, Calculate, Cluster,
    Plot, Attribute, StringFormat, Follow and the planner (3a to 3g, 4a to 4d). Readers still to go through by item:
    OpenAlex data, Citations, Dendrogram, Embed's text, `runPanel`, `answerDiffs`, `openLink`, `remerge`.
  - Stage 5: runs/latest goes (paper list from statements plus `/api/papers` for PDF/full-text flags; Embed keyed by
    item, similarities computed when asked for from the vector cache, no stored similarity doc; run log); ismar E1 wired from Papers through
    `flows/additions`, on the copy, live with Mark's OK. Board and Link editing buffers keyed by item.
  - **Papers and rows still special (audit, 2026-12-04; status 2026-12-05).** Papers stay special only in the papers
    library (Full text, OpenAlex data, Citations, Search, Citation list, PDF upload and matching, arXiv).
    - Done: types from the store, no paper or row type (5d, 5e); the paper list from `/api/papers`, P-numbers from it,
      tags per component (5a, 5e); the selection is an item (5f); answers read by item (`resOf` is by item; Rank, the
      And table, Manual's answered list, Link and linked answers read items, not the paper list: 5g, 5h); rows are
      items of their Sheet's component, minted when made, references hold items, no Items-node shim (5e); Filter has one
      body, Follow and Join take any items, Set's wording follows the type (5e); Embed by item (5b); the executor reads
      text by entity, no `paper` on asks, no pairs/fill derives (5c); `/api/attrs` and `/api/attr` gone (5c);
      `calls.pair_ids` only mints a pair when an answer about it is written (already so).
    - Nothing open from the audit (2026-12-05): the Ask's inputs (5i), the "Paper:" text (5j), one Join (5k) and the
      pair terms (5l) are done; the tag letters stay.
  - At deploy: `python3 -m flowm.vocab --write` (the vocabulary, with 5l's intentions), `tools/migrate.py name-calls`
    and `run-log`, ismar E1 wired from Papers, then apply `tools/migrations/rollup-c3-path.json` (three-body and triads C3 through Follow up). Then `tools/migrate.py link-ends --write` (it writes the vocabulary first). Then `tools/migrate.py paper-files --write` (after `FLOWM_DATA=… python3 -m flowm.vocab --write`; test data: 239 full-text locations, 34 arXiv IDs). Then `tools/migrate.py fulltext-answers --write`. Then `tools/migrate.py oadata --write`. Then `tools/migrate.py cited-items --write` (test data: 237 references become items; the Citations node's lists are the same works). Then `tools/migrate.py flat-boards --write`.

## After step 7 (not done yet)

- **The paper list from statements (done, 8a):** the page builds it from the project's statements (the review's
  `anInclusion` items with `theName`, `theAbstract`, `theDOI`, `theOpenAlexID`, `theArXivID`, and the bridges
  `thePDFLocation` / `theFullTextLocation`); `/api/statements` gives the root item; `/api/papers` is gone. The server
  writes `theFullTextLocation` when GROBID succeeds and `theArXivID` when a paper is added; `migrate.py paper-files`
  writes both (and any missing `thePDFLocation`) for what's on hand.

- **Full text answers from statements (done, 8b):** a paper's answer at every Full text node (and Manual of the "full
  text" kind) is `theFullTextLocation`: present = on file; Trunky's nil = can't get it (the page writes it; Undo removes
  that statement; an upload replaces it, `store.replace_value`). A conversion under way or failed is `fulltext/status`
  (transient, server-written). The answer is the paper's, no longer per node; those nodes no longer write
  `manual/answers` (the library's `ownAnswers` flag), and `migrate.py fulltext-answers` moves "can't get it" answers and
  drops their entries (test data: none to move, 4 nodes dropped; the snapshot is the same).

- **OpenAlex data from statements (done, 8c):** `theCitationCount` (new; a changed count replaces the older
  statement), `thePublicationDate` (filled where missing, or a year refined to a real day), `theArXivFirstVersionDate`
  (new); the node keeps `oaAt`, when it last fetched. `docs/oadata__<node>.json` and GET `/api/oadata` are gone;
  `migrate.py oadata` writes each doc as statements dated by its fetch and patches `oaAt` in through additions
  (test data: 1 doc, 99 statements; the card is the same).

- **The core Python is paper-free (done, 8d):** paper constants and records, `add_paper` and the cited-work rules
  moved from `store.py` to `flowm/papers.py`; the library's endpoints and jobs (search, citations, citation list, PDFs,
  arXiv, GROBID, OpenAlex data) to `flowm/papers_http.py`, which the server calls for any path it doesn't serve. The
  core reads an item's texts through `flowm/sources.py` (`read`, `noun`, `default_text`), filled by the libraries in
  `config.LIBRARIES`; prompts take their noun from it (papers: word for word as before, checked by capturing the
  request). `calls.py`'s own-text input kind is `"own"`; `answers.project` takes `included`; `/api/peer` no longer
  lists papers; new projects' starter nodes and the library's vocabulary come from the library.

- **The page's core is paper-free (done, 8e):** the Manual node's functions moved back out of the library section;
  the Full text answer kind's ports, firing, chip text, queue controls, card notes and batch/arXiv tools are its LIBK
  hooks (`answerPorts`, `answerFires`, `answerText`, `controls`, `answeredText`, `noUndo`, `listAnswer`, `cardNote`,
  `manualNote`, `queueTop`); what an Ask reads by default and each text's size for the cost estimate are the library's
  (`libDefaultText`, `libTextTokens`); the Papers node's `papers` value port is added by the library; the library's card
  CSS is a style block it adds. Core wording says items (Mark: the new names are fine; a board card with no tag shows #).

**What stays outside Trunky** (Mark, 2026-12-05): only (a) state that changes a lot and whose history isn't wanted
(board card positions, layout, transient status like "converting"; may be tracked later), and (b) single very large
blobs (PDFs, embeddings, GROBID text) kept elsewhere behind a bridge statement (`thePDFLocation`, a full-text location).
Everything else, the papers library's data included, is statements. So the paper list (/api/papers), the Full text
answers and the OpenAlex data node's doc move into Trunky. The Citation list's reading cache fits neither out: it stays
for now (Mark didn't plan to change that code) but belongs in the optional entry below eventually.

- **Optional, not planned: the Citation list's reading in Trunky** (Mark, 2026-12-05: not required; the reading cache is
  the library's own storage, `flowm/citelist.py` + `cache/citelist`, and Trunky is written only when a work is added). If
  it is ever wanted: the pasted text an item (`FlowMPastedText`, `thePastedText`; edits replace that statement, so old
  readings go stale by `theInputDigest`); the reading a many-answer FlowMExtraction (its prompt as `theInstructions`,
  `theInputText` = `thePastedText`, `theQuotePolicy` "no quotes", `theItemComponent` = `FlowMReference`, an `anItemField`
  per field); each reference R: `{call} of {T} is {R}` with `theInputDigest`, and on R `theName`, `anAuthor`,
  `thePublicationDate`, `theVenue`, `theDOI`, `aNote`, `theOpeningWords`/`theClosingWords`, `aReferenceText` (the located
  passage; give the existing term an intention); order by an `OrderedList` (`theAnswerOrder of {T}`, wrappers holding the
  answer statements by handle, as Trunky writes author order); the lookup `theMatchedWork of {R}` (item, else OpenAlex ID,
  rewritten on add like `aCitedWork`) with `theMatchConfidence`, nil for no match; candidates stay cached. Open: reuse the
  paper attributes on R or mint "as written" ones; store matches or only what is added. Many-answer extractions also rely
  on row order for their items today; `theAnswerOrder` would fix that too.

- Runs say items (done, 7e): `runs/request` `{at, items: "all" | [ids], nodes?}`, `runs/status` and its queue `items`;
  the page's dead "Last finished: <paper>" tooltip is gone (the executor stopped reporting it). No fallback for an old
  `papers` request: one queued across the deploy would run on everything. Round trip on a copy (no key): an agent's
  request waits for a page and is planned with its items; a whole-flow run goes running → done, 4 asks skipped, 0 calls.
- Board buffer by part (done, 8f): a part sorted on a board is under its own id in `manual/answers`, like any item
  (`boardAnswer`, `cardAnswer`, the page's and `answers.py`'s projection). Statements unchanged: they were already
  `<attr> of <part> is <option>`; only the editing copy's shape changed. A hard break (Mark, 2026-12-05): the page reads
  no nested entries; `tools/migrate.py flat-boards --write` moves them under their parts (who and when kept) at deploy
  (live copy: 10 entries; check and check-results the same after). Checked: snapshot same; on a copy, sorting one part
  and unsorting another on ismar's M7 writes and removes the right statements and reads back the same; the unsorted one
  then shows the answer carried from its linked old item, as before. The Link node's buffer stays grouped by whole
  (`{whole: {links: [[old, new]]}}`, `"*"` when not parts): a link is a pair, matched within one whole, so the whole is
  its natural key, and its statements are per link already. Generic to any whole-part relation (`biggerOf` through the
  type) or none (`*`); `answers.py` now places `*` links too (it dropped every link whose items weren't parts of the
  project's papers, so the runner never saw links between two plain sets), and `docs/nodes.md` says items, not papers.
- A Manual board's new options aren't added to an existing attribute it was switched to (6g).
- `tools/migrate.py check` compares boards flat (done, 8f): it flattens an older nested doc first, and uses
  `store.project_items` / `answers.project(included=)` (it still called the names 5/6 removed). The 82 "different" on
  human-duplex were in fact a Sheet's old row keys (`rk01`…): the page drops `terms.rows` once rows are items, and
  manual/answers keeps the old keys until the page next saves answers; the check now finds those keys in the flow's
  history. Same on the testing data, a fresh live copy and the frozen copy.
- Link's grouping by whole (6i) is exercised only with items that aren't parts ("all").
- Mark, on the testing server: the Route point is much smaller than expected (not refactor work).
- **Deployed (2026-12-05, Mark's OK):** flowm.service stopped; live data backed up to `~/flowm-data-backup-2026-12-05`;
  master fast-forwarded to trunky-dev (2ffd1ab); the deploy list run on `~/flowm-data` with `migrate.py --live`
  (vocabulary, answers, results, name-calls, run-log, link-ends, paper-files, fulltext-answers, oadata, cited-items,
  flat-boards); the service restarted on the new code; the two `tools/migrations/` items applied through it. After:
  check and check-results the same, every project's page loads without errors (on a copy), planned calls 0/2/9/0.
  The guest instance (`~/flowm-guest`, its own data) is untouched.
- **Authors in order (done, 9c):** `add_paper` writes Trunky's `theAuthorOrder` (an OrderedList of its anAuthor
  statements' handles, as `trunky-v0.7/tools/systems/fetch_metadata.py` does); `papers.authors()` reads it (else the
  order written); the list terms are in the vocabulary (COPIED, Trunky's intentions; `store.ordered_list`,
  `store.list_members`). `tools/migrate.py author-order --write` gives a list to papers that have none (frozen copy: 71
  of 336; first-author bylines unchanged for all). Deploy: `python3 -m flowm.vocab --write`, then that.
- **Docs read through (done, 9a):** `docs/data.md` rewritten for statements everywhere (papers, calls, what people
  enter, the editing copy, what stays outside); AGENTS.md (file map, `manual/answers`, how reuse works now, the library
  hooks and accessors, linked copies); `docs/nodes.md`'s Manual row; stale comments about runs/latest.
- **Linked nodes checked (done, 9b):** the 30 groups (three-body ⇄ triads) on a copy of the live data: all the same but
  L1 (Citations), whose `direction` triads set to "both" on 2026-11-20 (a real difference, shown correctly). Changing
  M1 in three-body (a note and an answer) found two faults, fixed: an option item one copy minted was unknown to the
  other (it read the raw id, and the copies' `terms` differed), and each copy's rename bookkeeping (`terms.named`,
  `optionOrder`) counted as a setting. Now a copy reads and reuses the other's option items by name, the bookkeeping
  isn't compared, and Update takes the other copy's whole `terms`. After: triads reads three-body's answer as "Triad",
  shows the note change with a dot, Update makes them the same, both sides then the same.

## Why this order

- Steps 1 and 2 change the logic without touching data, and the snapshot can check them exactly (same data in, same
  sets out).
- Moving data (step 4) is the riskiest part; doing it with a finished evaluator means only the source of values changes.
- The alternative, data first, would change the logic and the data at once, and differences in the snapshot couldn't
  be traced to one or the other.

## Watch for

- **No runs.** Most papers have no extractions yet, on purpose: the stored answers are partial, and a run over a project
  would be wrong and cost a lot. Every check here reads stored answers only (the snapshot server has no keys). Step 5
  is tested with real calls on one or two papers and one node, with Mark's say-so.
- Two FlowM servers are running from `~/flowm`; nothing here touches them or `~/flowm-data` until step 4's live
  migration.
- The page must stay usable on a phone.
- Linked nodes compare settings across projects; renamed kinds and fields need a mapping there.

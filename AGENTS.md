# AGENTS.md: working on FlowM

For coding agents (Claude Code, Codex, Cursor…) and for people reading the code. FlowM is a prototype that is meant
to be changed by asking an agent; this file is what that agent needs. README.md is the user-facing overview.

## The shape of it

```
web/flow.html        the whole editor: one hand-written HTML file (CSS + JS, no build, no framework, ~5.5k lines)
flowm/server.py      HTTP server: serves the page, keeps each project's documents, queues runs; a library's routes after its own
flowm/execute.py     makes the calls the page planned for one round (a subprocess per round) and writes the answers
flowm/runner.py      the model calls themselves: jev_round, extract_round, sig
flowm/kinds.py       node kinds as Trunky statements (FlowMNodeKind, FlowMModule): names, card codes, help, menus
flowm/lookup.py      look-up slots: `aLookupSlot of <component> is <attribute>`, filled by a LookupService library on request
                     (POST /api/lookup); data protection (theDataProtection of a project's root, e.g. FERPAData)
flowm/rewrite.py     rewriting rules (RewritingRule; ExternalIDRule: a string value that is another system's id becomes
                     the item it names); run after every store.write that could matter; aRewriting hides the old one
flowm/canvas.py      the Canvas library, read only: Canvas LMS as a LookupService (a course's students, assignments,
                     submissions, enrollments, groups), stored as statements in the project's set; needs FERPAData
flowm/csvsheet.py    CSV sheet node: an uploaded table (kept in the project folder) written as items, one per row, synced
                     by key columns; a column of ids can link to items through an ExternalIDRule
flowm/trunky_sets.py Trunky set node: the readable storage directories (aReadableStorageDirectory of this FlowMInstance)
                     and any set in them, read only
flowm/sources.py     an item's own texts by name, and what the item is called in a prompt: filled by libraries
                     (config.LIBRARIES); the core reads texts only through it
flowm/store.py       Trunky statements in data/sets/*.csv; projects (a root item and what it includes) in
                     data/projects/*/project.json
flowm/papers.py      the papers library, server side: paper constants and records, add_paper, cited works, a paper's
                     texts and noun (registered in sources), its vocabulary; papers_http.py: its endpoints and jobs
                     (search, citations, citation list, PDFs: upload, match, arXiv, GROBID; OpenAlex data)
flowm/config.py      .env + defaults: keys, models, paths, GROBID
flowm/openalex.py    OpenAlex client with an on-disk cache
flowm/attrs.py       Attribute node data       flowm/cites.py      Citations node data
flowm/search_oa.py   OpenAlex Search node: boolean query parser, local check, search, add a paper
flowm/citelist.py    Citation list node: model split + span mapping, Crossref/OpenAlex candidates, field scoring
flowm/pdf_match.py   which paper is this PDF (batch upload)       flowm/fulltext.py   PDF -> text via GROBID
flowm/pdf_view.py    PDF node: pages as images (pdftoppm), quotes located on them (pdftotext -bbox-layout)
flowm/quotes.py      fuzzy match of quoted passages               flowm/grobid_sections.py   TEI -> sections
tools/               fetch_openalex.py (abstracts, references), import_trunky.py, jev_try.py (tune a question),
                     link_projects.py, migrate.py (a data folder from before the generic refactor; migrations/: its flow
                     changes), snapshot.py (every project's cards and sets, to compare a change against)
data/                sets/ (statements), projects/<name>/ (project.json, docs/, history/, run-logs/), pdfs/,
                     fulltext/, cache/   (see docs/data.md)
```

Standard library only (Python 3.10+). External services: OpenRouter (models), OpenAlex (papers), GROBID in Docker
(PDFs). `pdftotext` and `curl` are used by PDF matching and conversion.

### How the pieces talk

- The page knows only a tiny document API, `db.doc(path).set(data)` / `.onSnapshot(fn)`, shimmed in `server.py`'s
  `HEAD` (the page began life as a claude.ai artifact, which had this API; `window.LOCAL_MODE` is true when served by
  FlowM). Documents are JSON files in `data/projects/<project>/docs/`, polled every 2 s.
  - `flows/flow`: the flow (nodes, edges, panels). Written by the page. The server refuses a save whose `base` isn't
    the stored `updated` (409: another device saved since); every replaced version goes to `history/`.
  - `flows/additions`: nodes, edges and field patches proposed from outside. **This is how an agent changes a flow
    that someone may have open**: append an item `{id, label, nodes, edges, patches: [{node, set}], removeEdges, removeNodes}` and
    PUT it; the server merges each item once (ids in `flow.applied`), so deleted nodes stay deleted.
  - `manual/answers`: `{node id: {item: {value, at, by, ...}}}` (an item's id, a Sheet row's key, or `a~b` for a pair;
    a Link's by group: `{links}`). The page's editing copy of what people entered: it is rebuilt from the statements,
    and each change is written back as statements (the node's `terms` hold its Trunky ids). See docs/data.md.
  - `fulltext/status`: `{paper id: {status: converting | failed, problem?, at, by, file?}}`, a PDF conversion under way or
    failed; written by the server only. On file is `theFullTextLocation`; "can't get it" is that location as the nil UUID.
  - `runs/request`: writing it queues a run (`{at, items: "all" | [ids], nodes?: [ids]}`).
  - `runs/status`, `runs/log`, `store/changed`: written by the server and executor only (the run and the queue; when
    the last run was, its calls and cost, when each item was last asked; a signal that statements changed, so pages
    read them again). Answers and the papers are statements (GET `/api/statements`, which also gives the project's root
    item); a paper's files are reached through bridge statements (`thePDFLocation`, `theFullTextLocation`). Embed similarities are worked out on request
    (POST `/api/embed/sim`, `/api/dendro`) from the vector cache; nothing else about them is kept.
- Every `/api/...` call carries `?project=<name>` (the page's fetch shim adds it).
- Code paths under `!window.LOCAL_MODE` in flow.html are leftovers from the artifact version (no server; runs were
  requested in a chat). FlowM never takes them; they can be removed.
- Runs: one round at a time across all projects. The page plans each round (`askRound()`: which items each Ask must
  be asked about, and the text it reads) and writes it in `runs/request`; `server.runner()` starts `python -m
  flowm.execute --project=P --asks=...`, which groups the asks into calls, reuses stored answers, writes new ones as
  statements, and relays `@progress {...}` lines into `runs/status`; the page then plans the next round.
- Other endpoints: `/api/projects`, `/api/settings` (GET: which keys are set; POST `{openrouter}`: save a key in `.env`
  and use it at once; keys never go back to the page), POST `/api/projects/new` `{name, title, copyFrom?}` (a new
  project's starter nodes come from the libraries), POST `/api/attrs/of` and `/api/attr/of` (attributes and values of
  the items sent), POST `/api/embed/sim` and `/api/dendro`, `/api/peer?peer=` (linked nodes), `/api/queue/remove?at=`, `/api/trunky/sets` and `/api/trunky/set?dir=&file=` (the Trunky
  set node).
  The papers library's endpoints (search, citations, citation list, add a paper, PDF match/upload/arXiv, OpenAlex data,
  GET `/pdf/<paper id>`) are listed at the top of `flowm/papers_http.py`; the server tries a library's `get`/`post`
  for any path it doesn't serve itself.
- **Look-up slots and protected projects** (flowm/lookup.py). A component can say its items usually have an attribute
  that isn't stored yet (`aLookupSlot`); `theLookupService` of that slot statement names the library that fetches it
  (`LOOKUP_SERVICE`, `lookup(project, slot, items, rows)`). The page offers such attributes in Follow (and wherever
  `itemAttrs()` lists attributes), and POST `/api/lookup` `{attr, ids, refresh}` fetches them; results are ordinary
  statements, so every node reads them. A project is protected when its root has `theDataProtection` (the page tints it);
  a service with `theRequiredProtection` runs only in a project with that protection, and the Trunky set node hides a
  protected project's set from every other project. Canvas (flowm/canvas.py) never writes to Canvas.
- **A library** (server side) is a module named in `config.LIBRARIES` (`flowm/papers.py`). It registers its items' texts,
  default texts and noun in `flowm/sources.py`, and may define `get(h, u, project, S)` / `post(...)` (return False for a
  path that isn't its own), `DOCS` (documents it adds), `starter_nodes(stamp)`, `VOCAB_NEW` / `VOCAB_SLOTS` (its terms,
  written by `flowm.vocab`). The core modules (store, server, execute, runner, calls, answers) never name a paper.

## Semantics of a flow

- A wire carries **a set of items and a type** (docs/design/edge-grammar.md). Items are whatever the store says they
  are (aComponent): papers (ResearchPaper), a Sheet's rows (items of the component it minted), an extraction's answers
  (parts of what it was asked about: `Paper ▹ Measure`), pairs. No kind of item is special outside the papers library,
  and there is no universe: a set starts only at a node that makes one (Papers, Items by component, a Sheet's own rows,
  a search). `evalSets()` in flow.html works out every set once per render (`sets().inOf(node)`, `sets().out(wire)`);
  `wireType()` gives the type. Each node has output **ports**; an edge is `{id, from, port, to}`.
- What reaches a node: arrows from one node into a question are alternatives (any); arrows from different nodes must
  all fire. Or (`join`), Concatenate, Map, Rank, Filter, Follow: any (`SET_UNION`). And: all. Set: minus, both or
  either of its two inputs. The page alone evaluates flows; the server only executes the asks it plans.
- Route points (`route`) are dots on a wire: a wire out of one means the wire into it. The page's rules read
  `wires()` (wires as they mean, through `thru()`); only drawing and editing read `flow.edges`. The server collapses them
  with `flowm/routes.py`. A new rule that looks at incoming wires should use `wires()`.
- Named inputs: a card can have several input points (`slotsOf()` in flow.html: Set, Join); an edge records which one it
  arrived at as `edge.slot` (none: the first). A Sheet's own row is an item like any other (its id is the item); its cells
  are statements, read as typed through `attrValsAt()` while the store catches up.
- Ports by kind: yes/no → `yes`, `no`; choice → one per option plus `value` ("answer": any option); extraction →
  `answered` (and `field=value` ports for multi-item option fields); Manual → like its answer kind; Full text → `got`,
  `cannot`; Attribute → `text`; Papers → `papers`; Rank → `order` (sorts a Manual queue, never gates); Map → its
  output values. Cluster, Citations, Search have none.
- A run goes in rounds: every Jev question that reads the same text goes in **one** Jev call per item (a question may
  ride along on a call made anyway; Jev bills the input once). Extraction questions are asked only about the items on
  their input wire, grouped into one call per item and text. An Ask makes at most as many calls as there are items on
  its input wire. A question reads one of the item's own texts (its library's: for papers, title + abstract, or the full
  text, `data/fulltext/<id8>.txt`, falling back to the abstract), a StringFormat's text, an Attribute's values,
  everything the item has, or each item of a multi-answer extraction ("each answer" wire; one call per item).
- A node's wording, options, input and model make its **call** (an item in the store, `calls.py`); changing any of them
  makes a new call. An ask is skipped when the node's current call already has an answer about that item that read
  the same text (`theInputDigest`), so a rerun only asks what changed. Thresholds and wiring apply to stored answers.

## Adding or changing a node kind

A core kind is a set of small edits. Use an existing kind of the same family as the template
(`grep -n '"limit"' web/flow.html` shows every place a structural kind is wired; `"embed"` likewise). For a kind
`foo`:

In `web/flow.html`:
1. Its wording is Trunky statements, not code: give it a fixed UUID in `KIND_IDS` and add a row to `CORE_SEED` in
   `flowm/kinds.py` (key, name on the card, menu
   label if different, card code prefix, help on the card, one-line menu help) and its key to `CORE_MENU` where it should
   appear in the menus, then run `python3 -m flowm.vocab --write` (for the live data folder and for `data/`). The server
   puts the kinds in the page (`window.FLOWM_KINDS`), which fills `KINDS`, `GATE_CODE`, `GATE_NOTE` and the menus from them.
   After that, change the wording by writing statements (a new `theName` and an `aReplacement`), not the seed.
2. In flow.html: add its key to `CORE_KINDS` (the kinds this code has: only those are offered), and to `GATE` if it makes
   no model call.
3. `addNode()`: default fields.
4. `portsOf()`: its output ports.
5. `evalSets()`: what reaches it (`SET_UNION`, `SET_ALONE`, or its own branch) and what each port carries (`out()`,
   `portTest()`); `wireType()`: the type of its ports.
6. Rendering: question kinds go through `nodeHtml()`; structural kinds through `joinHtml()`. Add the body function
   (e.g. `fooBody(n)`), the exclusions that keep per-paper chips and the empty `.bd` off it if it's an aggregate, and
   its class in the `el.className` chain in `render()` (CSS hooks like `.node.join.foo`).
7. `bindNode()`: event handlers for its controls. Stop `pointerdown` propagation on inputs, or dragging starts.
   Use `change(() => { ... })` for edits (undo, save, re-render); text fields with `data-k="field"` bind automatically.
8. If Cluster should read it: `dimValue()`.
9. If its card should have the ⛶ fullscreen button: add it to `FULL_KINDS` (a library kind: `full: true` in `LIBK`). The
   card is then drawn in `#fsbox`, over the canvas, with an × (and Esc) to go back; nothing else is needed.

If it makes a call: teach the page's `askRoundOf()`/`askTexts()` what it asks, and `flowm/execute.py` and
`flowm/runner.py` (`jev_round`/`extract_round`, `ASKED_WITH` for its signature) how. If it needs data, add a module and an endpoint in
`server.py` (`do_GET` for reads; keep API keys server-side).

Then document it in `docs/nodes.md`.

**A kind of the papers library** (Papers, OpenAlex search, Citation list, Citations, Full text, OpenAlex data, PDF) lives
entirely in flow.html's "Papers library" section: the core never names one. Its wording is `KIND_SEED` in
`flowm/papers.py` (with `KIND_MODULE`, `KIND_MENU`; recorded by `flowm.vocab` like the core's), and the section registers
its hooks in `LIBK` (listed where `LIBK` is
declared, near `KINDS`): `gate`, `ports(n)`, `ids(n)` (a source), `set`, `makes`, `value(e, src, id, W)`,
`card(n)`/`body(n)`, `bind(el, n)`, `typed`, `add(n)`, `answers(put)`, `full` (fullscreen), `own(e, n)`/`type(e, n)` (a source
with a different set or type on each port; the Trunky set node uses them too, with `KNOWN_NAMES` for its items' titles), and `answered` (a Manual-like kind, e.g. Full
text) with its answer kind's hooks: `bindAnswer`, `ownAnswers` (its answers are the library's statements, not the
editing copy), `answerPorts`, `answerFires`, `answerText`, `answeredText`, `noUndo`, `listAnswer`, `controls`,
`cardNote`, `manualNote`, `queueTop`. The core reads the papers themselves only through the section's accessors: `libReady`, `libIds`,
`libNum`, `libTitle`, `libText`, `libRec` (an item's record), `libHasTexts` (the paper texts in `INPUTS`),
`libDefaultText` (what a new Ask reads), `libTextTokens` (a text's size, for the cost estimate), `libType`, `libKey`,
`libFromStatements` (called whenever the statements are read), `libNote`, `libBadges`, `libCardLinks`, `libHave`; its
cards' CSS is a style block it adds. A new paper feature goes there, as a hook or an accessor, not as a `kind ===` test
in the core. One data name shared with agents still says papers: the Papers node's `papers` port key.

## Changing things safely

- **Someone may be using it while you work.** Don't edit `web/flow.html` in place on a running instance: copy it,
  edit the copy, test the copy (below), then move it over. The server rereads flow.html on every page load; Python
  changes need a server restart, which kills a run in progress: check `runs/status` first.
- **Change a flow through `flows/additions`**, not by writing `flows/flow` (an open page would overwrite you, or be
  refused).
- **The user's data is usually outside the repo** (`FLOWM_DATA` in `.env`). Read `.env` for where it is (without
  printing the keys); test against a copy of it, never the live folder.
- **Never print or commit keys.** They live in `.env` (gitignored) and are read by `config.key()`.
- **Model calls cost money.** A full run reports its cost. Don't run whole projects or loops of calls without the
  user's say-so; test on one or two items (`runs/request` with `items: [ids]`, or the per-node Run buttons).
- **Rewriting rules run on every write** (flowm/rewrite.py, hooked at the end of `store.write`). A writer that refetches
  outside data must treat a value a rule rewrote as unchanged (canvas.py's `_Writer.put` does), or each refetch churns.
- The store is append-only, like Trunky: to change a value, write the new statement and an `aReplacement` (see
  store.py); don't edit rows.

## Testing

- `python3 tests/smoke.py` starts a server on a spare port over a temporary copy of `data/`, checks the API, and (if
  Chrome/Chromium is installed) loads the page headless and checks that the nodes render. No model calls.
- To test a page change by hand: run a second server on another port over a copy of the data
  (`FLOWM_DATA=/tmp/x python3 -m flowm.server --port 8799`), then drive it with headless Chrome:
  `chrome --headless=new --virtual-time-budget=8000 --dump-dom http://127.0.0.1:8799/`. To exercise clicks, append a
  `<script>` to the copy of flow.html that does them after a delay and writes what it saw to `document.body.dataset`,
  then read those attributes from the dumped DOM.

## Linked nodes (projects)

Copies of a node in several projects form a **link group**: each copy has `link: {group, base, at, seen, ansSeen, prior}`.
`base` is this copy's settings when it last agreed with the group; `prior` keeps earlier agreed versions; `seen[project]`
is a version you chose not to take (Keep mine). The page finds the other members by scanning every project
(`/api/peer`) for the same group, and compares each with this copy: same, changed there (dot), changed here, changed in
both (dot), or behind (it still has a version this copy agreed to before; no dot). Update, Take their answers and Keep
mine work per project. Settings are every field except `LINK_LOCAL` in flow.html (position, code, board layout,
collapsed/inactive, edit stamps) and each copy's term bookkeeping (`terms.options`, `optionOrder`, `named`). Linked
copies share their attributes (`terms.attr`, columns), so an answer is one statement both read; a copy finds an option
item the other minted by its name (`ensureTerms`, and the readers in flow.html and `answers.py`), and Update takes the
other copy's whole `terms`. An older two-copy link `{project, id, base}` belongs to the group `pair:<a>/<id>|<b>/<id>`
(both copies derive the same name) and is rewritten as a group link when its page next saves. Find a node → Copy here
joins the original's group; `tools/link_projects.py A B` links same-id nodes.

## Conventions

- Plain, specific wording in the UI and docs; American spelling.
- Comments say why, not what. Keep functions where their siblings are (the page is organized by feature).
- The page must stay usable on a phone (touch, pinch zoom, narrow screens).

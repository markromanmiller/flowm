# Data

Everything lives under the data directory (`FLOWM_DATA`, default `./data`; point it outside the repo for your own
reviews):

```
data/sets/*.csv                       every item and what is said about it, as Trunky statements
data/projects/<name>/project.json     a project: {"title", "review": <review item id>, "set": <set file for its writes>}
data/projects/<name>/docs/*.json      the project's documents (flow, additions, editing copy of answers, runs)
data/projects/<name>/history/         every replaced version of the flow (last 500)
data/projects/<name>/run-logs/        the full output of each run
data/projects/<name>/tuning/          rounds from tools/jev_try.py
data/pdfs/<paper id>.pdf (+ .tei.xml) uploaded PDFs and GROBID's reading of them; inbox/ holds batch uploads
data/fulltext/<first 8 of id>.txt     full text, from the PDF
data/cache/openalex/                  OpenAlex responses (works, searches, citing works)
data/cache/citelist/                  Citation list readings (model) and lookups (Crossref, OpenAlex)
data/cache/embeddings/                Embed nodes' vectors, by model and text
data/cache/pdfview/                   PDF node: each PDF's word boxes, and its pages as images
```

What's committed in the repo: `data/sets/flowm-vocabulary.csv`, `data/sets/flowm-node-kinds.csv` (the node kinds, with fixed UUIDs, the same file in every data folder), `data/sets/sereno2022-table4.csv` and the example
project's `project.json` and flow. Fetched data, uploads, results and history are gitignored.

## Statements (the Trunky format)

Each set file is a CSV with columns `handle, attribute, entity, value, value_type`:

```
handle                                 attribute (theName)                    entity (a paper)                       value              value_type
788d970f-e1e9-44d4-8494-14126e3bfb39,  acf5cebb-8d80-45ad-9a1f-a3dd48682ef6,  b4ab3c66-146b-483f-be57-8199760ce19e,  Synchrony within…, str
```

- `handle` is the statement's own UUID; `attribute` and `entity` are item UUIDs; `value` is text (`str`), a number
  (`float`) or another item's UUID (`uuid`).
- Attributes are items too, named by `theName` statements; `flowm-vocabulary.csv` names the ones FlowM uses
  (`python3 -m flowm.vocab --write` writes it, and a library's terms; rerunnable). The ids are those of
  [Trunky](https://github.com/markromanmiller/trunky), so the files can be read by Trunky.
- `flowm-instance.csv` records this FlowM as a `FlowMInstance` (`myFlowMInstance`) and its `aReadableStorageDirectory` folders:
  the Trunky set node reads sets only from those (`python3 -m flowm.trunky_sets --init [dir...]`). Each data folder has its own.
- **Current view**: all rows, minus rows whose handle is the entity of an `aReplacement` or `anErratum`, rows whose
  `theRemovalTime` has passed, and empty values. The nil UUID `00000000-…` is Trunky's mark for a value known to be
  absent: it is dropped from the current view, but read where "known absent" means something (a paper whose full text
  can't be had). To change a value, append the new statement and `aReplacement <old handle> -> <new handle>`; to take
  one back, `theRemovalTime` on its handle. Rows are never edited in place.
- **Provenance**: each batch FlowM writes gets a ProvenanceInfo item (`aNote`, `theRecordedTime`) linked from each
  statement by `theProvenance`. A replaced value's chain of replacements is its history (a citation count's, say). An
  Ask's answers copied to the attribute its Writes names have `theFlowMCall` on their ProvenanceInfo: the call they came from.

## What stays outside the statements

Two kinds of data aren't statements: state that changes often and needs no history (a board's card positions and
layout, a PDF's "converting" status: `fulltext/status`), and single large blobs (PDFs, GROBID's text, embedding
vectors), which sit in files that a statement points to (`thePDFLocation`, `theFullTextLocation`). Caches of outside
services (OpenAlex searches and citing works, Citation list readings) stay caches; a work becomes statements when it
is added.

## Papers (the papers library)

A project's papers are its review item's `anInclusion` values, in order. Attributes the papers library reads and writes
(`flowm/papers.py`; all in the vocabulary): `theName` (the title), `anAuthor` (one statement per author; their byline
order is `theAuthorOrder`, Trunky's OrderedList of those statements' handles), `thePublicationDate`, `theVenue`, `theDOI`, `theOpenAlexID`, `theArXivID`, `theAbstract`,
`aCitedWork`, `thePDFLocation`, `theFullTextLocation` (nil: you said it can't be had), `theCitationCount` (OpenAlex's,
as of its statement's recorded time; a changed count replaces the old) and `theArXivFirstVersionDate`.

`aCitedWork` names the cited item when the store has it, else the work's OpenAlex ID (`W…`); adding that work later
rewrites those statements to name the new item. Any other attribute on a paper shows up in Attribute nodes; the example
has Sereno et al.'s `theCollaborationSpace`, `theCollaborationTime`, `theRoleSymmetry`, `theTechnologySymmetry`,
`anOutputDevice`, `anInputModality`.

## Calls and answers as statements

Model answers are written to the project's set (`flowm/calls.py`):

- the node: a `FlowMNode` item with `theFlowMNodeID` (`<project>/<node id>`), `aCall` for each call it has had,
  `theCurrentCall` and `theLastRunCall`;
- a call: a `JevNoulCall`, `JevChoiceCall` or `FlowMExtraction` item (tagged `FlowMQuestion`) with `theName` (e.g.
  "aCoPresenceMeasure N17.1"), `theInstructions`, `theModel`, `theInputSection`, `theQuotePolicy`, and for a
  many-answer extraction `theItemComponent` and an `anItemField` statement per field (its prompt as
  `theFieldInstructions` on that statement, options as `aFieldOption`);
- answers use the call as the attribute: `<call> of <item> is <answer>`, or `is <part>` for each item a many-answer
  extraction finds; a part has its component, its fields, `theAnswerText`, and `aSupportingQuote` pointing to
  `VerbatimFromPaper` items (the quote in `theDescription`, its `theQuoteMatchScore`). A single answer's quotes sit on
  its statement's handle; `theInputDigest` records which text it read, so a rerun asks only what changed.

Asking the same call of an item again ends its earlier answers there (`theRemovalTime`); a new call leaves the old
call's answers in place (a node's "old" results). A field or item component with a name the store doesn't know yet is
minted in the vocabulary.

What people enter is statements too, once a node has `terms` (its Trunky ids, kept in the flow):

- **Manual**: an attribute (named after the node), choice and yes/no options as items; `<attr> of <item> is <option>`
  (text answers: the text), a note as `aNote` on the statement. A part sorted on a board is an item like any other.
- **Sheet**: an attribute per column; a Sheet with rows of its own has a component, and each row is an item of it.
  `<column> of <row> is <value>`; a reference cell is one statement per row it names.
- **Link** (`match`): an attribute; each link is `<attr> of <old item> is <current item>`, with `Added` and `Deleted`
  as items of their own.

`manual/answers` is the page's editing copy: node → item (or a Sheet row's key, or `a~b` for a pair) → `{value, at, by,
...}` (Sheets: `{cells}`; Links: by group, `{links}`). The page rebuilds it from the statements and writes changes back
as statements; `flowm/answers.py` reads the statements in the same shape for the runner.

## Adding papers

- **From the editor**: an OpenAlex Search node's **+ add** writes a new paper item (title, authors, year, venue, DOI,
  OpenAlex ID, arXiv ID, abstract) and its `anInclusion` into the project's set.
- **From Trunky**: `tools/import_trunky.py` (a snapshot set `trunky-<project>.csv`, with the statements' original
  handles; the project's inclusions and FlowM's own writes go in the project's set).
- **By hand or script**: append statements to `data/sets/<project set>.csv` (see `papers.add_paper()` for the shape),
  then `python3 tools/fetch_openalex.py <project>` fills in abstracts and references for papers with an OpenAlex ID.

## Project documents

See AGENTS.md ("How the pieces talk") for `flows/flow`, `flows/additions`, `manual/answers`, `runs/request`,
`runs/status`, `runs/plan`, `runs/log` and `store/changed`; the papers library adds `fulltext/status`. A flow node is a
JSON object with at least `id`, `kind`, `code`, `title`, `x`, `y`; the other fields depend on the kind (look at the
example flow, or `addNode()` in web/flow.html). Older documents (`runs/latest`, OpenAlex data docs) are no longer read;
`tools/migrate.py` converts a data folder from before the generic refactor.

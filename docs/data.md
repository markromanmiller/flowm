# Data

Everything lives under the data directory (`FLOWM_DATA`, default `./data`; point it outside the repo for your own
reviews):

```
data/sets/*.csv                       papers and their attributes, as Trunky statements
data/projects/<name>/project.json     a project: {"title", "review": <review item id>, "set": <set file for its writes>}
data/projects/<name>/docs/*.json      the project's documents (flow, additions, answers, run status and results)
data/projects/<name>/history/         every replaced version of the flow (last 500)
data/projects/<name>/run-logs/        the full output of each run
data/projects/<name>/tuning/          rounds from tools/jev_try.py
data/pdfs/<paper id>.pdf (+ .tei.xml) uploaded PDFs and GROBID's reading of them; inbox/ holds batch uploads
data/fulltext/<first 8 of id>.txt     full text, from the PDF
data/cache/openalex/                  OpenAlex responses
data/cache/citelist/                  Citation list readings (model) and lookups (Crossref, OpenAlex)
```

What's committed in the repo: `data/sets/flowm-vocabulary.csv`, `data/sets/sereno2022-table4.csv` and the example
project's `project.json` and flow. Fetched data, uploads, results and history are gitignored.

## Statements (the Trunky format)

Each set file is a CSV with columns `handle, attribute, entity, value, value_type`:

```
handle                                 attribute (theName)                    entity (a paper)                       value              value_type
788d970f-e1e9-44d4-8494-14126e3bfb39,  acf5cebb-8d80-45ad-9a1f-a3dd48682ef6,  b4ab3c66-146b-483f-be57-8199760ce19e,  Synchrony within…, str
```

- `handle` is the statement's own UUID; `attribute` and `entity` are item UUIDs; `value` is text (`str`) or another
  item's UUID (`uuid`).
- Attributes are items too, named by `theName` statements; `flowm-vocabulary.csv` names the ones FlowM uses. The ids
  are those of [Trunky](https://github.com/markromanmiller/trunky), so the files can be read by Trunky.
- **Current view**: all rows, minus rows whose handle is the entity of an `aReplacement` or `anErratum`, rows whose
  `theRemovalTime` has passed, and empty values (including
  the nil UUID `00000000-…`, Trunky's mark for a value known to be absent). To change a value, append the new statement and
  `aReplacement <old handle> -> <new handle>`. Rows are never edited in place.
- **Provenance**: each batch FlowM writes gets a ProvenanceInfo item (`aNote`, `theRecordedTime`) linked from each
  statement by `theProvenance`.

Attributes FlowM reads (all in the vocabulary file): `theName` (a paper's title), `anAuthor` (in order),
`thePublicationDate`, `theVenue`, `theDOI`, `theOpenAlexID`, `theAbstract`, `aCitedWork` (an OpenAlex ID the paper
cites), `thePDFLocation`, and `anInclusion` (review → paper: which papers a project has, in order). Any other
attribute on a paper shows up in Attribute nodes; the example has Sereno et al.'s `theCollaborationSpace`,
`theCollaborationTime`, `theRoleSymmetry`, `theTechnologySymmetry`, `anOutputDevice`, `anInputModality`.

## Calls and answers as statements

Extraction answers are also written to the project's set (`flowm/calls.py`), in the vocabulary of
`flowm-vocabulary.csv`:

- the node: a `FlowMNode` item with `theFlowMNodeID` (`<project>/<node id>`), `aCall` for each call it has had,
  `theCurrentCall` and `theLastRunCall`;
- a call: a `FlowMExtraction` item (tagged `FlowMQuestion`, as `JevNoulCall` is) with `theInstructions`, `theModel`,
  `theInputSection`, `theQuotePolicy`, and for a many-answer extraction `theItemComponent` and an `anItemField`
  statement per field (its prompt as `theFieldInstructions` on that statement, options as `aFieldOption`);
- answers use the call as the attribute: `<call> of <paper> is <answer>`, or `is <item>` for each item; an item has its
  component, its fields, `theAnswerText`, and `aSupportingQuote` pointing to `VerbatimFromPaper` items (the quote in
  `theDescription`, its `theQuoteMatchScore`). A single answer's quotes sit on its statement's handle.

Asking the same call of a paper again ends its earlier answers there (`theRemovalTime`); a new call leaves the old
call's answers in place. A field or item component with a name the store doesn't know yet is minted in the vocabulary.

## Adding papers

- **From the editor**: an OpenAlex Search node's **+ add** writes a new paper item (title, authors, year, venue, DOI,
  OpenAlex ID, abstract) and its `anInclusion` into the project's set.
- **From Trunky**: `tools/import_trunky.py` (a snapshot set `trunky-<project>.csv`, with the statements' original
  handles; the project's inclusions and FlowM's own writes go in the project's set).
- **By hand or script**: append statements to `data/sets/<project set>.csv` (see `store.add_paper()` for the shape),
  then `python3 tools/fetch_openalex.py <project>` fills in abstracts and references for papers with an OpenAlex ID.

## Project documents

See AGENTS.md ("How the pieces talk") for `flows/flow`, `flows/additions`, `manual/answers`, `runs/request`,
`runs/status`, `runs/log` and `store/changed`. A flow node is a JSON object with at least `id`, `kind`, `code`, `title`, `x`, `y`;
the other fields depend on the kind (look at the example flow, or `addNode()` in web/flow.html).

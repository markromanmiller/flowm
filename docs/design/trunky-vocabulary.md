# Trunky vocabulary for the refactor

Status: working notes, 2026-12-04. What FlowM writes, in Trunky terms. Read with `edge-grammar.md`. Trunky's own
conventions are in `~/trunky-v0.7/README.md` and `llms.txt`: renames are cheap (a new naming statement plus
`aReplacement`), names need not be unique, and `theIntention` is the maker's view (`theDescription` an outside one).

Nothing here is written yet. Vocabulary changes go into a copy of the data first.

**`theName` is not an identifier.** FlowM holds UUIDs, never looks a term up by its name, and shows names only for
people. In the UI, a node's attribute, component or option is "a new thing named X" until the first run writes it;
from then on it's "the existing thing named X", bound by its UUID, and renaming it is a `theName` replacement.

## Decided

- **FlowMPair** stays, with its name. Its `theIntention` widens from "two different papers" to any two items (self-pairs
  are a Join setting). Its `theFirst`/`theNext` share names with OrderedList's; that's fine.
- **EnumeratedOptions** goes on the attribute whose values are limited: `aComponent of {theAttr} is EnumeratedOptions`,
  then `anEnumeratedOption of {theAttr} is {option}` for each. The set stays closed. Options may be items as well as
  strings; widen `anEnumeratedOption`'s intention to say so.
- **Options are items** wherever FlowM makes them (Manual, Jev choice, extraction fields), each with `theName` and,
  optionally, `theOptionCriterion` (its intention widens to "what counts as this option").
- **Jev choice** (the `choice` question type):
  - `JevChoiceCall` (tagged `aComponent FlowMQuestion`): `theInstructions`, `theModel`, the input (below), `aChoice`
    (one per option).
  - `JevChoiceCallChoice`: `theName` (sent to Jev as the option name), `theOptionCriterion` (optional).
  - An answer is one statement per option, `{choice} of {item} is {probability}`, plus the best answer, as for every
    FlowMQuestion: `{call} of {item} is {best choice}`.
  - Confidence isn't written: it's `(N·p_best − 1)/(N − 1)` (docs.typesafe.ai/confidence), offered as a virtual output.
  - Renaming an option makes a new call, as rewording the question does.
- **A node's own attribute** gets `theName` (default: the node's title) and `theIntention` (the question as worded),
  plus EnumeratedOptions when it has options, and a link to its `FlowMNode`.
  - When a node needs an attribute (on creation, or when a change would make a new one), the UI offers: **new** (a
    fresh attribute), **fork** (a new attribute, with the statements that use the old one copied; by default only those
    in the current view), or **select** (an existing attribute, so items arrive already categorized).
- **Sheets** are a bare-bones Trunky editor:
  - Mint `FlowMSheetComponent` (a FlowM item) as part of the refactor.
  - On a Sheet's first new row: mint its component, linked to the Sheet's `FlowMNode`, with
    `aComponent of {thatComponent} is FlowMSheetComponent`. Each row: `aComponent of {row} is {thatComponent}`.
  - Columns are attributes, cells are values.
- **Provenance and the lock** already happen in `store.write`. Add `aReferencedUUID` backlinks for every UUID FlowM's
  code hardcodes (`store.py`, `calls.py`, ...).

- **theInputSection** (required on JevNoulCall and FlowMExtraction) is widened and renamed (proposed: `theInputText`):
  what the model read, as the attribute (by UUID) or the StringFormat template that composed the text. Still required:
  the same question on different text gives answers that can't be compared.
- **FlowMQuestion** (a component of components: JevNoulCall, FlowMExtraction, and now JevChoiceCall). Its intention
  widens from "questions FlowM asks of papers" to items: each call is the attribute of its answers.
- **Many-answer extractions**: each makes (or, by the new/fork/select choice, reuses) a component for its items; each
  field is an attribute declared on that component with a slot; a field with fixed options gets EnumeratedOptions.
  Today's `aFieldOption`/`theOptionCriterion` on the `anItemField` statement's handle goes away. The call still
  records what it sent (field prompts).

- **aCitedWork** (Mark, 2026-12-05): a work's references stay OpenAlex IDs (`str`) while the cited work isn't an item.
  When a paper with that OpenAlex ID becomes an item (`store.add_paper`), every `aCitedWork` naming it by ID is
  rewritten to name the item (`uuid`), the old statement replaced (`store.cited_to_items`); references written after
  that name the item at once. Works that were items before the rule: `tools/migrate.py cited-items --write`.
  Search results and citing works stay in the OpenAlex cache: they aren't items until someone adds one.

- **Bridges to files** (2026-12-05): a paper's PDF and GROBID text stay on disk (too large for statements);
  `thePDFLocation` and `theFullTextLocation` (new) point to them, as paths under the data folder, and their presence is
  what "on file" means. `theArXivID` (new) records the arXiv identifier once found. What may stay outside Trunky at
  all: state that churns with no history worth keeping, and large blobs behind such a bridge (refactor-plan.md).

## Open, for later

- **Fallback for theName**: when an item has no `theName`, look for any attribute tagged with a component such as
  `TheNameProxy`.
- **Minting by name**: `calls._term` reuses any existing term with the same name, which can bind to an unrelated term.
  Replace with UUIDs (see the note at the top); reuse goes through the select step.
- **Old results** of an extraction: their type, since each earlier call made its own items.
- **Which Trunky set each write goes to**: one per project by default; Mark wants a UI to see it first.
- **agent-node** (`~/flowm-agent`): redo after the refactor as an Ask-like node, not merged.
- **Merging linked copies' attributes** (Mark, 2026-12-04; how linking looks from the user's side needs working out
  first): when two copies are linked after each already has its own attribute (`tools/link_projects.py`, or Copy here
  onto a node that exists), merge the answers under one attribute or keep them apart? And a copy whose settings diverge
  (Keep mine on different options) still shares the attribute; is a real split the fork choice?

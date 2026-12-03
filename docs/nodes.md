# Node kinds

Every node is evaluated per paper, for the papers that reach it (see AGENTS.md, "Semantics of a flow"). Costs are
rough, from OpenRouter's reported prices in late 2026.

## Questions (a model answers)

| Kind | Reads | Ports | Cost |
|---|---|---|---|
| **Jev yes/no** (`noul`) | title + abstract, full text, or what's wired in | `yes` / `no` at the node's threshold | All of a paper's Jev questions on the same text share one call: about $0.00003 per paper on an abstract |
| **Jev choice** (`choice`) | same | one per option, plus `answer` (any option) | same call |
| **Extraction** (`extract`) | full text by default (falls back to title + abstract), or what's wired in | `answered`; with **multi**, one item per answer and a port per value of an option field; **old results** (bottom right): the answers of the node's earlier calls (paper × call × item) | one call per paper and text, about $0.001 on a full text |

- Each question is asked with the model in its **Model** field (an OpenRouter model id; Jev questions need a Jev model).
  A new node starts with your default model, and an empty field uses it: Menu → Settings → Default models, kept in
  `.env` as `FLOWM_EXTRACT_MODEL` and `FLOWM_JEV_MODEL`. Changing a node's model changes its call, so it's asked again.
- Jev questions have a question, and criteria for each answer (yes/no) or option (choice). Jev returns probabilities.
- Extraction answers must quote the passages they rely on; each quote gets a fuzzy-match score against the text
  (100 = exact). With **multi**, the answer is a list of items, each with optional fields (free text, or one of a
  fixed list of options).
- A question wired from a multi-answer extraction's "each answer" port is asked once per item.
- A stored answer is reused while the question's wording, options, input and model and the input text are unchanged.

## You answer

| Kind | What it does | Ports |
|---|---|---|
| **Manual** (`manual`) | Papers that reach it wait in its queue. Answer kinds: yes/no, choice, text, full text. **Board** view: circle cards and name groups; the group names become the options. A default answer lets unanswered papers pass. Wired from an item port (an extraction's each answer or old results), the board has one card per item instead of one per paper, and each item is sorted on its own (`manual/answers`: node → paper → `{items: {item id: {value, label}}}`); a port fires for a paper if any of its items has that answer. | per answer kind; choice also has `answer` |
| **Full text** (`fulltext`) | Papers without full text wait for a PDF: upload one per paper, or a batch that FlowM matches to papers (GROBID header + first page). Papers on arXiv (an arXiv DOI, or arxiv.org among their OpenAlex locations) also get **From arXiv**, and the node a **Get N from arXiv** button: the server downloads the PDFs from arxiv.org, 3 s apart (`flowm/arxiv.py`, `POST /api/arxiv`). The text is extracted with GROBID. | `got`, `cannot` |
| **Sheet** (`sheet`) | A little spreadsheet: the papers that reach it are the rows. With nothing wired in, it lists no papers: the rows are yours (**+ row**, ✕ to delete one), for working with things that aren't papers (e.g. a row per node kind), and a Manual board wired from one of its columns gets a card per row, named by that column (its answers are kept under the Sheet's id); **+ column** adds a column of free text; a column's name is edited in its header, ✕ deletes it (and its cells, after asking). Values wired into it (a text answer, a concatenation, an attribute, another Sheet's column…) show as read-only columns before yours, headed by their source. Cells are saved with Manual answers (`manual/answers`: node → paper → `{cells: {column id: text}}`); Enter moves down a column. A Concatenate node wired from a column reads that cell, headed by the column's name. | one per column (`col:<column id>`), carrying that column's text; fires for papers whose cell is filled |
| **Match** (`match`) | Links a multi-answer extraction's old results to its current items, one paper at a time (pick it from the list): old items on the left with a dot on their right, current items on the right with a dot on their left. Drag between dots (or tap one, then the other) to say an old item became a current one; one old item can become several, and several one. **Added** (left) accounts for a current item that's new, **Deleted** (right) for an old item that's gone; tap a line to remove it. It counts what's still unaccounted for, per paper. Links are saved with Manual answers (`manual/answers`: node → paper → `{links: [[old item id \| "added", current item id \| "deleted"], …]}`). | `items`: the current items (paper × item), each knowing the old items linked to it; a Manual board wired from it shows an old item's answer on the item it became, until that item has its own; an Attribute node or a Jev question wired from it works per item, as from the extraction itself |

## Structure (no model call)

| Kind | Code | What it does |
|---|---|---|
| **Papers** (`source`) | P | All the project's papers. Holds the paper list and Run buttons. Port `papers`. |
| **And** / **Or** (`and` / `join`) | A / R | Pass when every / any incoming arrow fires. And shows a table of which papers pass. "Run the N below" runs the questions downstream on the papers passing now. |
| **Route point** (`route`) | J | A dot on a wire, to bend it around other nodes (like a reroute in ComfyUI). It carries exactly what its one wire in carries, so a wire out of it means the same as the original wire (same port, same papers or rows); drag from its bottom edge to branch. **Right-click a wire** to put one where you clicked (on a phone: tap the wire, then **Route point here**); right-click the dot, or select it and press Delete, to remove it and join the wire back up. The runner takes route points out before it plans. |
| **Limit** (`limit`) | I | Passes only the first N (**Keep**) of what reaches it: papers, or items when an extraction's "each answer" (or a Match) comes in. **by**: one of the value wires coming in (e.g. OpenAlex data's citations) sorts it, numbers as numbers if every value is a number, otherwise as text, high to low or low to high; empty values go last. With no order (a seeded shuffle), each unit's key is SHA-256 of its id (first 128 bits) XOR the seed (a random UUID as 32 hex digits; any other text is hashed first), sorted as hex; the same seed always keeps the same ones, and the shuffle also breaks ties in an order. The runner works out the same order (`lim_rank` in runner.py, `limitKeep` in flow.html: keep them in step), runs papers in that order so a paper's place is known before its questions are asked, and reruns any whose place changed. At item grain only the page narrows (boards, viewers, sheets); the runner passes every paper the input reaches. |
| **Map** (`map`) | T | Rewrites values (e.g. yes → no); its ports are the output values. |
| **Concatenate** (`concat`) | C | Joins the answers that reached it, per paper, into one text for a question to read. |
| **Rank** (`rank`) | K | Orders papers by the product of the probabilities wired in; its `order` wire sorts a Manual or Full text queue. Wired from a question asked once per item (e.g. per pair), it orders the items instead. **Top** N shows only the first N. |
| **Pairs** (`pairs`) | D | For each paper that reaches it, one pair with every other paper that reaches it: ordered, never a paper with itself (6 papers make 30 pairs). Each pair is an item in the store (component FlowMPair, with theFirst and theNext), the same item in every project. Port `pairs` carries paper × pair. Questions that read the pairs are asked in a last pass of the run, once every paper's gates are known, so each pair is asked once. |
| **Fill** (`fill`) | F | A template filled in for each pair wired in from a Pairs node: `{first.title}`, `{next.abstract}`, or any attribute either paper has in the store by name (`{first.theAbstract}`; "none" when it has none). A Jev question wired from it is asked once per pair, reading that pair's text. |
| **Embed** (`embed`) | E | A vector (embedding) for each text that reaches it, and the cosine similarity of every two. Reads what is wired in: an Attribute or Concatenate node's text (one per paper), each answer of a multi-answer extraction (its text and fields), or each pair of a Fill; with nothing wired in, each paper's title + abstract (or full text). Model: its own field, else `FLOWM_EMBED_MODEL` (qwen/qwen3-embedding-8b). Texts are embedded in batches after the run and cached per model and text in `cache/embeddings/`, so each is sent once. The similarities go to `docs/embeddings__<node>.json` (served at `/api/embeddings?node=`): the card shows a clustered heatmap, the spread, the most similar pairs and the focused paper's nearest. Its **similarity** port feeds a Dendrogram (it passes what reached the Embed node). |
| **Dendrogram** (`dendro`) | G | A tree of what an Embed node compared (wire the Embed node's similarity port in): hierarchical clustering of its cosine matrix, root at the left, the texts as leaves at the right, the scale the distance at which branches join. **Linkage**: average (UPGMA, the default), complete, single or Ward (Euclidean distance on the normalized vectors). **Groups**: none by default; or a number of groups, or a cut at a height, which colors the branches and leaves by group. Computed by the server from the Embed node's doc on each change (`flowm/dendro.py`, `/api/dendro`), so it makes no call. Wire in one more value (e.g. a Manual board's answer, sorted per item) to color each leaf's text by it, with a legend; a board sorting the same items gives each leaf its own item's answer. |
| **OpenAlex data** (`oadata`) | O | Each paper's citation count and publication date from OpenAlex, and the day version 1 appeared on arXiv (arXiv's API). Fetched for every paper when you press **Get from OpenAlex** (one OpenAlex call per 50 papers, about $0.001; fetched fresh, not from the cache, since counts change) and kept with when it was fetched in `docs/oadata__<node>.json` (`flowm/oadata.py`, `/api/oadata`, POST `/api/oadata/fetch`). OpenAlex's date is often the venue's, or a year-only placeholder (YYYY-01-01); for preprints the arXiv date is the one to use. Passes what reaches it; alone, every paper. | `oa:citations`, `oa:published`, `oa:arxiv`: value ports for a Plot or Sheet |
| **Plot** (`plot`) | Y | A chart of the papers reaching it. Each value wired in is a variable; pick x, y and (optionally) color among them. Numbers, dates (YYYY, YYYY-MM, YYYY-MM-DD) and anything else (categories) each get their own axis; log x/y use log(1 + v), so zero citations still plot. Points or points and lines (joined in x order, per color), labels by paper number or short title, hover for the paper and its values. Drawn on the page; no call. | none |
| **Attribute** (`attr`) | V | One attribute of each paper from the store (e.g. its abstract, or a published coding), passed on as text. Wired from a multi-answer extraction (each answer or old results), or from a Match node's items, it reads the finest grain on that wire: the list offers the attributes the extraction's items have in the store, each item gets its own value, and the output carries the items on (paper × item), so a question downstream is asked once per item and a Manual board gets one card per item. |
| **Cluster** (`cluster`) | X | A pivot table: each wired node is a row, column or facet dimension; cells count papers (tap to list them). Wire a question and an Attribute to compare model answers with a published coding. |
| **Citations** (`cites`) | L | The works most cited by (backward), or most citing (forward), the papers reaching it, outside the project. Backward links come from the store (`tools/fetch_openalex.py`); forward links from OpenAlex (one call per 200 citing works). "+ add" on a row puts that work in the project; a work that is already an item in the store (another project has it) is included as that item, not copied. A paper added by any "+ add" gets its OpenAlex references at once; the page re-reads the store when a paper is added. "reject" takes a work off the list, with an optional reason; rejected works are kept on the node (`rejected`: work → {title, reason, at, by}) and listed under "Rejected", each with Undo. |
| **OpenAlex search** (`search`) | Q | A title-and-abstract boolean query (words, "phrases", AND, OR, NOT, brackets). Checked against the project's papers as you type; **Search OpenAlex** (one call) shows the match count and top results; **+ add** puts a work into the project. |
| **Citation list** (`citelist`) | B | Paste text with references in it (a reference list, notes, an email). **Read citations**: the extraction model splits it into papers (about $0.001; cached), and each paper's stretch of the text gets a color. **Find papers** (free): Crossref's citation search on each stretch's full text (better than the title alone), a DOI written in it, and an OpenAlex title search as a fallback; the candidate whose real title, authors, year, venue and DOI agree best with the citation wins, its agreeing fields shown in the paper's color, with a confidence (found ≥ 85%, check ≥ 60%). Marked: already in this project, or a repeat. **+ add** / **Add N found** put works into the project. |
| **Sketch** (`sketch`) | S | A note: title and free text. Passes whatever reaches it. |

## Every node

- **Find a node** (Menu): searches codes, titles, questions and options, in this project and the others. Tap a result here to
  zoom to it; **Copy here** brings a node from another project, linked with every copy of it. The copy comes without
  wiring or answers: wire something into it to give it papers.
- **Inactive** (⏸): not run, and hidden unless "Show inactive" is on.
- **Linked**: copies of a node in several projects show ⇄ (with the number of copies when there are more than two), or a
  dot when another copy changed or has new answers; tap it to compare, update from a project, take its answers, or keep
  yours (see AGENTS.md).
- Codes (N1, M2, A1…) are labels for people; ids are what edges and answers refer to.

## Calls and old results

A node and a call are two things. A call is one exact way of asking: an extraction's instructions, model, input, item
component, quote policy and item fields. When a run answers with text no earlier call of the node had, that's a new
call; text an earlier call had reuses that call. Each fresh extraction answer is written to the project's set as
Trunky statements (`flowm/calls.py`; see docs/data.md), and each item gets its own id, kept on the item in runs/latest.
When a new call answers a paper, the earlier call's answer moves to the node's **old results** port. A question node
whose answers were asked with other text than it has now says "answers from earlier text" until it's run again.

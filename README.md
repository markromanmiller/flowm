# FlowM

A node-based editor for screening and coding research papers in a literature review. You draw a flow of questions
(yes/no, multiple choice, extraction with quoted evidence, questions for yourself) and gates between them. FlowM asks
each paper the questions it reaches, cheaply, and shows the answers on the nodes.

> **Very early prototype.** It works for its author's reviews and is shared so others can build on it. Expect to read
> and change the code. Use it if you can ask an AI coding agent to edit it, fix it, add node types and explain it.
> [AGENTS.md](AGENTS.md) is written for that agent.

The name nods to phloem (the tissue that carries what a plant makes) and to its data store,
[Trunky](https://github.com/markromanmiller/trunky): papers live as Trunky statements in plain CSV files.

## What it does

- **A flow is a graph evaluated per paper.** Every wire carries one value per paper: a yes/no with its probability, a
  chosen option, extracted text, or simply "this paper got here". Gates (And, Or) decide which papers reach a node;
  only those are asked.
- **Questions**
  - *Jev yes/no* and *Jev choice*: a classifier model (Jev, on OpenRouter) that returns probabilities. Fractions of a
    cent per paper; all of a paper's Jev questions go in one call.
  - *Extraction*: an LLM answers from the title + abstract or the full text and must quote the passages it relied on;
    each quote is fuzzy-matched against the text. One answer, or a list of items with fields of their own.
  - *Manual*: a queue for you. Answer one paper at a time, or circle cards on a board and name the groups.
  - *Full text*: waits for you to upload PDFs (one at a time, or a batch that FlowM matches to papers); GROBID turns
    them into text.
- **Structure**: And, Or, Map, Concatenate, Rank (orders a queue), Attribute (a stored attribute of each paper, e.g. a
  published coding), Cluster (a pivot table of answers), Citations (most-cited works outside the review), OpenAlex
  search (a boolean query, checked against your papers, then run to find new ones to add), Sketch (notes).
- **Projects**: separate reviews, each with its own flow, answers, results and papers. Nodes copied between projects
  stay linked and show a dot when one copy changes.
- **Cost**: every run reports the cost OpenRouter returns. Nothing is asked until you press Run.

## Quick start

Needs Python 3.10+ (standard library only). Optional: Docker (GROBID, for PDFs), `pdftotext` (poppler, for matching
batch-uploaded PDFs), Chrome or Chromium (headless page tests).

```bash
git clone https://github.com/markromanmiller/flowm.git && cd flowm
python3 tools/fetch_openalex.py            # abstracts and references for the example project (~2 OpenAlex calls)
python3 -m flowm.server                    # http://127.0.0.1:8744/
```

**API key.** Questions (Jev, Extraction) and reading a pasted reference list need an
[OpenRouter key](https://openrouter.ai/keys). Paste it in the page under **Menu → Settings**: FlowM checks it with
OpenRouter and keeps it in `.env` in the repo folder (gitignored). Or copy `.env.example` to `.env`, put it there and
restart. Without a key you can still browse, search OpenAlex, add papers and answer Manual nodes; anything that needs
the key says so.

Other settings (data folder, address, port, models) are in `.env.example`; each can also be given as an environment
variable, e.g. `FLOWM_PORT=8800 python3 -m flowm.server`.

The example project is the 65 papers of Table 4 of Sereno et al., *Collaborative Work in Augmented Reality: A Survey*
(IEEE TVCG 2022, doi:10.1109/TVCG.2020.3032761), with the survey's own coding of each paper. Its flow asks a model the
survey's dimensions and compares the answers with the survey's coding in Cluster tables. Running all 65 papers costs
roughly a cent or two.

To use it from a phone, start the server on an address the phone can reach (`--host 192.168.x.y` or a Tailscale
address). **There is no login**: anyone who can reach the port can edit and spend your API credit, so keep it on a
private network.

## Your own review

Keep your data outside the repo, so you can pull, change and push the code without your papers or answers ever
landing in a commit: put `FLOWM_DATA=~/flowm-data` (any folder) in `.env`. Copy `data/sets/flowm-vocabulary.csv` into
its `sets/`. The example project stays in the repo's `data/`.

1. Menu → Project → **New project…**: a title and a short name for the address; it starts with a Papers node and an
   OpenAlex Search node, or with a copy of the current project's flow (nodes and wiring, no answers or papers). By
   hand: a folder `<data>/projects/<name>/` with `project.json`
   `{"title": "My review", "review": "<a new UUID>", "set": "<name>.csv"}`.
2. Add papers. Easiest: put an OpenAlex Search node on the canvas, search, and press **+ add** on the results. Or write
   Trunky statements into `<data>/sets/<name>.csv` yourself (see [docs/data.md](docs/data.md)), then run
   `python3 tools/fetch_openalex.py <name>` for abstracts and references.
   - **From Trunky**: `python3 tools/import_trunky.py --trunky <trunky>/sets --review <review id> --project <name>`
     (or `--ids <file>`) copies the papers and everything Trunky says about them into a snapshot set, and makes the
     project. Rerun it to pick up changes made in Trunky.
3. Open `http://127.0.0.1:8744/?project=<name>` (or pick it in Menu → Project) and build the flow.

## Documentation

- [AGENTS.md](AGENTS.md): how the code is organized and how to change it, for coding agents (and curious humans).
- [docs/nodes.md](docs/nodes.md): every node kind: what it reads, its ports, what it costs.
- [docs/data.md](docs/data.md): the data directory, the Trunky statement format, the documents a project keeps.
- [docs/manual-to-jev.md](docs/manual-to-jev.md): turn your hand sorting into a model question that reproduces it.

## Status and known issues

- No login or users; one person, on a private network.
- A node's Model field isn't used yet: models come from `FLOWM_JEV_MODEL` and `FLOWM_EXTRACT_MODEL`.
- The page is one large hand-written HTML file (`web/flow.html`, no build step). It is meant to be edited by an agent.
- Papers that haven't been run show as "gate failed" (rather than "not run yet") in Cluster tables.
- The store reads Trunky's format but only part of its semantics (current statements; no permissions or Systems).

## Credits

Built by Mark Roman Miller with Claude (Anthropic) as the coding agent. Example data: Sereno, Wang, Besançon, McGuffin
and Isenberg (2022), Table 4; bibliographic data from [OpenAlex](https://openalex.org) (CC0).

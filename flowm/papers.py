"""The papers library, server side: research papers as Trunky items (ResearchPaper), and what FlowM does that knows
about them. The core (flowm/store.py, execute.py, runner.py, server.py) never names a paper: it reads an item's texts
through flowm/sources.py, which this module fills, and serves this library's endpoints through papers_http.py.

A project's papers are its included items (store.included) with their statements: theName, theAbstract, anAuthor (in
the order theAuthorOrder gives: Trunky's OrderedList),
thePublicationDate, theVenue, theDOI, theOpenAlexID, theArXivID, aCitedWork, and the bridges to files too large for
statements: thePDFLocation (data/pdfs/), theFullTextLocation (data/fulltext/, GROBID's text).
"""
import uuid

from . import config, fulltext, sources, store
from .store import COMPONENT, INCLUSION, NAME, REPLACEMENT, current, values, write

AUTHOR = "b6d0e1e4-7472-47df-935d-ecdecef92345"         # anAuthor (their order: theAuthorOrder)
AUTHOR_ORDER = "e224355b-f867-4812-859b-bbbe8b911d9b"   # theAuthorOrder: an OrderedList of the anAuthor statements' handles
DATE = "d610fcca-8f7f-48bd-a14c-fa744e5de8a6"           # thePublicationDate
VENUE = "0edf762a-9a26-4849-8002-bc071fb74d9c"          # theVenue
DOI = "a8aecffd-c667-46e3-8f4f-ad3a642d31fe"            # theDOI
OPENALEX = "5fab6903-91fa-46a3-8322-6f7ec954f4bb"       # theOpenAlexID
ABSTRACT = "8da56a78-03af-4a22-b119-e052f686e3fb"       # theAbstract
CITED = "db8bbae7-7691-4746-b170-565341f3698a"          # aCitedWork (a work this paper cites: its item, else its OpenAlex ID)
PDF = "8df284b1-73e5-4c52-ba1a-8c556c2554d8"            # thePDFLocation
FULLTEXT_LOC = "070e17fe-4ec7-4895-8e70-20dcfd644fe0"   # theFullTextLocation (GROBID text on disk)
ARXIV = "958c4f11-e733-4e1a-b245-022895c98a20"          # theArXivID
CITATION_COUNT = "fb99c9e3-4076-48d1-b549-dc636cffe7ad"   # theCitationCount (OpenAlex's, as of its statement's recorded time)
ARXIV_DATE = "7dfb3205-b8f0-4d51-a228-587180615dc3"       # theArXivFirstVersionDate
RESEARCH_PAPER = "efe2d554-61f9-4931-9514-7a3bc2bc0d17"  # class: ResearchPaper

SLOT_OPT = "e8d0e88d-a8ea-4612-8e8c-a4be732d1a93"          # anOptionalSlot
VOCAB_NEW = [   # this library's own terms (flowm/vocab.py writes them): (id, name, intention)
    (FULLTEXT_LOC, "theFullTextLocation",
     "Where the plain text of this item's full text is kept, as a path under FlowM's data folder (e.g. "
     "fulltext/0123abcd.txt): the text GROBID extracted from its PDF. The text is too large to keep as a statement; "
     "this is the bridge to it. Written when a conversion succeeds; present means the full text is on file."),
    (ARXIV, "theArXivID",
     "This work's arXiv identifier (e.g. 2301.01234), without a version and without \"arXiv:\", found from its DOI or "
     "its OpenAlex record."),
    (CITATION_COUNT, "theCitationCount",
     "How many works cite this one, as OpenAlex counted them (cited_by_count) when it was fetched: the statement's "
     "recorded time. The count changes, so a newer fetch that differs replaces the older statement; the chain of "
     "replacements is the count's history."),
    (ARXIV_DATE, "theArXivFirstVersionDate",
     "The day version 1 of this work appeared on arXiv (YYYY-MM-DD), from arXiv's own API."),
    (AUTHOR_ORDER, "theAuthorOrder",      # Trunky's own term, as Trunky has it
     "The OrderedList giving a research paper's byline order. Its wrappers' theMember values are the paper's own anAuthor "
     "statements, by handle."),
]
# Its node kinds (flowm/kinds.py): what the vocabulary writer records for each when it isn't in the store yet.
# (key, theName, theMenuLabel if different, theCardCodePrefix, theIntention, theDescription)
KIND_MODULE = ("49b29723-7a4b-4b72-95ea-fe349c96c433", "Papers library")
KIND_SEED = [
    ["source", "Papers", "", "P", "Where the papers come from. The one you pick here is shown on every card, and ▶ Run on any card runs it on this selection.", "Where the papers come from; holds the paper picker"],
    ["search", "OpenAlex search", "", "Q", "A title-and-abstract query (words, \"phrases\", AND, OR, NOT, brackets). As you type it is checked against this project's papers (an approximation: OpenAlex stems words a little more). Search asks OpenAlex once (about $0.001) how many works match and for the top ones; + add puts a work into this project. Not run with the flow.", "A title-and-abstract query for OpenAlex: checked against this project's papers as you type; Search finds new works to add"],
    ["citelist", "Citation list", "", "B", "Paste text with references in it (a reference list, notes, an email). Read citations asks the extraction model (about $0.001) to split it into papers; each paper's stretch of your text gets a color. Find papers looks each one up in Crossref (the whole citation) and OpenAlex, free; the candidate whose real title, authors, year, venue and DOI best agree with the citation is shown, its agreeing fields in the same color, with a confidence. Marked: already in this project, a repeat, or check (a likely match to look at). + add puts a work into this project. Not run with the flow.", "Paste a reference list: each citation is matched to a work, marked if the project has it, and can be added"],
    ["cites", "Citations", "", "L", "Lists the works most linked to the papers reaching it (all papers when nothing is wired in) that aren't in this review: backward, the works they cite (references in the store, from tools/fetch_openalex.py); forward, the works citing them (OpenAlex); or both, counting each link. Tap a work for its papers; + add puts it into this project. No call.", "The works the papers reaching it cite most, outside this review (references in the store)"],
    ["fulltext", "Full text", "", "N", "A paper's full text, or that it can't be had: papers that reach it with no full text on file wait here for someone to upload a PDF or mark it can't be had. got and cannot send them on.", "Papers with no full text on file wait here for you to upload a PDF, or mark it can't be had"],
    ["oadata", "OpenAlex data", "", "O", "Each paper's citation count (OpenAlex), publication date (the paper's own; filled from OpenAlex where it has none or only the year) and the day it first appeared on arXiv. Kept as statements: a count that changed replaces the older one, so its history stays. Fetched when you press Get, about $0.001 per 50 papers; counts change, so it says when. Wire its ports into a Plot or a Sheet.", "Each paper's citation count and publication dates, from OpenAlex and arXiv"],
    ["pdfview", "PDF", "", "PDF", "Shows the PDF an item comes from, one item at a time: a paper's own, or, for an extraction's answer, the paper it is part of with the passages it quoted highlighted. Pick the item at the top; tap a quote to go to it. ⛶ fills the screen.", "The PDF an item comes from: a paper's own, or the paper an answer is part of, its quotes highlighted"],
]
KIND_IDS = {   # fixed UUIDs (flowm/kinds.py)
    "source": "9c5c5332-c0e9-42d3-9289-cc91dfb89b2e", "search": "d497be2b-3f76-4393-87b4-d65a86fd68e8",
    "citelist": "aa9663da-5954-43be-8e07-d52c19d346ed", "cites": "af1c67e4-6b83-4c46-ad30-155917319315",
    "fulltext": "8ec0286e-e85f-4d4a-b55d-c820249c609e", "oadata": "24c7720f-1dcb-4efd-9f39-6303b6068b52",
    "pdfview": "fd26d854-81a0-49de-8879-c7a93a333722",
}
KIND_MENU = ["source", "search", "citelist", "cites", "fulltext", "oadata", "pdfview"]

VOCAB_SLOTS = [(RESEARCH_PAPER, SLOT_OPT, a) for a in (FULLTEXT_LOC, ARXIV, CITATION_COUNT, ARXIV_DATE, AUTHOR_ORDER)]

NOUN = ("research paper", "paper")
TEXTS = ("title + abstract", "full text")      # a paper's own texts, as a question's Reads names them


def _oa(v):
    return v.strip().rstrip("/").rsplit("/", 1)[-1]


def authors(ids):
    """{item: [author names in byline order]}: by theAuthorOrder where it has one, else as the statements were written."""
    want, about = set(ids), {}
    for r in current():
        about.setdefault(r["entity"], []).append(r)
    out = {}
    for i in want:
        rows = [r for r in about.get(i, ()) if r["attribute"] == AUTHOR]
        order = store.list_members(AUTHOR_ORDER, i, about)
        if order:
            by = {r["handle"]: r["value"] for r in rows}
            named = [by[h] for h in order if h in by]
            rows_left = [r["value"] for r in rows if r["handle"] not in set(order)]   # added since: after the list
            out[i] = named + rows_left
        else:
            out[i] = [r["value"] for r in rows]
    return out


def author_order(pid, handles):
    """theAuthorOrder for a paper's anAuthor statements (their handles, in byline order)."""
    return store.ordered_list(AUTHOR_ORDER, pid, handles)


def papers(review):
    """The review's papers, in inclusion order: [{id, title, abstract, who, year, venue, doi, openalex, arxiv}]."""
    ids = store.included(review)
    vals, names = values(ids), authors(ids)
    out = []
    for i in ids:
        v = vals.get(i, {})
        au = names.get(i, [])
        who = (au[0].split()[-1] + (" et al." if len(au) > 2 else f" & {au[1].split()[-1]}" if len(au) == 2 else "")) if au else ""
        date = (v.get(DATE) or [""])[0]
        out.append({"id": i, "title": (v.get(NAME) or [""])[0], "abstract": (v.get(ABSTRACT) or [""])[0], "who": who,
                    "year": int(date[:4]) if date[:4].isdigit() else None, "venue": (v.get(VENUE) or [""])[0],
                    "doi": (v.get(DOI) or [""])[0], "openalex": [_oa(x) for x in v.get(OPENALEX, [])],
                    "arxiv": (v.get(ARXIV) or [""])[0]})
    return out


def add_paper(review, set_name, p, note):
    """A new ResearchPaper item with title, authors, date, venue, DOI, OpenAlex ID and abstract, included in the review.
    p: {title, authors: [...], year, venue, doi, openalex, abstract}. Returns the new item id."""
    pid = str(uuid.uuid4())
    st = [(COMPONENT, pid, RESEARCH_PAPER, "uuid"), (NAME, pid, p["title"], "str")]
    hs = [str(uuid.uuid4()) for _ in p.get("authors") or []]
    st += [(h, AUTHOR, pid, a, "str") for h, a in zip(hs, p.get("authors") or [])] + author_order(pid, hs)   # in byline order
    for attr, k in ((DATE, "year"), (VENUE, "venue"), (DOI, "doi"), (OPENALEX, "openalex"), (ABSTRACT, "abstract")):
        if p.get(k):
            st.append((attr, pid, str(p[k]), "str"))
    st.append((INCLUSION, review, pid, "uuid"))
    write(set_name, st, note)
    if p.get("openalex"):
        cited_to_items({_oa(p["openalex"]): pid})
    return pid


def oa_items():
    """{OpenAlex ID (short): the item that has it} across the store (the first, where two items share one)."""
    out = {}
    for r in current():
        if r["attribute"] == OPENALEX:
            out.setdefault(_oa(r["value"]), r["entity"])
    return out


def cited_value(w, items):
    """An aCitedWork value for OpenAlex work w: (its item, "uuid") when it is one, else (w, "str")."""
    return (items[w], "uuid") if w in items else (w, "str")


def cited_to_items(found):
    """found: {OpenAlex ID: item}. Every aCitedWork still naming one of those works by its OpenAlex ID now names the item:
    a new statement in the same set, the old one replaced (so readers that follow replacements see only the item)."""
    by_set = {}
    for r in current():
        if r["attribute"] == CITED and r["value_type"] == "str" and _oa(r["value"]) in found:
            h = str(uuid.uuid4())
            by_set.setdefault(r["set"], []).extend([(h, CITED, r["entity"], found[_oa(r["value"])], "uuid"), (REPLACEMENT, r["handle"], h, "uuid")])
    for s, st in by_set.items():
        write(s, st, "FlowM: cited works that are now items in the store (aCitedWork names the item, not its OpenAlex ID).")
    return sum(len(st) // 2 for st in by_set.values())


def project_papers(name):
    p = store.project(name)
    return papers(p["review"]) if p else []


def known_openalex(name):
    """{OpenAlex ID: paper id} for a project's papers."""
    return {w: p["id"] for p in project_papers(name) for w in p["openalex"]}


# ---------------- a paper's texts, for the core (flowm/sources.py) ----------------

_memo = {"key": None}


def _project_map(project):
    """{paper id: paper} for the project, read once per store version."""
    k = (project, store.version())
    if _memo["key"] != k:
        _memo.update(key=k, map={p["id"]: p for p in project_papers(project)})
    return _memo["map"]


def text_of(p, which):
    """A paper's title + abstract, or its full text (data/fulltext/), else the title + abstract."""
    ab = f"Title: {p['title']}\n\nAbstract: {p['abstract']}"
    if which == "title + abstract":
        return ab, "title + abstract"
    f = fulltext.path(p["id"])
    return (f.read_text(), "full text") if f.exists() else (ab, "title + abstract (no full text)")


def _reader(which):
    def read(project, item):
        p = _project_map(project).get(item)
        return text_of(p, which) if p else None
    return read


for _t in TEXTS:
    sources.register(_t, _reader(_t))
sources.register_default("jev", "title + abstract")      # a yes/no or choice question reads the abstract by default,
sources.register_default("extract", "full text")         # an extraction the full text
sources.register_noun(lambda project, item: NOUN if item in _project_map(project) else None)

from .papers_http import DOCS, get, post, starter_nodes  # noqa: E402,F401  this library's endpoints (flowm/server.py)

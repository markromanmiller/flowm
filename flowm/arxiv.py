"""PDFs from arXiv, for the Full text node's "From arXiv" buttons.

A paper's arXiv ID comes from its DOI (arXiv DOIs are 10.48550/arXiv.<id>) or, failing that, from its OpenAlex record
(already cached when the paper was added from OpenAlex), whose locations list arxiv.org when arXiv holds a copy.
arXiv asks automated clients to wait about 3 s between requests, so downloads are spaced out here.
"""
import re, threading, time, urllib.request

from . import openalex

ID = r"(\d{4}\.\d{4,5}|[a-z][a-z.-]+/\d{7})"           # new-style (2503.04721) and old-style (cs/0501001) IDs
IN_DOI = re.compile(r"10\.48550/arxiv\." + ID, re.I)
IN_URL = re.compile(r"arxiv\.org/(?:abs|pdf)/" + ID + r"(?:v\d+)?", re.I)
_lock, _last = threading.Lock(), [0.0]


def arxiv_id(paper):
    """The arXiv ID of a paper as papers.papers gives it ({doi, openalex: [W…]}), or None. Never calls OpenAlex."""
    m = IN_DOI.search(paper.get("doi") or "")
    if m:
        return m.group(1)
    for wid in paper.get("openalex") or []:
        w = openalex.get(f"works/{openalex.short(wid)}", only_cached=True)
        if not w:
            continue
        m = IN_DOI.search(w.get("doi") or "")
        if m:
            return m.group(1)
        for loc in w.get("locations") or []:
            for u in (loc.get("landing_page_url"), loc.get("pdf_url")):
                m = IN_URL.search(u or "")
                if m:
                    return m.group(1)
    return None


def download(aid, dest):
    """Save arXiv's PDF of aid (latest version) to dest. Raises RuntimeError with a reason."""
    with _lock:
        wait = _last[0] + 3 - time.time()
        if wait > 0:
            time.sleep(wait)
        try:
            req = urllib.request.Request(f"https://arxiv.org/pdf/{aid}", headers={"User-Agent": "FlowM (literature review tool)"})
            with urllib.request.urlopen(req, timeout=120) as r:
                body = r.read()
        except Exception as e:
            raise RuntimeError(f"arXiv didn't send the PDF: {e}")
        finally:
            _last[0] = time.time()
    if not body.startswith(b"%PDF"):
        raise RuntimeError("arXiv sent something that isn't a PDF")
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(body)

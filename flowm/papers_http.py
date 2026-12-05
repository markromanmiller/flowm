"""The papers library's endpoints and background jobs (flowm/server.py calls get() and post() for any path it doesn't
serve itself; each returns False when the path isn't one of these). S is the server module: LOCK, read_doc,
write_doc, store_changed, now.

    GET  /pdf/<paper id>                  an uploaded PDF (data/pdfs/)
    GET  /pdfpage/<paper id>/<page>.png   one page of it as an image (PDF node; flowm/pdf_view.py)
    POST /api/pdfview {paper, quotes}     its page sizes, and where each quote is on them (PDF node)
    GET  /api/search/check|run            OpenAlex Search node (Q#)
    GET  /api/citers?id=W…                how many works cite it (after + add, so the Citations node has them cached)
    GET  /api/cites?forward=0|1, /api/works?ids=   Citations node: references (store) and citing works (OpenAlex)
    POST /api/addpaper?id=W…[&via=citelist|cites]   an OpenAlex work joins the project ("+ add")
    POST /api/citelist/read {text, cached}, /api/citelist/match {cites: [{cite, doi, title}], cached}   Citation list node
    POST /api/match (PDF body)            keep the PDF in data/pdfs/inbox and say which paper it looks like
    POST /api/upload?paper=&node=[&token=]   file a PDF under a paper (body, or a kept one by token); text it
    POST /api/oadata/fetch?node=          OpenAlex data node: citation counts and dates, fetched fresh, kept as statements
    POST /api/arxiv?node= {papers: [ids]} fetch those papers' PDFs from arXiv and text them (Full text node)
"""
import hashlib, json, os, re, subprocess, sys, threading, traceback

from . import arxiv, config, fulltext, store
from . import papers as P

DOCS = ("fulltext/status",)       # a PDF conversion under way or failed (transient; this module writes it)


def starter_nodes(stamp):
    """A new project's starter nodes: where its papers come from, and a search to find some."""
    return [{"id": "src", "kind": "source", "code": "P1", "title": "Papers", "x": 0, "y": 0, "editedAt": stamp},
            {"id": "search1", "kind": "search", "code": "Q1", "title": "Find papers", "question": "", "query": "",
             "sort": "relevance", "topN": 25, "x": 0, "y": 260, "editedAt": stamp}]


def ft_status(paper, entry, project, S):
    """A paper's PDF conversion while it is under way or after it failed ({status: converting | failed, problem?, at, by,
    file?}; None clears it), in fulltext/status. Transient, so not statements: on file is theFullTextLocation, and
    "can't get it" is that location as Trunky's nil (known absent)."""
    with S.LOCK:
        cur = S.read_doc("fulltext/status", project)
        data = cur["data"] if cur["exists"] and isinstance(cur["data"], dict) else {}
        if entry is None:
            data.pop(paper, None)
        else:
            data[paper] = entry
        S.write_doc("fulltext/status", data, project)


def convert(pdf, node, paper, project, S, by="upload"):
    """An uploaded (or fetched) PDF: thePDFLocation is recorded in the store, the text extracted (flowm.fulltext), then
    theFullTextLocation recorded (replacing a "can't get it"), or the failure kept in fulltext/status."""
    try:
        pr = store.project(project)
        store.write(pr["set"], [(P.PDF, paper, f"pdfs/{pdf.name}", "str")],
                    "PDF fetched from arXiv at a Full text node." if by == "arxiv" else "PDF uploaded at a Full text node.")
    except Exception:
        traceback.print_exc()
    try:
        p = subprocess.run([sys.executable, "-m", "flowm.fulltext", str(pdf), paper], capture_output=True, text=True,
                           timeout=900, cwd=config.ROOT)
        ok, msg = p.returncode == 0, (p.stdout + p.stderr).strip().splitlines()[-1:] or [""]
    except Exception as e:
        ok, msg = False, [str(e)]
    if ok:                                         # the bridge to the text on disk: present means full text on file
        try:
            store.replace_value(store.project(project)["set"], P.FULLTEXT_LOC, paper, str(fulltext.path(paper).relative_to(config.DATA)),
                                "str", "Full text extracted by GROBID.")
        except Exception:
            traceback.print_exc()
    with S.LOCK:
        S.store_changed(project)
    ft_status(paper, None if ok else {"status": "failed", "file": pdf.name, "at": S.now(), "by": by, "problem": msg[0][:300]}, project, S)


def fetch_arxiv(jobs, node, project, S):
    """Download each paper's PDF from arXiv, then convert it like an upload; one at a time (arXiv asks for spacing,
    and GROBID reads them in turn anyway). jobs: [(paper id, arXiv ID)]."""
    for paper, aid in jobs:
        pdf = config.PDFS / f"{paper}.pdf"
        try:
            arxiv.download(aid, pdf)
        except Exception as e:
            ft_status(paper, {"status": "failed", "problem": str(e)[:300], "at": S.now(), "by": "arxiv"}, project, S)
            continue
        convert(pdf, node, paper, project, S, by="arxiv")


def local_pdf(h, name):
    """GET /pdf/<paper id>: an uploaded PDF from data/pdfs/."""
    pid = name[:-4] if name.endswith(".pdf") else name
    f = config.PDFS / f"{pid}.pdf"
    if not all(c.isalnum() or c == "-" for c in pid) or not f.exists():
        return h.send(404, '{"error": "not found"}')
    body = f.read_bytes()
    h.send_response(200)
    h.send_header("Content-Type", "application/pdf")
    h.send_header("Content-Disposition", f"inline; filename={pid}.pdf")
    h.send_header("Content-Length", str(len(body)))
    h.end_headers()
    h.wfile.write(body)


def get(h, u, pr, S):
    if u.path.startswith("/pdf/"):
        return local_pdf(h, u.path[5:])
    m = re.fullmatch(r"/pdfpage/([0-9a-f-]{36})/(\d+)\.png", u.path)
    if m:                                                      # PDF node: a page, rendered once and kept
        from . import pdf_view
        b = pdf_view.page_png(m.group(1), int(m.group(2)))
        if not b:
            return h.send(404, '{"error": "no such page"}')
        h.send_response(200)
        h.send_header("Content-Type", "image/png")
        h.send_header("Cache-Control", "private, max-age=86400")
        h.send_header("Content-Length", str(len(b)))
        h.end_headers()
        h.wfile.write(b)
        return
    if u.path in ("/api/search/check", "/api/search/run"):    # OpenAlex Search node (Q#)
        from . import search_oa
        q = h.arg("q")
        if u.path == "/api/search/check":
            return h.send(200, json.dumps(search_oa.check(q, P.project_papers(pr))))
        try:
            r = search_oa.run(q, h.arg("sort", "relevance"), max(1, min(200, int(h.arg("n", "25")))),
                              cached_only=h.arg("cached") == "1")
        except (ValueError, RuntimeError) as e:
            return h.send(400, json.dumps({"error": str(e)[:300]}))
        if r:
            have = P.known_openalex(pr)
            r = {**r, "results": [{**x, "inSave": have.get(x["id"])} for x in r["results"]]}
        return h.send(200, json.dumps(r))
    if u.path == "/api/citers":                    # how many works cite one work (OpenAlex, paged; cached for the Citations node)
        wid = h.arg("id")
        if not (wid.startswith("W") and wid[1:].isdigit()):
            return h.send(400, '{"error": "send an OpenAlex work ID"}')
        from . import openalex
        try:
            return h.send(200, json.dumps({"count": len([c for c in openalex.citers(wid) if c != "W4285719527"])}))
        except Exception as e:
            return h.send(502, json.dumps({"error": str(e)[:200]}))
    if u.path in ("/api/cites", "/api/works"):     # references (store) and citing works (OpenAlex): Citations node
        from . import cites
        try:
            if u.path == "/api/cites":
                return h.send(200, json.dumps(cites.load(pr, forward=h.arg("forward") == "1")))
            return h.send(200, json.dumps(cites.works([x for x in h.arg("ids").split(",") if x])))
        except Exception as e:
            traceback.print_exc()
            return h.send(500, json.dumps({"error": str(e)[:200]}))
    return False


def post(h, u, pr, S):
    if u.path == "/api/pdfview":                               # PDF node: page sizes and where the quotes are
        from . import pdf_view
        body = json.loads(h.rfile.read(int(h.headers.get("Content-Length") or 0)) or b"{}")
        v = pdf_view.view(str(body.get("paper") or ""), [str(q) for q in (body.get("quotes") or [])][:20])
        return h.send(200, json.dumps(v or {"pages": None}))
    if u.path in ("/api/citelist/read", "/api/citelist/match"):      # Citation list node (B#)
        from . import citelist
        try:
            body = json.loads(h.rfile.read(int(h.headers.get("Content-Length") or 0)) or b"{}")
        except ValueError:
            return h.send(400, '{"error": "send JSON"}')
        cached = bool(body.get("cached"))
        try:
            if u.path == "/api/citelist/read":
                r = citelist.read(body.get("text") or "", only_cached=cached)
                return h.send(200, json.dumps(r or {"papers": None}))
            cites = (body.get("cites") or [])[:25]
            rs = [{"cite": c.get("cite") or "", **citelist.match(c.get("cite") or "", c.get("doi") or "", c.get("title") or "", cached)}
                  for c in cites]
        except (RuntimeError, OSError) as e:
            return h.send(502, json.dumps({"error": str(e)[:300]}))
        return h.send(200, json.dumps({"results": citelist.mark(rs, pr)}))
    if u.path == "/api/addpaper":
        wid = h.arg("id")
        if not (wid.startswith("W") and wid[1:].isdigit()):
            return h.send(400, '{"error": "send an OpenAlex work ID"}')
        if wid in P.known_openalex(pr):
            return h.send(409, '{"error": "already in this project"}')
        try:
            from . import search_oa
            got = search_oa.add(pr, wid, {"citelist": "a Citation list node", "cites": "a Citations node"}.get(h.arg("via"), "an OpenAlex Search node"))
        except Exception as e:
            return h.send(502, json.dumps({"error": str(e)[:300]}))
        with S.LOCK:
            S.store_changed(pr)
        ps = P.project_papers(pr)
        pid = got["id"]
        p = next(x for x in ps if x["id"] == pid)
        return h.send(200, json.dumps({"ok": True, "paper": {"id": pid, "title": p["title"]}, "number": len(ps), "found": got}))
    if u.path == "/api/match":
        body, err = h.read_pdf_body()
        if err:
            return h.send(400, json.dumps({"error": err}))
        token = hashlib.sha256(body).hexdigest()[:24]
        f = config.PDFS / "inbox" / f"{token}.pdf"
        f.parent.mkdir(parents=True, exist_ok=True); f.write_bytes(body)
        try:
            from . import pdf_match
            m = pdf_match.match(f, P.project_papers(pr))
        except Exception as e:
            m = {"candidates": [], "sure": False, "pages": False, "problem": str(e)[:200]}
        return h.send(200, json.dumps({"token": token, **m}))
    if u.path == "/api/oadata/fetch":              # OpenAlex data node: citation counts and dates, fetched fresh
        nid = h.arg("node")
        if not re.fullmatch(r"[A-Za-z0-9_-]+", nid or ""):
            return h.send(400, '{"error": "say which node"}')
        from . import oadata
        try:
            d = oadata.fetch(pr)
        except Exception as e:
            return h.send(502, json.dumps({"error": str(e)[:300]}))
        n = oadata.record(pr, d)
        with S.LOCK:
            S.store_changed(pr)
        return h.send(200, json.dumps({"at": d["at"], "papers": len(d["papers"]), "written": n}))
    if u.path == "/api/arxiv":
        node = h.arg("node")
        try:
            want = json.loads(h.rfile.read(int(h.headers.get("Content-Length") or 0)) or b"{}").get("papers") or []
        except (ValueError, AttributeError):
            return h.send(400, '{"error": "send JSON"}')
        if not node or not all(c.isalnum() or c == "-" for c in node):
            return h.send(400, '{"error": "say which node"}')
        ps = {p["id"]: p for p in P.project_papers(pr)}
        jobs, none = [], []
        for pid in want:
            aid = pid in ps and ps[pid]["arxiv"]
            (jobs.append((pid, aid)) if aid else none.append(pid))
        for pid, _ in jobs:
            ft_status(pid, {"status": "converting", "at": S.now(), "by": "arxiv"}, pr, S)
        if jobs:
            threading.Thread(target=fetch_arxiv, args=(jobs, node, pr, S), daemon=True).start()
        return h.send(200, json.dumps({"fetching": [j[0] for j in jobs], "noArxiv": none}))
    paper, node, token = h.arg("paper"), h.arg("node"), h.arg("token")
    if u.path != "/api/upload":
        return False                               # not one of this library's paths
    if not all(c.isalnum() or c == "-" for c in paper + node + token) or not paper or not node:
        return h.send(400, '{"error": "say which paper and node"}')
    if paper not in {p["id"] for p in P.project_papers(pr)}:
        return h.send(404, '{"error": "that paper is not in this project"}')
    pdf = config.PDFS / f"{paper}.pdf"
    pdf.parent.mkdir(parents=True, exist_ok=True)
    if token:
        kept = config.PDFS / "inbox" / f"{token}.pdf"
        if not kept.exists():
            return h.send(404, '{"error": "that PDF is no longer waiting; upload it again"}')
        os.replace(kept, pdf)
    else:
        body, err = h.read_pdf_body()
        if err:
            return h.send(400, json.dumps({"error": err}))
        pdf.write_bytes(body)
    ft_status(paper, {"status": "converting", "file": pdf.name, "at": S.now(), "by": "upload"}, pr, S)
    threading.Thread(target=convert, args=(pdf, node, paper, pr, S), daemon=True).start()
    h.send(200, '{"ok": true}')

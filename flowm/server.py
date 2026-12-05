#!/usr/bin/env python3
"""FlowM's server: serves the editor page (web/flow.html) and keeps each project's documents.

The page talks to a small document store (the shim in HEAD below gives it `claude.use("db")`, an API it had when it
began life as a claude.ai artifact). Documents are JSON files in data/projects/<project>/docs/; the page polls them.
    flows/flow        the flow: nodes, edges, panels                   (written by the page)
    flows/additions   nodes/arrows/patches proposed from outside       (written by an agent; merged once each)
    manual/answers    your answers at Manual nodes: {node: {paper: {...}}}  (written by the page)
    runs/request      a run request; starts a run                       (written by the page)
    runs/status       the current or last run and the queue             (written by the server)
    runs/log          when the last run was, its calls and cost; when each item was last asked  (written by flowm/execute.py)
    store/changed     a signal: statements or a paper's files changed, read them again  (written by the server)
The papers (GET /api/papers) and everything said about them (GET /api/statements) are read from the store, not a doc.
Every request names its project with ?project=<name> (the page adds it); the plain address opens the project opened last (data/last-project), else the default; an unknown name gets a "No project" page.
Runs go one round at a time across all projects (flowm/execute.py as a subprocess): the page plans each round. API keys
stay on the server.

    python3 -m flowm.server [--host 127.0.0.1] [--port 8744]
"""
import argparse, datetime as dt, hashlib, html, json, os, queue, re, subprocess, sys, threading, traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlparse
import urllib.error, urllib.request

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent)); __package__ = "flowm"
from . import answers, arxiv, config, fulltext, routes, store  # noqa: E402

FLOW = "flows/flow"
ALLOWED = {FLOW, "flows/additions", "runs/request", "runs/status", "runs/plan", "runs/log", "store/changed", "manual/answers"}
SERVER_ONLY = ("runs/status", "runs/log", "store/changed")   # written by the server and the executor only
LOCK = threading.Lock()
RUNS = queue.Queue()
PENDING = []          # requested runs not started yet, oldest first (shown on the page; removable while waiting)
STATUS = {}           # each project's current or last run, as its runs/status shows it


def project_names():
    return [p["name"] for p in store.projects()]


def project_dir(name):
    return config.PROJECTS / name


def doc_file(path, project):
    return project_dir(project) / "docs" / (path.replace("/", "__") + ".json")


def read_doc(path, project):
    f = doc_file(path, project)
    if not f.exists():
        return {"exists": False, "version": None, "data": None}
    data = json.loads(f.read_text())
    return {"exists": True, "version": str(f.stat().st_mtime_ns), "data": data.get("data", data) if isinstance(data, dict) else data}


def write_doc(path, data, project):
    f = doc_file(path, project)
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=1))
    os.replace(tmp, f)                              # atomic: a poll never sees half a file
    return str(f.stat().st_mtime_ns)


def paper_entry(p):
    """A paper as the papers library shows it (GET /api/papers): what the store says, and which files it has."""
    pdf = config.PDFS / f"{p['id']}.pdf"
    return {"id": p["id"], "title": p["title"], "abstract": p.get("abstract", ""), "pdf": f"/pdf/{p['id']}" if pdf.exists() else None,
            "fullText": fulltext.has(p["id"]), "doi": p.get("doi", ""), "openalex": (p.get("openalex") or [""])[0],
            "arxiv": arxiv.arxiv_id(p)}


def store_changed(project):
    """Tell open pages that statements or a paper's files changed (store/changed): they read statements and the paper
    list again. A signal only: what changed is in the store and on disk. Call with LOCK held."""
    write_doc("store/changed", {"at": now(), "version": store.version()}, project)


def embed_sim(project, body):
    """An Embed node's similarity doc for the items it reads now ({node, units: [{id, text | source}]}): each text's
    vector from the cache (flowm/embed.py, by model and text); a text not embedded yet is left out (a run embeds it).
    Nothing is stored."""
    from . import embed as E, runner as R
    fl = read_doc(FLOW, project)["data"] or {}
    n = next((x for x in fl.get("nodes", []) if x["id"] == body.get("node") and x["kind"] == "embed"), None)
    if not n:
        return {"error": "No such Embed node."}
    model, papers, units, label = config.model_of(n), {p["id"]: p for p in store.project_papers(project)}, [], body.get("label")
    for u in body.get("units") or []:
        if u.get("source"):
            p = papers.get(u.get("id"))
            t = R.text_of(p, u["source"])[0] if p else ""
        else:
            t = str(u.get("text") or "")
        if t.strip():
            units.append({"id": u.get("id"), "h": E.key(t), **({"label": u["label"]} if u.get("label") else {})})
    doc = E.similarity(model, units, label)
    return {**doc, "node": n["id"], "asked": len(body.get("units") or [])}


def publish_status(project=None, **fields):
    """Write each project's runs/status: its current or last run, its part of the queue, and which other project's run
    is going (one run at a time across all projects). Call with LOCK held."""
    if fields:
        STATUS[project] = dict(fields)
    busy = next((s for s, st in STATUS.items() if st.get("state") == "running"), None)
    for s in project_names():
        write_doc("runs/status", {**STATUS.get(s, {}), "queue": [{k: r.get(k) for k in ("at", "papers", "nodes", "run", "round") if k in r} for r in PENDING
                                                                 if r.get("project") == s],
                                  "project": s, "runningElsewhere": busy if busy and busy != s else None}, s)


def apply_additions(flow, additions):
    """Merge additions (nodes, arrows and field patches proposed from outside, e.g. by an agent, while you may be
    editing) into a flow, once each: an addition already listed in flow["applied"] is never applied again, so nodes you
    deleted stay deleted."""
    applied = set(flow.get("applied") or [])
    ids = {n["id"] for n in flow.get("nodes", [])}
    eids = {e["id"] for e in flow.get("edges", [])}
    for a in (additions or {}).get("items", []):
        if a.get("id") in applied:
            continue
        flow.setdefault("nodes", []).extend(n for n in a.get("nodes", []) if n["id"] not in ids)
        for pt in a.get("patches", []):              # set fields on an existing node (skipped if it was deleted)
            node = next((n for n in flow["nodes"] if n["id"] == pt.get("node")), None)
            if node:
                node.update(pt.get("set", {}))
        gone = set(a.get("removeEdges", []))            # arrows taken out (by id), e.g. when re-gating a node
        flow["edges"] = [e for e in flow.get("edges", []) if e["id"] not in gone]
        flow.setdefault("edges", []).extend(e for e in a.get("edges", []) if e["id"] not in eids)
        ids |= {n["id"] for n in a.get("nodes", [])}; eids |= {e["id"] for e in a.get("edges", [])}
        applied.add(a.get("id"))
    flow["applied"] = sorted(applied)
    return flow


def models():
    """This FlowM's default models (Menu → Settings): what a new question node starts with and an empty Model field uses."""
    return {"jevModel": config.jev_model(), "extractModel": config.extract_model(), "embedModel": config.embed_model(),
            "builtinModels": {"jev": config.MODEL_DEFAULTS["FLOWM_JEV_MODEL"], "extract": config.MODEL_DEFAULTS["FLOWM_EXTRACT_MODEL"]}}


def now():
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")


def runner():
    """One round at a time, in order, across all projects: flowm.execute asks what the page planned (runs/request with
    "asks"); a request without them waits for a page to plan it."""
    while True:
        req = RUNS.get()
        with LOCK:
            if not any(r is req for r in PENDING):     # taken off the queue while it waited
                continue
            PENDING[:] = [r for r in PENDING if r is not req]
        papers = req.get("papers") or "all"
        pr = req["project"]
        if not isinstance(req.get("asks"), list):     # a run asked for without a plan (an agent): the page plans it
            with LOCK:
                publish_status(pr, state="waiting for a page", papers=papers, nodes=req.get("nodes") or [], requestedAt=req.get("at"))
            continue
        only = [x for x in (req.get("nodes") or []) if isinstance(x, str) and x.replace("-", "").replace("_", "").isalnum()]
        started = now()
        rnd = {k: req[k] for k in ("run", "round") if k in req}    # a planned run: the page plans each round, this asks it
        with LOCK:
            publish_status(pr, state="running", papers=papers, nodes=only, startedAt=started, **rnd)
        logs = project_dir(pr) / "run-logs"; logs.mkdir(parents=True, exist_ok=True)
        stamp = dt.datetime.now().strftime('%Y%m%d-%H%M%S-%f')
        log_file = logs / f"run-{stamp}.log"       # the whole output, timings included
        done = {}
        try:
            asks = logs / f"asks-{stamp}.json"; asks.write_text(json.dumps(req))
            cmd = [sys.executable, "-u", "-m", "flowm.execute", f"--project={pr}", f"--asks={asks}"]
            p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, cwd=config.ROOT)
            timer = threading.Timer(1800, p.kill); timer.start()
            lines = []
            with open(log_file, "w") as lf:
                for line in p.stdout:                  # "@progress {...}" lines: shown on the page as the run goes
                    lf.write(line); lf.flush()
                    if line.startswith("@progress "):
                        try:
                            prog = json.loads(line[10:])
                        except ValueError:
                            continue
                        with LOCK:
                            publish_status(pr, state="running", papers=papers, nodes=only, startedAt=started, progress=prog, **rnd)
                    elif line.startswith("@done "):
                        try:
                            done = json.loads(line[6:])
                        except ValueError:
                            pass
                    else:
                        lines.append(line.rstrip())
            p.wait(); timer.cancel()
            tail = [x for x in lines if x.strip()][-3:]
            state = "done" if p.returncode == 0 else "failed"
        except Exception:
            state, tail = "failed", traceback.format_exc().splitlines()[-3:]
        with LOCK:
            store_changed(pr)                          # the round wrote answers: pages read the store again
            publish_status(pr, state=state, papers=papers, nodes=only, startedAt=started, requestedAt=req.get("at"), finishedAt=now(), log=tail,
                           **rnd, **({"done": done} if done else {}))


def set_manual(node, paper, entry, project):
    """Write one Manual-node answer (the page writes the rest of manual/answers itself)."""
    with LOCK:
        cur = read_doc("manual/answers", project)
        data = cur["data"] if cur["exists"] and isinstance(cur["data"], dict) else {}
        data.setdefault(node, {})[paper] = entry
        write_doc("manual/answers", data, project)


def convert(pdf, node, paper, project, by="upload"):
    """An uploaded (or fetched) PDF: thePDFLocation is recorded in the store, the text extracted (flowm.fulltext), then
    the Manual answer is marked ready or failed."""
    try:
        pr = store.project(project)
        store.write(pr["set"], [(store.PDF, paper, f"pdfs/{pdf.name}", "str")],
                    "PDF fetched from arXiv at a Full text node." if by == "arxiv" else "PDF uploaded at a Full text node.")
    except Exception:
        traceback.print_exc()
    try:
        p = subprocess.run([sys.executable, "-m", "flowm.fulltext", str(pdf), paper], capture_output=True, text=True,
                           timeout=900, cwd=config.ROOT)
        ok, msg = p.returncode == 0, (p.stdout + p.stderr).strip().splitlines()[-1:] or [""]
    except Exception as e:
        ok, msg = False, [str(e)]
    with LOCK:
        store_changed(project)
    set_manual(node, paper, {"value": "got", "status": "ready" if ok else "failed", "file": pdf.name, "at": now(), "by": by,
                             **({} if ok else {"problem": msg[0][:300]})}, project)


def fetch_arxiv(jobs, node, project):
    """Download each paper's PDF from arXiv, then convert it like an upload; one at a time (arXiv asks for spacing,
    and GROBID reads them in turn anyway). jobs: [(paper id, arXiv ID)]."""
    for paper, aid in jobs:
        pdf = config.PDFS / f"{paper}.pdf"
        try:
            arxiv.download(aid, pdf)
        except Exception as e:
            set_manual(node, paper, {"status": "failed", "problem": str(e)[:300], "at": now(), "by": "arxiv"}, project)
            continue
        convert(pdf, node, paper, project, by="arxiv")


LAST = config.DATA / "last-project"                 # the project the plain address opens: the one opened last

HEAD = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=1,user-scalable=no,viewport-fit=cover">
<link rel="icon" href="data:,">
<style>:root{color-scheme:light;padding-top:env(safe-area-inset-top,0px);padding-bottom:env(safe-area-inset-bottom,0px)}
body{margin:0;font:14px system-ui,sans-serif}img{max-width:100%}[hidden]{display:none!important}</style>
<script>window.LOCAL_MODE = true; window.FLOWM_USER = %USER%;</script>
<script>
// Which project this page shows: ?project=<name> in the address; every /api/ call carries it.
(function () {
  const q = new URLSearchParams(location.search);
  if (q.has("save") && !q.has("project")) {          // addresses from before projects were called projects
    q.set("project", q.get("save")); q.delete("save");
    history.replaceState(null, "", location.pathname + "?" + q + location.hash);
  }
  const s = q.get("project") || "";
  window.PROJECT = s;
  const f = window.fetch.bind(window);
  window.fetch = (u, o) => f(typeof u === "string" && u.startsWith("/api/") && s ? u + (u.includes("?") ? "&" : "?") + "project=" + encodeURIComponent(s) : u, o);
})();
</script>
<script>
// The document store's API, backed by this server: doc(path).set(data) and doc(path).onSnapshot(next, error).
(function () {
  const api = p => "/api/doc?path=" + encodeURIComponent(p);
  const db = { doc: path => ({
    async set(data) {
      const r = await fetch(api(path), { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data) });
      if (!r.ok) { const e = new Error("save failed"); e.code = r.status === 403 ? "permission_denied" : r.status === 409 ? "conflict" : "unavailable"; throw e; }
    },
    onSnapshot(next, error) {
      let last = null, stop = false, fails = 0;
      const tick = async () => {
        if (stop) return;
        try {
          const r = await fetch(api(path), { cache: "no-store" });
          const d = await r.json(); fails = 0;
          if (d.version !== last) { last = d.version; next({ exists: d.exists, data: () => d.data, metadata: { fromCache: false, hasPendingWrites: false } }); }
        } catch (e) { if (++fails === 5 && error) error({ code: "unavailable" }); }
        setTimeout(tick, document.hidden ? 8000 : 2000);
      };
      tick();
      return () => { stop = true; };
    },
  }) };
  window.claude = { use: async name => (name === "db" ? db : null) };
})();
</script></head><body>"""


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        if not self.path.startswith("/api/doc") or self.command != "GET":
            sys.stderr.write("%s %s\n" % (self.address_string(), fmt % args))

    def send(self, code, body, ctype="application/json"):
        b = body if isinstance(body, bytes) else body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def arg(self, k, d=""):
        return (parse_qs(urlparse(self.path).query).get(k) or [d])[0]

    def project(self):
        """The project this request is for (?project=), or None if there is no such project."""
        s = self.arg("project") or store.default_project()
        return s if s in project_names() else None

    def doc_path(self):
        path = self.arg("path")
        return path if path in ALLOWED else None

    def do_GET(self):
        u = urlparse(self.path)
        if u.path in ("/", "/index.html"):
            want = self.arg("project") or self.arg("save")
            names = project_names()
            if want and want not in names:                     # a mistyped or deleted project: open nothing, say so
                links = "".join(f'<li><a href="/?{urlencode({"project": n})}">{html.escape(n)}</a></li>' for n in names)
                return self.send(404, HEAD + f'<main style="max-width:36em;margin:3em auto;padding:0 16px"><h1 style="font-size:20px">No project named “{html.escape(want)}”</h1>'
                                 f'<p>Check the address. The projects here are:</p><ul>{links}</ul></main></body></html>', "text/html")
            if not want:                                       # the plain address: the project opened last
                last = LAST.read_text().strip() if LAST.exists() else ""
                go = last if last in names else store.default_project()
                if go:
                    self.send_response(302); self.send_header("Location", "/?" + urlencode({"project": go})); self.end_headers()
                    return
            elif want != (LAST.read_text().strip() if LAST.exists() else ""):
                LAST.write_text(want + "\n")
            head = HEAD.replace("%USER%", json.dumps(config.get("FLOWM_USER", "me")).replace("<", "\\u003c"))
            return self.send(200, head + (config.WEB / "flow.html").read_text() + "</body></html>", "text/html")
        if u.path == "/api/settings":                  # which keys are set (never the keys themselves)
            return self.send(200, json.dumps({"openrouter": bool(config.get("OPENROUTER_API_KEY")),
                                              "openalex": bool(config.get("OPENALEX_API_KEY")), **models()}))
        if u.path == "/api/projects":
            return self.send(200, json.dumps({"projects": project_names(), "default": store.default_project(),
                                              "titles": {p["name"]: p.get("title", "") for p in store.projects()}}))
        pr = self.project()
        if not pr:
            return self.send(404, '{"error": "no such project"}')
        if u.path.startswith("/pdf/"):
            return self.local_pdf(u.path[5:])
        if u.path == "/api/doc":
            path = self.doc_path()
            if not path:
                return self.send(404, '{"error": "unknown document"}')
            with LOCK:
                return self.send(200, json.dumps(read_doc(path, pr)))
        if u.path == "/api/statements":                # the statements the page reads (store.project_statements)
            v = store.version()
            if self.arg("version") == v:
                return self.send(200, json.dumps({"same": True, "version": v}))
            meta = store.project(pr) or {}
            return self.send(200, json.dumps({"version": v, "set": meta.get("set"), "statements": store.project_statements(pr)}))
        if u.path == "/api/papers":                    # the papers library: the project's papers and their files
            return self.send(200, json.dumps([paper_entry(p) for p in store.project_papers(pr)]))
        if u.path == "/api/oadata":                    # an OpenAlex data node's values, as last fetched
            nid = self.arg("node")
            f = project_dir(pr) / "docs" / f"oadata__{nid}.json"
            if not re.fullmatch(r"[A-Za-z0-9_-]+", nid or "") or not f.exists():
                return self.send(200, '{"papers": null}')
            return self.send(200, f.read_text())
        if u.path in ("/api/search/check", "/api/search/run"):    # OpenAlex Search node (Q#)
            from . import search_oa
            q = self.arg("q")
            if u.path == "/api/search/check":
                return self.send(200, json.dumps(search_oa.check(q, store.project_papers(pr))))
            try:
                r = search_oa.run(q, self.arg("sort", "relevance"), max(1, min(200, int(self.arg("n", "25")))),
                                  cached_only=self.arg("cached") == "1")
            except (ValueError, RuntimeError) as e:
                return self.send(400, json.dumps({"error": str(e)[:300]}))
            if r:
                have = store.known_openalex(pr)
                r = {**r, "results": [{**x, "inSave": have.get(x["id"])} for x in r["results"]]}
            return self.send(200, json.dumps(r))
        if u.path == "/api/peer":                      # another project's nodes and Manual answers (linked nodes)
            other = self.arg("peer")
            if other not in project_names() or other == pr:
                return self.send(404, '{"error": "no such project"}')
            with LOCK:
                f, a = read_doc(FLOW, other), read_doc("manual/answers", other)
            return self.send(200, json.dumps({"project": other, "flow": {"nodes": (f["data"] or {}).get("nodes", [])},
                                              "answers": answers.project(f["data"], a["data"] or {}, store.current(), papers={x["id"] for x in store.project_papers(other)}),
                                              "papers": [x["id"] for x in store.project_papers(other)]}))
        if u.path == "/api/citers":                    # how many works cite one work (OpenAlex, paged; cached for the Citations node)
            wid = self.arg("id")
            if not (wid.startswith("W") and wid[1:].isdigit()):
                return self.send(400, '{"error": "send an OpenAlex work ID"}')
            from . import openalex
            try:
                return self.send(200, json.dumps({"count": len([c for c in openalex.citers(wid) if c != "W4285719527"])}))
            except Exception as e:
                return self.send(502, json.dumps({"error": str(e)[:200]}))
        if u.path in ("/api/cites", "/api/works"):     # references (store) and citing works (OpenAlex): Citations node
            from . import cites
            try:
                if u.path == "/api/cites":
                    return self.send(200, json.dumps(cites.load(pr, forward=self.arg("forward") == "1")))
                return self.send(200, json.dumps(cites.works([x for x in self.arg("ids").split(",") if x])))
            except Exception as e:
                traceback.print_exc()
                return self.send(500, json.dumps({"error": str(e)[:200]}))
        self.send(404, '{"error": "not found"}')

    def local_pdf(self, name):
        """GET /pdf/<paper id>: an uploaded PDF from data/pdfs/."""
        pid = name[:-4] if name.endswith(".pdf") else name
        f = config.PDFS / f"{pid}.pdf"
        if not all(c.isalnum() or c == "-" for c in pid) or not f.exists():
            return self.send(404, '{"error": "not found"}')
        body = f.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", "application/pdf")
        self.send_header("Content-Disposition", f"inline; filename={pid}.pdf")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def read_pdf_body(self):
        n = int(self.headers.get("Content-Length") or 0)
        if not 0 < n <= 80 * 1024 * 1024:
            return None, "send one PDF up to 80 MB"
        body = self.rfile.read(n)
        return (body, None) if body.startswith(b"%PDF") else (None, "that is not a PDF")

    def do_POST(self):
        """POST /api/projects/new {name, title, copyFrom?}   a new project (empty, or with a copy of another's flow)
        GET /api/citers?id=W…   how many works cite it (after + add, so the Citations node has them cached)
        POST /api/addpaper?id=W…[&via=citelist|cites]   an OpenAlex work joins the project ("+ add" on a Search, Citation list or Citations node)
        POST /api/citelist/read {text, cached}, /api/citelist/match {cites: [{cite, doi, title}], cached}   Citation list node
        POST /api/queue/remove?at=…          take a queued run off the queue
        POST /api/match (PDF body)           keep the PDF in data/pdfs/inbox and say which paper it looks like
        POST /api/upload?paper=&node=[&token=]   file a PDF under a paper (body, or a kept one by token); text it
        POST /api/oadata/fetch?node=         OpenAlex data node: every paper's citation count and dates, fetched fresh
        POST /api/arxiv?node= {papers: [ids]}  fetch those papers' PDFs from arXiv and text them (Full text node)
        POST /api/embed/sim {node, units}, /api/dendro {node, units, method, cut, v}   Embed similarities, Dendrogram tree
        POST /api/attrs/of {ids}, /api/attr/of {ids, id}   Attribute node: the attributes of the items on its wire, one's values
        POST /api/statements {statements: [[attribute, entity, value, value_type] or [handle, ...]], note}   append to the
                                             project's set (one ProvenanceInfo for the batch); returns the handles"""
        u = urlparse(self.path)
        if u.path == "/api/projects/new":
            return self.new_project()
        if u.path == "/api/settings":
            return self.settings()
        pr = self.project()
        if not pr:
            return self.send(404, '{"error": "no such project"}')
        if u.path in ("/api/embed/sim", "/api/dendro"):   # Embed: similarities of the items it reads, from the vector cache
            try:                                       # {node, units: [{id, text | source}]} (+ method, cut, v: Dendrogram)
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
            except ValueError:
                return self.send(400, '{"error": "send JSON"}')
            doc = embed_sim(pr, body)
            if u.path == "/api/embed/sim" or doc.get("error"):
                return self.send(200, json.dumps(doc))
            from . import dendro
            try:
                t = dendro.tree(doc, body.get("method") or "average", body.get("cut") or "none", body.get("v"))
            except ImportError:
                t = {"error": "Drawing a tree needs scipy (pip install scipy)."}
            return self.send(200, json.dumps({"embed": body.get("node"), "units": doc.get("units", []), **t}))
        if u.path in ("/api/attrs/of", "/api/attr/of"):   # Attribute node: {ids} -> its list; {ids, id} -> one attribute's values
            from . import attrs
            try:
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
            except ValueError:
                return self.send(400, '{"error": "send JSON"}')
            al, values = attrs.of_items([str(x) for x in body.get("ids") or []])
            if u.path == "/api/attrs/of":
                return self.send(200, json.dumps(al))
            v = values.get(str(body.get("id") or ""), {})
            return self.send(200, json.dumps({"values": v, "names": attrs.item_names(v) if any(a["id"] == body.get("id") and a.get("items") for a in al) else {}}))
        if u.path in ("/api/citelist/read", "/api/citelist/match"):      # Citation list node (B#)
            from . import citelist
            try:
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
            except ValueError:
                return self.send(400, '{"error": "send JSON"}')
            cached = bool(body.get("cached"))
            try:
                if u.path == "/api/citelist/read":
                    r = citelist.read(body.get("text") or "", only_cached=cached)
                    return self.send(200, json.dumps(r or {"papers": None}))
                cites = (body.get("cites") or [])[:25]
                rs = [{"cite": c.get("cite") or "", **citelist.match(c.get("cite") or "", c.get("doi") or "", c.get("title") or "", cached)}
                      for c in cites]
            except (RuntimeError, OSError) as e:
                return self.send(502, json.dumps({"error": str(e)[:300]}))
            return self.send(200, json.dumps({"results": citelist.mark(rs, pr)}))
        if u.path == "/api/addpaper":
            wid = self.arg("id")
            if not (wid.startswith("W") and wid[1:].isdigit()):
                return self.send(400, '{"error": "send an OpenAlex work ID"}')
            if wid in store.known_openalex(pr):
                return self.send(409, '{"error": "already in this project"}')
            try:
                from . import search_oa
                got = search_oa.add(pr, wid, {"citelist": "a Citation list node", "cites": "a Citations node"}.get(self.arg("via"), "an OpenAlex Search node"))
            except Exception as e:
                return self.send(502, json.dumps({"error": str(e)[:300]}))
            with LOCK:
                store_changed(pr)
            ps = store.project_papers(pr)
            pid = got["id"]
            p = next(x for x in ps if x["id"] == pid)
            return self.send(200, json.dumps({"ok": True, "paper": {"id": pid, "title": p["title"]}, "number": len(ps), "found": got}))
        if u.path == "/api/statements":                # append statements to the project's set, with provenance
            return self.write_statements(pr)
        if u.path == "/api/queue/remove":
            at = self.arg("at")
            with LOCK:
                k = len(PENDING); PENDING[:] = [r for r in PENDING if not (r.get("at") == at and r.get("project") == pr)]
                gone = k - len(PENDING); publish_status()
            return self.send(200 if gone else 404, json.dumps({"removed": gone}))
        if u.path == "/api/match":
            body, err = self.read_pdf_body()
            if err:
                return self.send(400, json.dumps({"error": err}))
            token = hashlib.sha256(body).hexdigest()[:24]
            f = config.PDFS / "inbox" / f"{token}.pdf"
            f.parent.mkdir(parents=True, exist_ok=True); f.write_bytes(body)
            try:
                from . import pdf_match
                m = pdf_match.match(f, store.project_papers(pr))
            except Exception as e:
                m = {"candidates": [], "sure": False, "pages": False, "problem": str(e)[:200]}
            return self.send(200, json.dumps({"token": token, **m}))
        if u.path == "/api/oadata/fetch":              # OpenAlex data node: citation counts and dates, fetched fresh
            nid = self.arg("node")
            if not re.fullmatch(r"[A-Za-z0-9_-]+", nid or ""):
                return self.send(400, '{"error": "say which node"}')
            from . import oadata
            try:
                d = oadata.fetch(pr)
            except Exception as e:
                return self.send(502, json.dumps({"error": str(e)[:300]}))
            (project_dir(pr) / "docs" / f"oadata__{nid}.json").write_text(json.dumps(d))
            return self.send(200, json.dumps(d))
        if u.path == "/api/arxiv":
            node = self.arg("node")
            try:
                want = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}").get("papers") or []
            except (ValueError, AttributeError):
                return self.send(400, '{"error": "send JSON"}')
            if not node or not all(c.isalnum() or c == "-" for c in node):
                return self.send(400, '{"error": "say which node"}')
            ps = {p["id"]: p for p in store.project_papers(pr)}
            jobs, none = [], []
            for pid in want:
                aid = pid in ps and arxiv.arxiv_id(ps[pid])
                (jobs.append((pid, aid)) if aid else none.append(pid))
            for pid, _ in jobs:
                set_manual(node, pid, {"value": "got", "status": "converting", "at": now(), "by": "arxiv"}, pr)
            if jobs:
                threading.Thread(target=fetch_arxiv, args=(jobs, node, pr), daemon=True).start()
            return self.send(200, json.dumps({"fetching": [j[0] for j in jobs], "noArxiv": none}))
        paper, node, token = self.arg("paper"), self.arg("node"), self.arg("token")
        if u.path != "/api/upload" or not all(c.isalnum() or c == "-" for c in paper + node + token) or not paper or not node:
            return self.send(404, '{"error": "not found"}')
        if paper not in {p["id"] for p in store.project_papers(pr)}:
            return self.send(404, '{"error": "that paper is not in this project"}')
        pdf = config.PDFS / f"{paper}.pdf"
        pdf.parent.mkdir(parents=True, exist_ok=True)
        if token:
            kept = config.PDFS / "inbox" / f"{token}.pdf"
            if not kept.exists():
                return self.send(404, '{"error": "that PDF is no longer waiting; upload it again"}')
            os.replace(kept, pdf)
        else:
            body, err = self.read_pdf_body()
            if err:
                return self.send(400, json.dumps({"error": err}))
            pdf.write_bytes(body)
        set_manual(node, paper, {"value": "got", "status": "converting", "file": pdf.name, "at": now(), "by": "upload"}, pr)
        threading.Thread(target=convert, args=(pdf, node, paper, pr), daemon=True).start()
        self.send(200, '{"ok": true}')

    def settings(self):
        """Save keys and default models given in Menu → Settings. The page never gets a key back: only whether one is set and
        whether OpenRouter accepts it (GET https://openrouter.ai/api/v1/key, free). A default model given empty goes back to
        FlowM's own default."""
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        except ValueError:
            return self.send(400, '{"error": "send JSON"}')
        out = {}
        for field, name in (("jevModel", "FLOWM_JEV_MODEL"), ("extractModel", "FLOWM_EXTRACT_MODEL")):
            if field not in body:
                continue
            v = str(body[field] or "").strip()
            if any(c.isspace() for c in v) or len(v) > 120:
                return self.send(400, json.dumps({"error": "A model id has no spaces, like deepseek/deepseek-v4.1-flash."}))
            with LOCK:
                config.set_key(name, v)
        for field, name in (("openrouter", "OPENROUTER_API_KEY"), ("openalex", "OPENALEX_API_KEY")):
            if field not in body:
                continue
            v = str(body[field] or "").strip()
            if v and (any(c.isspace() for c in v) or len(v) > 300):
                return self.send(400, json.dumps({"error": f"That doesn't look like a key (it has spaces or is very long)."}))
            if field == "openrouter" and v:
                try:
                    req = urllib.request.Request(config.OPENROUTER_URL + "/v1/key", headers={"Authorization": f"Bearer {v}"})
                    with urllib.request.urlopen(req, timeout=20) as r:
                        info = json.load(r).get("data") or {}
                    out["checked"] = {"ok": True, "limitRemaining": info.get("limit_remaining"), "usage": info.get("usage")}
                except urllib.error.HTTPError as e:
                    if e.code in (401, 403):
                        return self.send(400, '{"error": "OpenRouter didn\'t accept that key: check it was copied whole."}')
                    out["checked"] = {"ok": None, "why": f"OpenRouter answered {e.code}; saved anyway"}
                except OSError:
                    out["checked"] = {"ok": None, "why": "couldn't reach OpenRouter to check it; saved anyway"}
            with LOCK:
                config.set_key(name, v)
        return self.send(200, json.dumps({"ok": True, **out, "openrouter": bool(config.get("OPENROUTER_API_KEY")),
                                          "openalex": bool(config.get("OPENALEX_API_KEY")), **models()}))

    def new_project(self):
        """A new project with a starter flow: a Papers node and an OpenAlex Search node to find papers with, or a copy of
        another project's flow (nodes and wiring only: no answers, results or links)."""
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        except ValueError:
            return self.send(400, '{"error": "send JSON"}')
        name, src = (body.get("name") or "").strip(), body.get("copyFrom") or ""
        if src and not store.project(src):
            return self.send(404, '{"error": "no project to copy from"}')
        with LOCK:
            try:
                meta = store.new_project(name, body.get("title") or "")
            except ValueError as e:
                return self.send(400, json.dumps({"error": str(e)}))
            stamp = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
            if src:
                f = read_doc("flows/flow", src)["data"] or {}
                nodes = [{k: v for k, v in n.items() if k != "link"} for n in f.get("nodes", [])]
                flow = {"name": meta["title"], "schema": f.get("schema", 2), "nodes": nodes, "edges": f.get("edges", []),
                        "panels": f.get("panels", {}), "applied": [], "updated": stamp}
            else:
                flow = {"name": meta["title"], "schema": 2, "applied": [], "panels": {}, "updated": stamp, "edges": [],
                        "nodes": [{"id": "src", "kind": "source", "code": "P1", "title": "Papers", "x": 0, "y": 0, "editedAt": stamp},
                                  {"id": "search1", "kind": "search", "code": "Q1", "title": "Find papers", "question": "", "query": "",
                                   "sort": "relevance", "topN": 25, "x": 0, "y": 260, "editedAt": stamp}]}
            write_doc("flows/flow", flow, name)
            store_changed(name)
        return self.send(200, json.dumps({"ok": True, "project": name, "title": meta["title"]}))

    def write_statements(self, pr):
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        except ValueError:
            return self.send(400, '{"error": "send JSON"}')
        sts, note = body.get("statements"), str(body.get("note") or "").strip()
        uid = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
        if not isinstance(sts, list) or not sts or len(sts) > 5000 or not note:
            return self.send(400, '{"error": "send 1 to 5000 statements and a note"}')
        rows = []
        for st in sts:
            if not isinstance(st, list) or len(st) not in (4, 5) or not all(isinstance(x, str) for x in st):
                return self.send(400, '{"error": "each statement: [attribute, entity, value, value_type], or with a handle first"}')
            *ids, v, t = st
            if t not in ("str", "uuid") or not all(uid.fullmatch(x) for x in ids) or (t == "uuid" and not uid.fullmatch(v)):
                return self.send(400, json.dumps({"error": "ids must be UUIDs; value_type str or uuid", "statement": st}))
            if st[-4] == store.REMOVAL:            # a removal happens when it reaches the server (a device's clock can run ahead)
                st = [*st[:-2], dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "str"]
            rows.append(tuple(st))
        meta = store.project(pr) or {}
        handles = store.write(meta.get("set") or f"{pr}.csv", rows, note[:500])
        with LOCK:
            store_changed(pr)                          # other devices read the store again
        return self.send(200, json.dumps({"handles": handles, "version": store.version()}))

    def do_PUT(self):
        path, pr = self.doc_path(), self.project()
        if not pr:
            return self.send(404, '{"error": "no such project"}')
        if not path or path in SERVER_ONLY:            # status, the run log and the change signal: the server's own
            return self.send(403, '{"error": "read-only document"}')
        try:
            data = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)))
            assert isinstance(data, dict)
        except Exception:
            return self.send(400, '{"error": "send one JSON object"}')
        with LOCK:
            if path == FLOW:
                cur = read_doc(path, pr)
                base = data.pop("base", None)
                if cur["exists"] and base != (cur["data"] or {}).get("updated"):
                    # this device's copy is older than the saved flow (another device saved since): refuse, so a stale
                    # page can never overwrite newer work; the page reloads to the newer flow
                    return self.send(409, '{"error": "the flow changed on another device; reload"}')
                if cur["exists"]:                      # every replaced version is kept (the last 500)
                    hist = project_dir(pr) / "history"; hist.mkdir(exist_ok=True)
                    (hist / f"flow-{dt.datetime.now().strftime('%Y%m%d-%H%M%S-%f')}.json").write_text(json.dumps(cur["data"]))
                    for old in sorted(hist.glob("flow-*.json"))[:-500]:
                        old.unlink()
                adds = read_doc("flows/additions", pr)  # a save from a page that hadn't seen an addition yet keeps it
                if adds["exists"]:
                    data = apply_additions(data, adds["data"])
            if path == "runs/request":
                data["project"] = pr
            version = write_doc(path, data, pr)
            if path == "flows/additions":             # applied straight away, whether or not a page is open
                cur = read_doc(FLOW, pr)
                if cur["exists"]:
                    write_doc(FLOW, apply_additions(cur["data"], data), pr)
        if path == "runs/request":
            with LOCK:
                PENDING.append(data); publish_status()
            RUNS.put(data)
        self.send(200, json.dumps({"version": version}))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default=config.HOST)
    ap.add_argument("--port", type=int, default=config.PORT)
    a = ap.parse_args()
    if not store.projects():
        raise SystemExit(f"no projects in {config.PROJECTS}: see README (Projects)")
    threading.Thread(target=runner, daemon=True).start()
    print(f"FlowM on http://{a.host}:{a.port}/  (data: {config.DATA})", flush=True)
    ThreadingHTTPServer((a.host, a.port), Handler).serve_forever()


if __name__ == "__main__":
    main()

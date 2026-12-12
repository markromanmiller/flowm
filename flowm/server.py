#!/usr/bin/env python3
"""FlowM's server: serves the editor page (web/flow.html) and keeps each project's documents.

The page talks to a small document store (the shim in HEAD below gives it `claude.use("db")`, an API it had when it
began life as a claude.ai artifact). Documents are JSON files in data/projects/<project>/docs/; the page polls them.
    flows/flow        the flow: nodes, edges, panels                   (written by the page)
    flows/additions   nodes/arrows/patches proposed from outside       (written by an agent; merged once each)
    manual/answers    what the page keeps that isn't statements yet: {node: {item: {...}}}  (written by the page)
    runs/request      a run request; starts a run                       (written by the page)
    runs/status       the current or last run and the queue             (written by the server)
    runs/log          when the last run was, its calls and cost; when each item was last asked  (written by flowm/execute.py)
    store/changed     a signal: statements changed, read them again     (written by the server)
A library adds its own docs (DOCS) and endpoints (flowm/papers_http.py). The items and everything said about them
(GET /api/statements) are read from the store, not a doc.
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
from . import answers, config, kinds, lookup, routes, sources, store, trunky_sets  # noqa: E402

LIBS = sources.load()       # the libraries (config.LIBRARIES): their texts, nouns, endpoints, docs

FLOW = "flows/flow"
ALLOWED = {FLOW, "flows/additions", "runs/request", "runs/status", "runs/plan", "runs/log", "store/changed", "manual/answers",
           *(d for lib in LIBS for d in getattr(lib, "DOCS", ()))}
SERVER_ONLY = ("runs/status", "runs/log", "store/changed")   # written by the server and the executor only
LOCK = threading.Lock()
LOOKING = threading.Lock()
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


def store_changed(project):
    """Tell open pages that statements changed (store/changed): they read them again. A signal only: what changed is in
    the store. Call with LOCK held."""
    write_doc("store/changed", {"at": now(), "version": store.version()}, project)


def embed_sim(project, body):
    """An Embed node's similarity doc for the items it reads now ({node, units: [{id, text | source}]}): each text's
    vector from the cache (flowm/embed.py, by model and text); a text not embedded yet is left out (a run embeds it).
    Nothing is stored."""
    from . import embed as E
    fl = read_doc(FLOW, project)["data"] or {}
    n = next((x for x in fl.get("nodes", []) if x["id"] == body.get("node") and x["kind"] == "embed"), None)
    if not n:
        return {"error": "No such Embed node."}
    model, units, label = config.model_of(n), [], body.get("label")
    for u in body.get("units") or []:
        if u.get("source"):
            got = sources.read(project, u.get("id"), u["source"])
            t = got[0] if got else ""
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
        write_doc("runs/status", {**STATUS.get(s, {}), "queue": [{k: r.get(k) for k in ("at", "items", "nodes", "run", "round") if k in r} for r in PENDING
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
        out = set(a.get("removeNodes", []))             # nodes taken out (by id), with their arrows: e.g. moved to another project
        if out & ids:                                   # a page that hasn't seen this must not save them back: its base goes stale
            flow["nodes"] = [n for n in flow["nodes"] if n["id"] not in out]
            flow["updated"] = dt.datetime.now(dt.timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
        gone = set(a.get("removeEdges", []))            # arrows taken out (by id), e.g. when re-gating a node
        flow["edges"] = [e for e in flow.get("edges", []) if e["id"] not in gone and e["from"] not in out and e["to"] not in out]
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
        items = req.get("items") or "all"
        pr = req["project"]
        if not isinstance(req.get("asks"), list):     # a run asked for without a plan (an agent): the page plans it
            with LOCK:
                publish_status(pr, state="waiting for a page", items=items, nodes=req.get("nodes") or [], requestedAt=req.get("at"))
            continue
        only = [x for x in (req.get("nodes") or []) if isinstance(x, str) and x.replace("-", "").replace("_", "").isalnum()]
        started = now()
        rnd = {k: req[k] for k in ("run", "round") if k in req}    # a planned run: the page plans each round, this asks it
        with LOCK:
            publish_status(pr, state="running", items=items, nodes=only, startedAt=started, **rnd)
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
                            publish_status(pr, state="running", items=items, nodes=only, startedAt=started, progress=prog, **rnd)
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
            publish_status(pr, state=state, items=items, nodes=only, startedAt=started, requestedAt=req.get("at"), finishedAt=now(), log=tail,
                           **rnd, **({"done": done} if done else {}))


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
            head += "<script>window.FLOWM_KINDS = " + json.dumps(kinds.read()).replace("<", "\\u003c") + ";</script>"   # the node kinds, from the store
            return self.send(200, head + (config.WEB / "flow.html").read_text() + "</body></html>", "text/html")
        if u.path == "/api/settings":                  # which keys are set (never the keys themselves)
            return self.send(200, json.dumps({"openrouter": bool(config.get("OPENROUTER_API_KEY")),
                                              "openalex": bool(config.get("OPENALEX_API_KEY")), **models()}))
        if u.path == "/api/projects":
            return self.send(200, json.dumps({"projects": project_names(), "default": store.default_project(),
                                              "titles": {p["name"]: p.get("title", "") for p in store.projects()},
                                              "protected": lookup.protected_projects()}))
        pr = self.project()
        if not pr:
            return self.send(404, '{"error": "no such project"}')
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
            return self.send(200, json.dumps({"version": v, "set": meta.get("set"), "root": meta.get("review"),
                                              "statements": store.project_statements(pr)}))
        if u.path == "/api/statements/recent":         # the writes sidebar: the project's latest batches, in shorthand
            return self.send(200, json.dumps({"batches": store.recent_writes((store.project(pr) or {}).get("set"))}))
        if u.path == "/api/trunky/sets":               # the Trunky set node: set files in the readable directories
            return self.send(200, json.dumps({"sets": trunky_sets.sets(pr)}))
        if u.path == "/api/trunky/set":                # one set's statements and the names of what they mention
            d = trunky_sets.read_set(self.arg("dir") or "", self.arg("file") or "", pr, every=self.arg("all") == "1")
            return self.send(200, json.dumps(d)) if d else self.send(404, '{"error": "not a readable set"}')
        if u.path == "/api/peer":                      # another project's nodes and Manual answers (linked nodes)
            other = self.arg("peer")
            if other not in project_names() or other == pr:
                return self.send(404, '{"error": "no such project"}')
            with LOCK:
                f, a = read_doc(FLOW, other), read_doc("manual/answers", other)
            return self.send(200, json.dumps({"project": other, "flow": {"nodes": (f["data"] or {}).get("nodes", [])},
                                              "answers": answers.project(f["data"], a["data"] or {}, store.current(), included=set(store.project_items(other)))}))
        for lib in LIBS:                               # a library's own endpoints (papers: search, citations, PDFs...)
            if hasattr(lib, "get") and lib.get(self, u, pr, sys.modules[__name__]) is not False:
                return
        self.send(404, '{"error": "not found"}')

    def read_pdf_body(self):
        n = int(self.headers.get("Content-Length") or 0)
        if not 0 < n <= 80 * 1024 * 1024:
            return None, "send one PDF up to 80 MB"
        body = self.rfile.read(n)
        return (body, None) if body.startswith(b"%PDF") else (None, "that is not a PDF")

    def do_POST(self):
        """POST /api/projects/new {name, title, copyFrom?}   a new project (empty, or with a copy of another's flow)
        POST /api/queue/remove?at=…          take a queued run off the queue
        POST /api/embed/sim {node, units}, /api/dendro {node, units, method, cut, v}   Embed similarities, Dendrogram tree
        POST /api/attrs/of {ids}, /api/attr/of {ids, id}   Attribute node: the attributes of the items on its wire, one's values
        POST /api/statements {statements: [[attribute, entity, value, value_type] or [handle, ...]], note}   append to the
                                             project's set (one ProvenanceInfo for the batch); returns the handles
        A library's own endpoints are in its module (flowm/papers_http.py)."""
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
        if u.path == "/api/statements":                # append statements to the project's set, with provenance
            return self.write_statements(pr)
        if u.path == "/api/ask/sync":                  # Writes: {nodes}: each Ask's attribute (minted if new), its current answers copied there
            from . import calls as C, vocab as V
            try:
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
            except ValueError:
                return self.send(400, '{"error": "send JSON"}')
            flow = read_doc(FLOW, pr).get("data") or {}
            nodes, out, k = C.with_inputs(flow, pr), {}, 0
            for nid in [str(x) for x in body.get("nodes") or []][:50]:
                n = nodes.get(nid)
                if not n or n.get("kind") not in ("noul", "choice", "extract") or not (str(n.get("target") or "").strip() or (n.get("terms") or {}).get("attr")):
                    continue
                attr = C.named_attr(pr, n)
                out[nid] = attr
                rows = store.current(nil=True)
                item = next((r["entity"] for r in rows if r["attribute"] == store.FLOWM_NODE_ID and r["value"] == f"{pr}/{nid}"), None)
                call = next((r["value"] for r in rows if r["entity"] == item and r["attribute"] == V.CURRENT_CALL), None) if item else None
                if attr and call:
                    k += C.sync_named(pr, n, call, {r["entity"] for r in rows if r["attribute"] == call})
            if out:
                with LOCK:
                    store_changed(pr)
            return self.send(200, json.dumps({"attrs": out, "written": k}))
        if u.path == "/api/lookup":                    # fetch a look-up slot's values (flowm/lookup.py): {attr, ids, refresh}
            try:
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
            except ValueError:
                return self.send(400, '{"error": "send JSON"}')
            with LOOKING:                              # one look-up at a time: a web service's limits are per token
                rep = lookup.run(pr, str(body.get("attr") or ""), [str(x) for x in body.get("ids") or []][:200], bool(body.get("refresh")))
            if rep.get("slots"):
                with LOCK:
                    store_changed(pr)
            return self.send(200 if not rep.get("error") else 409, json.dumps(rep))
        if u.path in ("/api/csv/file", "/api/csv/plan"):   # CSV sheet node (flowm/csvsheet.py): the file, then how it maps
            from . import csvsheet
            n = int(self.headers.get("Content-Length") or 0)
            if n > csvsheet.MAX_BYTES:
                return self.send(413, '{"error": "That file is over 20 MB."}')
            data = self.rfile.read(n)
            if u.path == "/api/csv/file":
                node = self.arg("node") or ""
                if not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", node):
                    return self.send(400, '{"error": "which node?"}')
                return self.send(200, json.dumps(csvsheet.save_file(pr, node, (self.arg("name") or "")[:200], data)))
            try:
                body = json.loads(data or b"{}")
            except ValueError:
                return self.send(400, '{"error": "send JSON"}')
            node = str(body.get("node") or "")
            if not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", node):
                return self.send(400, '{"error": "which node?"}')
            rep = csvsheet.plan(pr, node, body.get("spec") or {}, bool(body.get("write")))
            if body.get("write") and not rep.get("error"):
                with LOCK:
                    store_changed(pr)
            return self.send(200, json.dumps(rep))
        if u.path == "/api/queue/remove":
            at = self.arg("at")
            with LOCK:
                k = len(PENDING); PENDING[:] = [r for r in PENDING if not (r.get("at") == at and r.get("project") == pr)]
                gone = k - len(PENDING); publish_status()
            return self.send(200 if gone else 404, json.dumps({"removed": gone}))
        for lib in LIBS:                               # a library's own endpoints
            if hasattr(lib, "post") and lib.post(self, u, pr, sys.modules[__name__]) is not False:
                return
        self.send(404, '{"error": "not found"}')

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
        """A new project with a starter flow (each library's starter nodes: for papers, a Papers node and an OpenAlex Search
        node), or a copy of another project's flow (nodes and wiring only: no answers, results or links)."""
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
                        "nodes": [x for lib in LIBS if hasattr(lib, "starter_nodes") for x in lib.starter_nodes(stamp)]}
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
            if path in (FLOW, "flows/additions"):     # every node is an item with its kind (flowm/kinds.py)
                try:
                    if kinds.ensure_nodes(pr, read_doc(FLOW, pr)["data"]):
                        store_changed(pr)
                except Exception:
                    traceback.print_exc()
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

#!/usr/bin/env python3
"""Run a project's flow on its papers, the way the planner plans it:

  in rounds, until nothing more can be asked: every Jev question that reads the same text goes in ONE Jev call per
  paper, gated or not (Jev bills the text once and output is free, so a speculative question costs little); every
  extraction question whose gates pass goes in ONE DeepSeek call per paper and text, answered with verbatim passages.
  A question wired from a concatenation node reads that node's joined answers instead of the paper, so it waits for
  them. Gates: route (any arrow), and (every arrow), concatenation (any; joins the reached answers).

    python3 -m flowm.runner --project=<name> [--papers=all|<id>,<id>] [--nodes=<id>,<id>]

It reads the project's flow (docs/flows__flow.json) and Manual answers (docs/manual__answers.json) and writes results to
docs/runs__latest.json. A run of some papers replaces only their results and keeps the others. Results: answers, which
nodes each paper reached, passages with fuzzy-match scores, cost. The server starts runs; "@progress {...}" lines on
stdout report progress. Models: each question node's own Model field; an empty one
uses this FlowM's default (FLOWM_JEV_MODEL, FLOWM_EXTRACT_MODEL; Menu → Settings).

Extraction answers are also written to the project's set as Trunky statements (flowm/calls.py): each fresh answer under
the call the node's text makes, each item of a many-answer extraction as its own item, whose id goes on the item in
runs/latest. When a new call answers a paper, the earlier call's answer moves to the answer's "old" list, which the
node's "old" port carries.

Pairs nodes make one item per ordered pair of papers reaching them (ids in the set, flowm/calls.py pair_ids); a Fill
node fills its template in for each pair. Which papers pair up is known only once every paper's gates are, so questions
reading a Fill are asked in a last pass over the papers that reach a Pairs node.

Embed nodes get a vector for each text wired into them (each paper's title + abstract when no text is wired in; an
Attribute or Concatenate node's text; each answer of a multi-answer extraction; each pair of a Fill), cached on disk by
model and text (flowm/embed.py). After the run, each Embed node's cosine similarities among everything that reached it
go to docs/embeddings__<node>.json.
"""
import datetime as dt, functools, hashlib, json, os, re, sys, urllib.request
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent)); __package__ = "flowm"
from . import answers, calls as C, config, fulltext, routes, store  # noqa: E402
from . import quotes as Q  # noqa: E402  fuzzy matcher for quoted passages
from . import embed as E  # noqa: E402  Embed nodes: vectors and similarity

PROJECT = next((a.split("=", 1)[1] for a in sys.argv[1:] if a.startswith("--project=")), "") or store.default_project()
PAPERS = store.project_papers(PROJECT)
DOCS = config.PROJECTS / PROJECT / "docs"
RULE = ("Each passage must be one continuous stretch of the paper's text, copied exactly, character for character, with "
        "no paraphrasing and no \"...\". If the support comes from several places in the paper, give each place as its own "
        "item in the list; never join separate stretches into one string. At most three passages per answer, each at most "
        "two sentences.")


def post(url, body):
    req = urllib.request.Request(url, data=json.dumps(body).encode(),
                                 headers={"Authorization": f"Bearer {config.openrouter_key()}", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=300) as r:
        return json.load(r)


def text_of(p, which):
    ab = f"Title: {p['title']}\n\nAbstract: {p['abstract']}"
    if which == "title + abstract":
        return ab, "title + abstract"
    f = fulltext.path(p["id"])
    return (f.read_text(), "full text") if f.exists() else (ab, "title + abstract (no full text)")


def jev_round(nodes, state, used):        # nodes: all asked with one model (groups are split by model)
    qs = {}
    for n in nodes:
        if n["kind"] == "noul":
            qs[n["id"]] = {"type": "noul", "instructions": n.get("question") or n.get("title"),
                           "criteria": {"true": n.get("trueCrit") or "yes", "false": n.get("falseCrit") or "no"}}
        else:
            opts = {o["name"]: o.get("criterion") or None for o in n.get("options", []) if o.get("name")}
            qs[n["id"]] = {"type": "choice", "instructions": n.get("question") or n.get("title"), "criteria": opts}
    r = post(config.OPENROUTER_URL + "/alpha/decisions", {"model": config.model_of(nodes[0]), "questions": qs, "state": state})
    out = {}
    for n in nodes:
        a = r["answers"].get(n["id"], {})
        out[n["id"]] = {"noul": a.get("noul")} if n["kind"] == "noul" else {"choice": a.get("choice"), "probabilities": a.get("probabilities")}
        out[n["id"]].update(confidence=a.get("confidence"), input=used)
    return out, (r.get("usage") or {}).get("cost", 0)


def answer_schema(nodes):
    """Strict JSON Schema for one extraction call: one required key per question id, each with exactly the answer shape
    that question expects (a multi-answer question: items, each with text, passages and the question's item fields)."""
    strs = {"type": "array", "items": {"type": "string"}}
    obj = lambda props: {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}
    props = {}
    for n in nodes:
        if n.get("multi"):
            item = {"text": {"type": "string"}, "quotes": strs}
            for f in n.get("itemFields", []):
                if not f.get("name") or f["name"] in item:
                    continue
                opts = [o["name"] for o in f.get("options", []) if o.get("name")]
                if opts:                               # a fixed list: exactly one of the options, or "other" + a name for it
                    item[f["name"]] = {"type": "string", "enum": opts + ["other"]}
                    item[f["name"] + "_other"] = {"type": "string"}
                else:
                    item[f["name"]] = {"type": "string"}
            props[n["id"]] = obj({"items": {"type": "array", "items": obj(item)}})
        else:
            props[n["id"]] = obj({"answer": {"type": "string"}, "quotes": strs})
    return obj(props)


def extract_round(nodes, text, used):
    lines = []
    for n in nodes:
        def field_desc(f):
            opts = [o for o in f.get("options", []) if o.get("name")]
            if not opts:
                return f', "{f["name"]}": <{f.get("question") or f["name"]}>'
            listing = "; ".join(f'"{o["name"]}" = {o.get("criterion") or o["name"]}' for o in opts)
            return (f', "{f["name"]}": <{f.get("question") or f["name"]}: exactly one of {listing}; or "other" if none fits>'
                    f', "{f["name"]}_other": <if "other": a short name for it; otherwise "">')
        shape = ('{"items": [{"text": <one answer>, "quotes": [<passage>, ...]' +
                 "".join(field_desc(f) for f in n.get("itemFields", []) if f.get("name")) +
                 "}, ...]}") if n.get("multi") else '{"answer": <text>, "quotes": [<passage>, ...]}'
        lines.append(f'{n["id"]}: {n.get("question") or n.get("title")}\n   reply shape: {shape}')
    what = "research paper" if not used.startswith("concatenated") else "set of earlier answers about a research paper"
    prompt = (f"Below is a {what}. Answer each question from it only, in plain descriptive sentences; if it does not say, "
              "answer \"not stated\" with no passages. Support each answer with passages from it. " + RULE +
              " Reply with one JSON object whose keys are the question ids.\n\nQUESTIONS:\n" + "\n".join(lines) +
              "\n\nTEXT:\n" + text)
    data, spent, err = None, 0.0, None
    for attempt in range(2):                         # a cut-off or malformed answer is asked once more
        r = post(config.OPENROUTER_URL + "/v1/chat/completions", {"model": config.model_of(nodes[0]), "temperature": 0,
                 "max_tokens": 8000, "reasoning": {"enabled": False}, "usage": {"include": True},
                 # the provider enforces the exact shape; only providers that can do so, cheapest first
                 "response_format": {"type": "json_schema", "json_schema": {"name": "answers", "strict": True, "schema": answer_schema(nodes)}},
                 "provider": {"require_parameters": True, "sort": "price"},
                 "messages": [{"role": "user", "content": prompt}]})
        spent += (r.get("usage") or {}).get("cost", 0)
        content = r["choices"][0]["message"].get("content") or "{}"
        m = re.search(r"\{.*\}", content, re.S)
        try:
            data = json.loads(m.group(0)) if m else {}
            break
        except json.JSONDecodeError as e:
            err = f"{e} (finish: {r['choices'][0].get('finish_reason')})"
    if data is None:
        return {n["id"]: ({"items": [], "error": err} if n.get("multi") else {"answer": f"[the model's answer could not be read: {err}]", "quotes": []})
                for n in nodes}, spent
    check = lambda qs: [{"quote": q, "score": Q.fuzzy(q, text)[0]} for q in (qs or []) if isinstance(q, str)]
    out = {}
    low = {str(k).lower(): v for k, v in data.items()}
    for n in nodes:                                  # the model may key an answer by id or by code, in any case
        v = data.get(n["id"]) or low.get(n["id"].lower()) or low.get(str(n.get("code", "")).lower()) or \
            (next(iter(data.values())) if len(nodes) == 1 and len(data) == 1 else None) or {}
        if n.get("multi"):
            items = v.get("items", []) if isinstance(v, dict) else v if isinstance(v, list) else []   # wrapped or a bare list
            out[n["id"]] = {"items": [{**{k: x for k, x in it.items() if k not in ("text", "quotes")}, "text": it.get("text"),
                                       "quotes": check(it.get("quotes"))} for it in items if isinstance(it, dict)], "input": used}
        else:
            out[n["id"]] = {"answer": v.get("answer") if isinstance(v, dict) else v, "quotes": check((v or {}).get("quotes") if isinstance(v, dict) else []), "input": used}
    return out, spent


def passes(edge, src, res):
    """Does the answer to src let this arrow fire?"""
    a = res.get(src["id"])
    if a is None:
        return False
    port = edge.get("port")
    if src["kind"] == "sheet":                         # a Sheet column (col:<id>): fires when the paper's cell is filled
        if port == "rows":                             # the rows port: the whole row, fires when any cell is filled
            return any(str(v or "").strip() for v in (a.get("cells") or {}).values())
        return bool(str((a.get("cells") or {}).get(str(port or "")[4:]) or "").strip())
    if src["kind"] == "manual" and isinstance(a.get("items"), dict):   # sorted per item: fires if ANY item has it
        vs = [str((x or {}).get("value") or "").strip() for x in a["items"].values()]
        return any(vs) if port in ("value", "answered") or src.get("answerKind") == "text" else port in vs
    if src["kind"] == "extract" and port == "old":     # the answers of the node's earlier calls
        return any(o.get("items") if src.get("multi") else str(o.get("answer") or "").strip() for o in a.get("old") or [])
    if src["kind"] in ("manual", "fulltext"):          # your answer at a Manual or Full text node
        v = a.get("value")
        if src.get("answerKind") == "full text" or src["kind"] == "fulltext":
            return (v == "got" and a.get("status") == "ready") if port == "got" else v == "cannot"
        if src.get("answerKind") == "text":
            return bool(str(v or "").strip())
        return bool(str(v or "").strip()) if port == "value" else v == port   # "answer" port: whichever option
    if src["kind"] == "noul":
        p = a.get("noul") or 0
        th = float(src.get("threshold") or 0.5)
        return p >= th if port == "yes" else p < th
    if src["kind"] == "choice":
        if port == "value":                            # the "answer" port: fires with whichever option it got
            return bool(a.get("perItem")) if a.get("perItem") is not None else bool(a.get("choice"))
        if a.get("perItem") is not None:              # asked of each answer: fires if ANY answer got this option
            return any(it.get("choice") == port for it in a["perItem"])
        return a.get("choice") == port
    if src.get("multi"):
        if port and "=" in port:                       # an option port: fires if ANY answer has that value
            field, value = port.split("=", 1)
            return any(it.get(field) == value for it in a.get("items", []))
        return bool(a.get("items"))
    ans = (a.get("answer") or "").strip().lower()
    return bool(ans) and not ans.startswith("not stated")


ASKED_WITH = {"noul": ("question", "title", "trueCrit", "falseCrit", "input", "model"),
              "choice": ("question", "title", "options", "input", "model"),
              "extract": ("question", "title", "target", "multi", "itemFields", "quotes", "input", "model")}


def sig(n):
    """What an answer depends on: the node's wording, input and model (not its position, arrows, threshold or notes).
    A stored answer with the same signature is reused; wiring and thresholds are applied to stored answers."""
    import hashlib
    keys = ASKED_WITH.get(n["kind"], ())
    return hashlib.sha1(json.dumps({k: n.get(k) for k in keys}, sort_keys=True).encode()).hexdigest()[:12]


class NotReady(Exception):
    """The flow can't run as it stands (e.g. a question with no text); the message says what to change."""


def main():
    only = next((a.split("=", 1)[1] for a in sys.argv[1:] if a.startswith("--nodes=")), "")
    pick = next((a.split("=", 1)[1] for a in sys.argv[1:] if a.startswith("--papers=")), "all")
    flow = json.loads((DOCS / "flows__flow.json").read_text())
    flow = flow.get("data", flow)
    out_path = DOCS / "runs__latest.json"
    prev = json.loads(out_path.read_text()) if out_path.exists() else {}
    prev = prev.get("data", prev)
    mf = DOCS / "manual__answers.json"                               # answers given at Manual nodes
    manual = json.loads(mf.read_text()) if mf.exists() else {}
    manual = manual.get("data", manual) if isinstance(manual, dict) else {}
    manual = answers.project(flow, manual, store.current(), papers={p["id"] for p in PAPERS})   # nodes with terms: statements
    todo_papers = PAPERS if pick == "all" else [p for p in PAPERS if p["id"] in pick.split(",")]
    off = {n["id"] for n in flow["nodes"] if n.get("inactive")}      # inactive nodes are not run, and their arrows are dropped
    flow["nodes"] = [n for n in flow["nodes"] if n["id"] not in off]
    flow["edges"] = [e for e in flow["edges"] if e["from"] not in off and e["to"] not in off]
    flow["edges"] = routes.through(flow["nodes"], flow["edges"])        # route points: a wire out of one is the wire into it
    flow["nodes"] = [n for n in flow["nodes"] if n.get("kind") != "route"]
    nodes = {n["id"]: n for n in flow["nodes"]}
    for n in nodes.values():                                  # an empty Model field: this FlowM's default (as the page shows it)
        if n["kind"] in ASKED_WITH:
            n["model"] = config.model_of(n)
    flow["edges"] = [e for e in flow["edges"] if nodes.get(e["from"], {}).get("kind") != "rank"]   # a Rank's order wire sorts a queue on the page; it never gates
    GATES = ("join", "and", "concat", "sketch", "source", "map", "rank", "attr", "cluster", "cites", "search", "citelist", "match", "pairs", "fill", "embed", "dendro", "oadata", "plot", "limit", "filter", "follow", "set", "rjoin")        # embed: calls the embeddings endpoint, never a question; rank: ordered on the page, no call
    norm = lambda v: str(v if v is not None else "").strip().lower()

    allowed = set(nodes)                                      # --nodes: ask only these and what they wait on
    if only:
        allowed, stack = set(), [x for x in only.split(",") if x in nodes]
        while stack:
            x = stack.pop()
            if x not in allowed:
                allowed.add(x); stack += [e["from"] for e in flow["edges"] if e["to"] == x]
    blank = [n.get("code") or nid for nid, n in nodes.items() if nid in allowed and n["kind"] in ("noul", "choice", "extract")
             and not str(n.get("question") or "").strip()]
    if blank:                                                 # nothing to ask: stop before any call is made
        raise NotReady(f"{', '.join(blank)} {'has' if len(blank) == 1 else 'have'} no question yet: write one, or make "
                       f"{'it' if len(blank) == 1 else 'them'} inactive (⏸). Nothing was run.")
    results, reached = dict(prev.get("results", {})), dict(prev.get("reached", {}))
    paper_ran = dict(prev.get("paperRanAt", {}))
    cost, calls = 0.0, 0
    call_of = {}                                            # node id -> the call its text makes (flowm/calls.py)
    stamp = dt.datetime.now().astimezone().isoformat(timespec="seconds")
    sigs = {nid: sig(n) for nid, n in nodes.items()}
    ins_of = lambda nid: [e for e in flow["edges"] if e["to"] == nid]
    order = lambda es: sorted(es, key=lambda e: (nodes[e["from"]].get("y", 0), nodes[e["from"]].get("x", 0)))

    def match_src(nid):
        """The multi-answer extraction a Match node links the items of (its current items are what it passes on)."""
        return next((e["from"] for e in ins_of(nid) if nodes[e["from"]]["kind"] == "extract" and nodes[e["from"]].get("multi")
                     and e.get("port") in ("answered", "old")), None)

    def attr_items(n):
        """(port kind, extraction id) when an Attribute node reads the items of a multi-answer extraction wired into it
        (straight, or through a Match node: then the extraction's current items)."""
        for e in ins_of(n["id"]):
            m = nodes[e["from"]]
            if m["kind"] == "extract" and m.get("multi") and e.get("port") in ("answered", "old"):
                return ("items" if e["port"] == "answered" else "olditems", e["from"])
            if m["kind"] == "match" and match_src(m["id"]):
                return ("items", match_src(m["id"]))
        return None

    def source_of(n):
        """What a question reads: a concatenation node wired into it, else the paper (title + abstract or full text)."""
        c = next((e["from"] for e in ins_of(n["id"]) if nodes[e["from"]]["kind"] == "concat"), None)
        if c:
            return ("concat", c)
        c = next((e["from"] for e in ins_of(n["id"]) if nodes[e["from"]]["kind"] == "fill"), None)
        if c and n["kind"] in ("noul", "choice"):          # a Fill node: once per pair, reading the pair's filled-in text
            return ("fill", c)
        c = next((e["from"] for e in ins_of(n["id"]) if nodes[e["from"]]["kind"] == "attr"), None)
        if c:                                              # an Attribute node wired in: the question reads that attribute
            return ("attritems", c) if n["kind"] in ("noul", "choice") and attr_items(nodes[c]) else ("attr", c)
        it = next((e for e in ins_of(n["id"]) if n["kind"] in ("noul", "choice") and nodes[e["from"]].get("multi")
                   and nodes[e["from"]]["kind"] == "extract" and e.get("port") in ("answered", "old")), None)
        if not it and n["kind"] in ("noul", "choice"):    # straight from a Match node: once per current item
            mm = next((e["from"] for e in ins_of(n["id"]) if nodes[e["from"]]["kind"] == "match" and match_src(e["from"])), None)
            if mm:
                return ("items", match_src(mm))
        return ("items" if it["port"] == "answered" else "olditems", it["from"]) if it else ("paper", n.get("input") or ("full text" if n["kind"] == "extract" else "title + abstract"))

    import time as _time

    def save():
        """Write everything so far to out_path (atomically: a temp file renamed over it), so a run stopped partway keeps
        the papers it finished. Returns how long the write took, in ms."""
        t0 = _time.perf_counter()
        pdfs = {q["id"]: f"/pdf/{q['id']}" for q in PAPERS if (config.PDFS / f"{q['id']}.pdf").exists()}   # uploaded PDFs
        out = {"ranAt": stamp, "flowUpdated": flow.get("updated"), "paperRanAt": paper_ran,
               "papers": [{"id": q["id"], "title": q["title"], "abstract": q.get("abstract", ""), "pdf": pdfs.get(q["id"]), "fullText": fulltext.has(q["id"])} for q in PAPERS],
               "results": results, "reached": reached, "lastCalls": calls, "lastCost": round(cost, 5),
               "calls": prev.get("calls", 0) + calls, "cost": round(prev.get("cost", 0) + cost, 5)}
        tmp = out_path.with_name(out_path.name + ".tmp")
        tmp.write_text(json.dumps(out, indent=1))
        os.replace(tmp, out_path)
        return (_time.perf_counter() - t0) * 1000

    attr_names, attr_values = {}, {}
    if any(n["kind"] == "attr" for n in nodes.values()):     # Attribute nodes read the paper's attributes from the store
        from . import attrs
        _al, attr_values = attrs.load(PROJECT)
        attr_names = {a["id"]: a["name"] for a in _al} | {k: v for k, v in store.names().items() if k not in attr_names}
    item_values = None
    if any(n["kind"] == "attr" and attr_items(n) for n in nodes.values()):   # ... or the items of an extraction
        from . import attrs
        item_values = attrs.ItemValues()
    attr_label = lambda n: attr_names.get(n.get("attribute"), n.get("attrName") or "attribute")
    by_id = {q["id"]: q for q in PAPERS}
    fill_vals = store.values(list(by_id)) if any(n["kind"] == "fill" for n in nodes.values()) else {}
    fill_names = {v.lower(): k for k, v in store.names().items()} if fill_vals else {}

    def slot(pid, name):
        """One slot of a Fill template: a paper's title, abstract, or any attribute it has in the store, by name."""
        q, key = by_id.get(pid) or {}, name.strip().lower()
        if key in ("title", "abstract"):
            return str(q.get(key) or "").strip() or "none"
        a = fill_names.get(key) or fill_names.get("the" + key)
        return "; ".join((fill_vals.get(pid) or {}).get(a, [])) or "none"

    def fill_text(n, it):
        return re.sub(r"\{\s*(first|next)\.([^{}]+?)\s*\}", lambda m: slot(it[m.group(1)], m.group(2)), str(n.get("template") or ""))

    pairs_of = lambda nid: next((e["from"] for e in ins_of(nid) if nodes[e["from"]]["kind"] == "pairs"), None)   # the Pairs node a Fill reads

    def pair_mates(nid, pid):
        """The papers paper pid pairs with at Pairs node nid: every other paper that reaches it, in project order."""
        return [q["id"] for q in PAPERS if q["id"] != pid and nid in reached.get(q["id"], [])]

    def pairs_stale():
        """Papers whose pairs at some Pairs node were made before the set of papers reaching it changed."""
        out = []
        for nid, n in nodes.items():
            if n["kind"] != "pairs":
                continue
            for q in PAPERS:
                if nid in reached.get(q["id"], []) and ((results.get(q["id"]) or {}).get(nid) or {}).get("pairsWith") != pair_mates(nid, q["id"]) \
                        and q not in out:
                    out.append(q)
        return out
    # Limit nodes: the first N papers reaching them, in the order limitKeep() in flow.html works out (keep in step).
    # A paper's decision depends on the others, so papers run in the Limit's order, and any whose decision changed
    # once every paper is known run again (like Pairs). At item grain the Limit only narrows what the page shows:
    # here it passes every paper its input reaches.
    LIM_NUM = re.compile(r"[-+]?(\d+\.?\d*|\.\d+)([eE][-+]?\d+)?")
    lim_cur, lim_decided, lim_cache = {}, {}, {}           # nid -> {pid: input fires (this run)}; nid -> {pid: kept}; values
    oa_docs = {}

    def sheet_out(m, col_id, raw, d=0):
        """A Sheet cell as text; a reference column gives the row it points to (cellOut() in flow.html: keep in step)."""
        col = next((c for c in m.get("columns") or [] if c.get("id") == col_id), None)
        raw = str(raw if raw is not None else "").strip()
        if not col or col.get("type") != "ref" or not raw or d > 4:
            return raw
        T = nodes.get((col.get("ref") or {}).get("sheet"))
        if not T:
            return ""
        own = not any(e["to"] == T["id"] for e in flow["edges"])
        rows = [(x["id"], f"R{i + 1}") for i, x in enumerate(T.get("rows") or [])] if own else [(q["id"], q.get("title") or q["id"]) for q in PAPERS]
        cols = [c.get("id") for c in T.get("columns") or []]
        show = (col.get("ref") or {}).get("show")
        show = show if show in cols else (cols[0] if cols else None)
        out = []
        for key in [x.strip() for x in raw.split("\n") if x.strip()]:      # several rows (col.multi): a key per line, a name per line
            name = next((nm for k, nm in rows if k == key), None)
            if name is None:
                continue
            v = sheet_out(T, show, (((manual.get(T["id"]) or {}).get(key) or {}).get("cells") or {}).get(show), d + 1) if show else ""
            out.append(v or name)
        return "\n".join(out)

    def sheet_row(m, cells):
        """A whole row as text, "Column: value" per filled column (rowLines() in flow.html: keep in step)."""
        out = []
        for c in m.get("columns") or []:
            v = sheet_out(m, c.get("id"), (cells or {}).get(c.get("id")))
            if v:
                out.append(f"{c.get('name') or 'column'}: {v}")
        return "\n".join(out)

    def lim_parts(nid):
        n = nodes[nid]
        oe = next((e for e in ins_of(nid) if n.get("orderBy") and f'{e["from"]}|{e.get("port")}' == n["orderBy"]), None)
        return [e for e in ins_of(nid) if e is not oe], oe

    def lim_items(nid):
        return any((nodes[e["from"]]["kind"] == "extract" and nodes[e["from"]].get("multi") and e.get("port") in ("answered", "old"))
                   or nodes[e["from"]]["kind"] in ("match", "pairs", "fill") for e in lim_parts(nid)[0])

    def lim_seed(n):
        t = str(n.get("seed") or "").lower().replace("-", "")
        return bytes.fromhex(t) if re.fullmatch(r"[0-9a-f]{32}", t) else hashlib.sha256(str(n.get("seed") or "").encode()).digest()[:16]

    def lim_n(n):
        try:
            k = int(str(n.get("limit")).strip())
        except ValueError:
            return 10
        return k if k >= 0 else 10

    def res_of(q):
        """A paper's stored results with your Manual and Sheet answers on top (what the page's results are)."""
        r = dict(results.get(q) or {})
        for nid, by in manual.items():
            a = (by or {}).get(q)
            if nid in nodes and a and a.get("status") != "converting":
                r[nid] = {"manual": True, **a}
        return r

    def fires_stored(e, q):
        """Did this arrow fire for paper q as last worked out (q's stored reached list and answers)?"""
        src = nodes[e["from"]]
        if src["id"] not in reached.get(q, []):
            return False
        return src["kind"] in GATES or src["kind"] == "map" or passes(e, src, res_of(q))

    def order_val(oe, q, rq):
        """Paper q's value on the order wire, as the page's edgeValue() head shows it, or None."""
        src, port = nodes[oe["from"]], str(oe.get("port") or "")
        k, a = src["kind"], rq.get(src["id"]) or {}
        if k == "oadata":
            if src["id"] not in oa_docs:
                f = DOCS / f"oadata__{src['id']}.json"
                oa_docs[src["id"]] = json.loads(f.read_text()) if f.exists() else {}
            v = ((oa_docs[src["id"]].get("papers") or {}).get(q) or {}).get(port[3:])
        elif k == "sheet":
            v = sheet_row(src, a.get("cells")).split("\n")[0] if port == "rows" else sheet_out(src, port[4:], (a.get("cells") or {}).get(port[4:]))
        elif k == "attr":
            vs = attr_values.get(src.get("attribute"), {}).get(q, [])
            v = vs[0] if vs else None
        elif not a:
            v = None
        elif a.get("manual") and isinstance(a.get("items"), dict):
            v = f"{len(a['items'])} sorted"
        elif a.get("manual"):
            v = a.get("value")
        elif k == "choice":
            v = ", ".join(dict.fromkeys(c for c in ([it.get("choice") for it in a["perItem"]] if a.get("perItem") is not None else [a.get("choice")]) if c))
        elif src.get("multi"):
            n_ = len(a.get("items") or []); v = f"{n_} item{'' if n_ == 1 else 's'}"
        else:
            v = a.get("answer")
            v = None if re.match(r"(?i)not stated", str(v or "")) else v
        v = "" if v is None else str(v).strip()
        return v or None

    def lim_rank(nid, me=None, me_in=None, me_val=None):
        """Every paper the Limit's input reaches, in its order: [(pid, value)]. me: the paper being worked on now."""
        n, (ins, oe) = nodes[nid], lim_parts(nid)
        seed, us = lim_seed(n), []
        for q in PAPERS:
            q = q["id"]
            if q == me:
                if me_in:
                    us.append((q, me_val))
                continue
            ck = (nid, q)
            if ck not in lim_cache:
                # never worked out: counted as reaching it, so a paper is kept too rarely rather than asked about wrongly
                fi = lim_cur[nid][q] if q in lim_cur.get(nid, {}) else (q not in reached or any(fires_stored(e, q) for e in ins))
                lim_cache[ck] = (fi, order_val(oe, q, res_of(q)) if fi and oe and (q not in reached or fires_stored(oe, q)) else None)
            fi, v = lim_cache[ck]
            if fi:
                us.append((q, v))
        pres = [v for _, v in us if v is not None]
        num = bool(pres) and all(LIM_NUM.fullmatch(v) for v in pres)
        rk = {q: bytes(a ^ b for a, b in zip(seed, hashlib.sha256(q.encode()).digest()[:16])).hex() for q, _ in us}
        sign = 1 if n.get("dir") == "asc" else -1

        def cmp(x, y):
            (qa, a), (qb, b) = x, y
            if (a is None) != (b is None):
                return 1 if a is None else -1
            if a is not None:
                c = (float(a) > float(b)) - (float(a) < float(b)) if num else (a > b) - (a < b)
                if c:
                    return c * sign
            return (rk[qa] > rk[qb]) - (rk[qa] < rk[qb])
        return sorted(us, key=functools.cmp_to_key(cmp))

    def lim_stale():
        """Papers of this run whose Limit decision changed now that every paper's input is known."""
        out = []
        for nid in nodes:
            if nodes[nid]["kind"] != "limit" or lim_items(nid):
                continue
            kept = {q for q, _ in lim_rank(nid)[:lim_n(nodes[nid])]}
            out += [q for q, was in lim_decided.get(nid, {}).items() if was != (q in kept) and q not in out]
        return [q for q in todo_papers if q["id"] in out]

    first_lim = next((nid for nid, n in nodes.items() if n["kind"] == "limit" and not lim_items(nid)), None)
    if first_lim:                                             # in the Limit's order: those ahead are known when a paper is decided
        pos = {q: i for i, (q, _) in enumerate(lim_rank(first_lim))}
        todo_papers = sorted(todo_papers, key=lambda q: pos.get(q["id"], len(pos)))
    run_t0, save_ms = _time.perf_counter(), []
    to_embed = {}                                             # model -> {key: text} the Embed nodes reached this run
    print("@progress " + json.dumps({"done": 0, "total": len(todo_papers), "elapsedS": 0}), flush=True)
    queue, i_paper, redone = list(todo_papers), -1, False
    while i_paper + 1 < len(queue):
        i_paper += 1; p = queue[i_paper]
        paper_t0, calls0 = _time.perf_counter(), calls
        old = results.get(p["id"], {})
        def attr_vals(n, p=p):
            """An Attribute node's values for this paper: the paper's, or one line per item of the extraction it reads."""
            ai = attr_items(n)
            if not ai:
                return attr_values.get(n.get("attribute"), {}).get(p["id"], [])
            return [" · ".join(item_values.get(n.get("attribute"), it.get("id"))) or "none" for it in items_of(*ai)]
        res = {}

        def fires(e, seen):
            """An arrow fires when its source is reached and the source's answer matches the arrow's port; the
            arrows of route, and-gate and concatenation nodes fire whenever that node is reached."""
            src = nodes[e["from"]]
            if src["kind"] == "map":                       # fires on the port(s) the paper's value maps to; "value" on any
                if not reach(src["id"], seen):
                    return False
                vals = map_values(src, seen)
                return bool(vals) if e.get("port") == "value" else e.get("port") in vals
            if src["kind"] == "filter":
                if not reach(src["id"], seen):
                    return False
                ok = filter_ok(src, seen + (src["id"],))
                return not ok if e.get("port") == "fail" else ok
            if src["kind"] in GATES:
                return reach(src["id"], seen)
            return passes(e, src, res) and reach(src["id"], seen)

        def wire_vals(e, seen):
            """The values this paper sends down a wire (filterVals() in flow.html: keep in step)."""
            src = nodes[e["from"]]
            if src["kind"] in ("source", "concat", "map", "fill", "match", "pairs") or not fires(e, seen):
                return []
            if src["kind"] == "attr":
                vs = attr_vals(src)
            elif src["kind"] == "extract" and src.get("multi"):
                vs = [it.get("text") for it in (res.get(src["id"]) or {}).get("items") or []]
            elif src["kind"] == "sheet":
                a, port = res.get(src["id"]) or {}, str(e.get("port") or "")
                vs = sheet_row(src, a.get("cells")).split("\n") if port == "rows" else sheet_out(src, port[4:], (a.get("cells") or {}).get(port[4:])).split("\n")
            else:
                vs = [order_val(e, p["id"], res)]
            return [str(v).strip() for v in vs if v is not None and str(v).strip()]

        def filter_ok(n, seen):
            """Does this paper pass the Filter node n (filterTest() in flow.html)?"""
            vports = ("answered", "text", "papers", "value", "old", "items", "pairs", "rows")
            vs_ = [e for e in ins_of(n["id"]) if e.get("port") in vports or str(e.get("port") or "").startswith(("col:", "oa:"))]
            ve = next((e for e in vs_ if n.get("on") and f'{e["from"]}|{e.get("port")}' == n["on"]), vs_[0] if vs_ else None)
            vals = wire_vals(ve, seen) if ve and ve["from"] not in seen else []
            op, arg = n.get("op") or "one", str(n.get("arg") or "").strip().lower()
            lo, picks = [v.lower() for v in vals], [str(x).lower() for x in n.get("picks") or []]
            if op == "one":
                return any(v in picks for v in lo)
            if op == "none":
                return not any(v in picks for v in lo)
            if op == "eq":
                return arg in lo
            if op == "ne":
                return arg not in lo
            if op == "has":
                return bool(arg) and any(arg in v for v in lo)
            if op == "filled":
                return bool(vals)
            if op == "empty":
                return not vals
            if not LIM_NUM.fullmatch(arg):
                return False
            a = float(arg)
            cmp = {"gt": lambda x: x > a, "ge": lambda x: x >= a, "lt": lambda x: x < a, "le": lambda x: x <= a}.get(op)
            return bool(cmp) and any(LIM_NUM.fullmatch(v) and cmp(float(v)) for v in vals)

        def lim_pass(nid, seen):
            """Is this paper among the first N reaching the Limit (see lim_rank)?"""
            ins, oe = lim_parts(nid)
            fi = any(fires(e, seen) for e in ins if e["from"] not in seen)
            if lim_items(nid):
                return fi
            lim_cur.setdefault(nid, {})[p["id"]] = fi
            v = order_val(oe, p["id"], res) if fi and oe and oe["from"] not in seen and fires(oe, seen) else None
            ok = fi and p["id"] in {q for q, _ in lim_rank(nid, p["id"], fi, v)[:lim_n(nodes[nid])]}
            lim_decided.setdefault(nid, {})[p["id"]] = ok
            return ok

        def map_values(n, seen=()):
            """The value(s) a paper leaves a Map node with. Plain: each arrow that fires in goes out on the first row
            matching it. First match wins: the first row (top to bottom) whose arrow fires decides the one value;
            otherwise the Otherwise row, if there is one."""
            s2 = seen + (n["id"],)
            fired = [f for f in ins_of(n["id"]) if f["from"] not in s2 and fires(f, s2)]
            if not fired:
                return []
            out = lambda r: str(r.get("out") or "").strip()
            rows = [r for r in n.get("map") or [] if not r.get("other") and out(r)]
            hit = lambda r, f: norm(f.get("port")) == norm(r.get("in")) and (not r.get("from") or r["from"] == f["from"])
            if n.get("first"):
                r = next((r for r in rows if any(hit(r, f) for f in fired)), None)
                if r:
                    return [out(r)]
                o = next((r for r in n.get("map") or [] if r.get("other") and out(r)), None)
                return [out(o)] if o else []
            vals = []
            for f in fired:
                r = next((r for r in rows if hit(r, f)), None)
                if r and out(r) not in vals:
                    vals.append(out(r))
            return vals

        def reach(nid, seen=()):
            """A question: for every node with arrows into it, at least one of its arrows fires (arrows from one node
            are alternatives, from different nodes all must fire). Route: any arrow fires. And: every arrow fires.
            Concatenation: any arrow into it fires (it joins the answers of the nodes that were reached)."""
            seen = seen + (nid,)
            ins = [e for e in ins_of(nid) if e["from"] not in seen]
            k = nodes[nid]["kind"]
            if k in ("source", "cluster", "search", "citelist", "dendro"):       # papers' source; a cluster, search, citation list or dendrogram (views on the page): always passes
                return True
            if k in ("join", "concat", "map", "rank", "match", "pairs", "fill"):     # match: your links between old and current items (on the page)
                return any(fires(e, seen) for e in ins)
            if k in ("attr", "cites", "embed", "oadata", "plot"):     # an attribute of the paper: passes what reaches it; alone, every paper
                return not ins or any(fires(e, seen) for e in ins)
            if k == "sketch":                              # a placeholder: passes whatever reaches it
                return not ins or any(fires(e, seen) for e in ins)
            if k == "and":
                return bool(ins) and all(fires(e, seen) for e in ins)
            if k == "limit":
                return lim_pass(nid, seen)
            if k == "filter":                              # reached when any arrow in fires; its pass/fail ports test the value
                return any(fires(e, seen) for e in ins)
            by_src = {}
            for e in ins:
                by_src.setdefault(e["from"], []).append(e)
            return all(any(fires(e, seen) for e in es) for es in by_src.values())

        def settled(nid, seen=()):
            """Is everything feeding this node known: answered, or never going to be reached?"""
            if nid in seen:
                return True
            n = nodes[nid]
            if n["kind"] == "sheet":                       # your cells: known now, filled or not
                return True
            if n["kind"] in GATES:
                return all(settled(e["from"], seen + (nid,)) for e in ins_of(nid))
            return nid in res or not reach(nid)

        def answer_text(n, a):
            if n["kind"] == "attr":
                return "\n".join(attr_vals(n)) or "none"
            if n["kind"] == "map":
                return ", ".join(map_values(n)) or "none"
            if a.get("manual") and isinstance(a.get("items"), dict):
                return "\n".join(f"- {(x or {}).get('label') or k}: {(x or {}).get('value')}" for k, x in a["items"].items()) or "none"
            if a.get("manual"):
                return str(a.get("value"))
            if a.get("perItem") is not None:
                th = float(n.get("threshold") or 0.5)
                return "\n".join("- " + str(it.get("text")) + ": " + (str(it.get("choice")) if n["kind"] == "choice" else
                                  ("yes" if (it.get("noul") or 0) >= th else "no") + f" (P = {it.get('noul')})") for it in a["perItem"]) or "none"
            if n["kind"] == "noul":
                return ("yes" if (a.get("noul") or 0) >= float(n.get("threshold") or 0.5) else "no") + f" (P = {a.get('noul')})"
            if n["kind"] == "choice":
                return str(a.get("choice"))
            if n.get("multi"):
                return "\n".join("- " + str(it.get("text")) for it in a.get("items", [])) or "none"
            return str(a.get("answer"))

        def text_for(src):
            """(text, label) a question would read now, or None if its concatenation still waits on answers."""
            kind, key = src
            if kind == "paper":
                return text_of(p, key)
            if kind == "attr":
                return ("\n".join(attr_vals(nodes[key])), f"{attr_label(nodes[key])} ({nodes[key].get('code', key)})")
            if kind == "attritems":                    # one Jev state per item: an Attribute node's value for that item
                a_n = nodes[key]; ai = attr_items(a_n)
                if not settled(ai[1]):
                    return None
                ex_n = nodes[ai[1]]
                states = [f"Paper: {p['title']}\nOne {ex_n.get('target') or 'answer'} this paper reports: {it.get('text')}\n"
                          f"{attr_label(a_n)}: {'; '.join(item_values.get(a_n.get('attribute'), it.get('id'))) or 'none'}"
                          for it in items_of(*ai)] if reach(key) else []
                return ("\n\n".join(states), f"{attr_label(a_n)} ({a_n.get('code', key)}) of each answer of {ex_n.get('code', ai[1])}", states)
            if kind == "fill":                         # one Jev state per pair: the Fill node's template, filled in for it
                if key not in res:
                    return ("", f"{nodes[key].get('code', key)} (not reached)", []) if settled(key) and not reach(key) else None
                states = [it["text"] for it in res[key]["items"]]
                return ("\n\n".join(states), f"{nodes[key].get('code', key)} filled in for each pair of {nodes.get(pairs_of(key), {}).get('code', '?')}", states)
            if kind in ("items", "olditems"):          # one Jev state per answer of a multi-answer extraction
                if not settled(key):
                    return None
                src_n = nodes[key]
                states = [item_state(src_n, it) for it in items_of(kind, key)] if reach(key) else []
                return ("\n\n".join(states), f"{'each answer' if kind == 'items' else 'each old answer'} of {src_n.get('code', key)}", states)
            if not settled(key):
                return None
            def part(e):
                m = nodes[e["from"]]
                if m["kind"] == "sheet":                   # one column of a Sheet: its cell, under the column's name
                    if e.get("port") == "rows":
                        return f"{m.get('code', '')} rows:\n{sheet_row(m, res[e['from']].get('cells'))}"
                    col = next((c for c in m.get("columns") or [] if "col:" + c.get("id", "") == e.get("port")), {})
                    return f"{m.get('code', '')} {col.get('name', '')}:\n{sheet_out(m, col.get('id'), (res[e['from']].get('cells') or {}).get(col.get('id')))}"
                if e.get("port") == "old":                  # the node's earlier calls' answers
                    olds = (res.get(e["from"]) or {}).get("old") or []
                    body = "\n".join("- " + str(it.get("text")) for o in olds for it in o.get("items") or []) if m.get("multi") else \
                        "\n".join("- " + str(o.get("answer")) for o in olds)
                    return f"{m.get('code', '')} {m.get('title') or m.get('question', '')} (earlier answers):\n{body or 'none'}"
                return f"{m.get('code', '')} {m.get('title') or m.get('question', '')}:\n{answer_text(m, res.get(e['from']))}"
            parts = [part(e) for e in order(ins_of(key)) if reach(e["from"]) and (
                     passes(e, nodes[e["from"]], res) if nodes[e["from"]]["kind"] == "sheet" or e.get("port") == "old" else e["from"] in res or nodes[e["from"]]["kind"] in ("map", "attr"))]
            return ("\n\n".join(parts), f"concatenated {nodes[key].get('code', key)}") if parts else ("", f"concatenated {nodes[key].get('code', key)} (empty)")

        def items_of(kind, key):
            a = res.get(key) or {}
            return a.get("items", []) if kind == "items" else [it for o in a.get("old") or [] for it in o.get("items") or []]

        def item_state(src_n, it):
            """What Jev reads for one answer: the paper's title, the answer, its fields, and its passages."""
            fields = "".join(f"\n{k}: {v}" for k, v in it.items() if k not in ("text", "quotes", "id") and v not in (None, ""))
            quotes = "\n".join(f'- "{q["quote"]}"' for q in it.get("quotes", []) if isinstance(q, dict) and q.get("quote"))
            return (f"Paper: {p['title']}\nOne {src_n.get('target') or 'answer'} this paper reports: {it.get('text')}{fields}" +
                    (f"\nPassages from the paper:\n{quotes}" if quotes else ""))

        h = lambda t: hashlib.sha1(t.encode()).hexdigest()[:12]

        def embed_units(n):
            """(label, [unit]) an Embed node embeds for this paper, each unit {key, text, ...}; None while it waits."""
            ins = ins_of(n["id"]); src = lambda kind: next((e for e in ins if nodes[e["from"]]["kind"] == kind), None)
            f = src("fill")
            if f:                                          # one text per pair; pairs are final only in the last pass
                if not redone or (f["from"] not in res and not settled(f["from"])):
                    return None
                its = (res.get(f["from"]) or {}).get("items") or []
                return (f"{nodes[f['from']].get('code', '')} filled in for each pair",
                        [{"key": it.get("id") or f"{it['first']}>{it['next']}", "first": it["first"], "next": it["next"], "text": it["text"]} for it in its])
            ex = next((e for e in ins if nodes[e["from"]]["kind"] == "extract" and nodes[e["from"]].get("multi") and e.get("port") in ("answered", "old")), None)
            mm = src("match")
            if ex or (mm and match_src(mm["from"])):       # one text per answer: its text and fields
                kind, key = ("items" if ex["port"] == "answered" else "olditems", ex["from"]) if ex else ("items", match_src(mm["from"]))
                if not settled(key):
                    return None
                body = lambda it: str(it.get("text") or "") + "".join(f"\n{k}: {v}" for k, v in it.items() if k not in ("text", "quotes", "id") and v not in (None, ""))
                its = items_of(kind, key) if reach(key) else []
                return (f"{'each answer' if kind == 'items' else 'each old answer'} of {nodes[key].get('code', key)}",
                        [{"key": it.get("id") or f"{p['id']}:{i}", "label": str(it.get("text") or "")[:300], "text": body(it)} for i, it in enumerate(its)])
            a = src("attr")
            if a:
                a_n = nodes[a["from"]]; ai = attr_items(a_n)
                if ai:                                     # the attribute's value for each item
                    if not settled(ai[1]):
                        return None
                    its = items_of(*ai); vals = attr_vals(a_n)
                    return (f"{attr_label(a_n)} ({a_n.get('code', '')}) of each answer of {nodes[ai[1]].get('code', '')}",
                            [{"key": it.get("id") or f"{p['id']}:{i}", "label": str(it.get("text") or "")[:300], "text": v} for i, (it, v) in enumerate(zip(its, vals))])
                return (f"{attr_label(a_n)} ({a_n.get('code', '')})", [{"key": p["id"], "text": "\n".join(attr_vals(a_n))}])
            c = src("concat")
            if c:
                got = text_for(("concat", c["from"]))
                return None if got is None else (got[1], [{"key": p["id"], "text": got[0]}])
            t, used = text_of(p, n.get("input") or "title + abstract")
            return (used, [{"key": p["id"], "text": t}])

        def keep_call(n, a, before):
            """Write a fresh extraction answer to the project's set under the node's call; give its items their ids;
            carry the earlier answers (of other calls) in "old"."""
            try:
                if n["id"] not in call_of:
                    n["_input"] = C.input_desc(source_of(n), nodes, PROJECT)   # what it reads, in the call's definition
                    call_of[n["id"]] = C.call_for(PROJECT, n)
                call = call_of[n["id"]]
                made = C.record(PROJECT, n, call, p["id"], a)
            except Exception as ex:                         # the answer still counts; the statements didn't get written
                print(f"  couldn't write {n.get('code')}'s answer as statements: {ex}", flush=True)
                return {**a, "old": (before or {}).get("old") or []}
            if made:
                a = {**a, "items": [{**it, "id": m} for it, m in zip(a.get("items") or [], made)]}
            olds = list((before or {}).get("old") or [])
            if before and not before.get("error") and (before.get("call") != call if before.get("call") else before.get("sig") != a.get("sig")) and \
                    (before.get("items") if n.get("multi") else str(before.get("answer") or "").strip()):
                olds.append({k: v for k, v in before.items() if k != "old"})
            return {**a, "call": call, "old": olds}

        def keep_jev(n, answers):
            """Write fresh Jev answers as statements under the node's call (flowm/calls.py); items without ids are skipped."""
            answers = [(e, a) for e, a in answers if e and not a.get("error")]
            if not answers:
                return
            try:
                if n["id"] not in call_of:
                    n["_input"] = C.input_desc(source_of(n), nodes, PROJECT)
                    call_of[n["id"]] = C.jev_call_for(PROJECT, n)
                C.record_jev(PROJECT, n, call_of[n["id"]], answers)
            except Exception as ex:                         # the answer still counts; the statements didn't get written
                print(f"  couldn't write {n.get('code')}'s Jev answers as statements: {ex}", flush=True)

        def cached(nid):
            """A stored answer is reused when its question is worded exactly as when asked and it read the same text."""
            a = old.get(nid)
            if not a or a.get("sig") != sigs[nid]:
                return None
            got = text_for(source_of(nodes[nid]))
            if got is None:
                return None
            if a.get("inputHash"):
                return a if a["inputHash"] == h(got[0]) else None
            return a if a.get("input") == got[1] else None        # answers stored before input hashes

        for nid, n in nodes.items():                               # Manual nodes: your answer, if you've given one
            a = (manual.get(nid) or {}).get(p["id"])
            if n["kind"] == "fulltext" and fulltext.has(p["id"]):   # full text on file
                res[nid] = {"manual": True, "value": "got", "status": "ready", "onFile": True}
            elif n["kind"] in ("manual", "fulltext", "sheet") and a and a.get("status") != "converting":
                res[nid] = {"manual": True, **a}
            elif n["kind"] == "manual" and n.get("defaultAnswer") and (n.get("answerKind") or "yes/no") in ("yes/no", "choice"):
                res[nid] = {"manual": True, "value": n["defaultAnswer"], "isDefault": True}   # unanswered: passes on its default port
        for nid in nodes:                                          # nodes outside --nodes keep their stored answer as is
            if nid not in allowed and nid in old:
                res[nid] = old[nid]
        for _ in range(6):                                         # rounds: each asks what can be asked now
            for nid, n in nodes.items():                           # Pairs: one item per other paper reaching it (ids in the set)
                if n["kind"] == "pairs" and nid not in res and settled(nid) and reach(nid):
                    mates = pair_mates(nid, p["id"])
                    try:
                        ids = C.pair_ids(PROJECT, [(p["id"], q) for q in mates])
                    except Exception as ex:                    # the pairs still count; they just have no ids
                        print(f"  couldn't write {n.get('code')}'s pairs as statements: {ex}", flush=True)
                        ids = [None] * len(mates)
                    res[nid] = {"items": [{"id": i, "first": p["id"], "next": q, "text": f"{p['title']} → {by_id[q]['title']}"}
                                          for i, q in zip(ids, mates)], "pairsWith": mates}
            for nid, n in nodes.items():                           # Fill: each pair's text, from the template
                pr = pairs_of(nid) if n["kind"] == "fill" else None
                if pr and nid not in res and pr in res and reach(nid):
                    res[nid] = {"items": [{**it, "pair": it["text"], "text": fill_text(n, it)} for it in res[pr]["items"]]}
            for nid in nodes:
                if nid not in res and nodes[nid]["kind"] not in GATES and nodes[nid]["kind"] not in ("manual", "fulltext", "sheet"):
                    a = cached(nid)
                    if a:
                        res[nid] = a
            for nid, n in nodes.items():                           # Embed: a vector for each text reaching it (cached on disk)
                if n["kind"] == "embed" and nid not in res and nid in allowed and settled(nid) and reach(nid):
                    got = embed_units(n)
                    if got is None:
                        continue
                    label, units = got[0], [u for u in got[1] if str(u["text"]).strip()]
                    model = config.model_of(n)                  # texts are embedded after the run, many to a request
                    to_embed.setdefault(model, {}).update({E.key(u["text"]): u["text"] for u in units})
                    res[nid] = {"model": model, "input": label, "units": [{**{x: v for x, v in u.items() if x != "text"}, "h": E.key(u["text"])} for u in units]}
            groups = {}
            for nid, n in nodes.items():
                if nid in res or n["kind"] in GATES or n["kind"] in ("manual", "fulltext", "sheet") or nid not in allowed:
                    continue
                src = source_of(n)
                if src[0] == "fill" and not redone:
                    continue                                        # pairs may still change: asked in the last pass
                if n["kind"] == "extract" and not reach(nid):
                    continue                                        # extraction runs only where its gates pass
                got = text_for(src)
                if got is None or (src[0] in ("concat", "items", "olditems", "attr", "attritems", "fill") and not got[0]):
                    continue                                        # its concatenation waits, or has nothing in it
                fam = "jev" if n["kind"] in ("noul", "choice") else "extract"
                groups.setdefault((fam, src, config.model_of(n)), {"nodes": [], "text": got})["nodes"].append(n)
            if not groups:
                break
            for (fam, src, _model), g in groups.items():
                text, used = g["text"][:2]
                if src[0] in ("items", "olditems", "attritems", "fill"):   # one Jev call per answer (or pair); all questions on it share it
                    per = {n["id"]: [] for n in g["nodes"]}
                    its = res[src[1]]["items"] if src[0] == "fill" else items_of(*attr_items(nodes[src[1]])) if src[0] == "attritems" else items_of(src[0], src[1])
                    for st, it in zip(g["text"][2], its):
                        r, c = jev_round(g["nodes"], st, used)
                        cost += c; calls += 1
                        for nid, a in r.items():
                            per[nid].append({**{k: v for k, v in a.items() if k != "input"}, "text": it.get("pair") or it.get("text"),
                                             **{k: it[k] for k in ("id", "first", "next") if it.get(k)}})
                    for n in g["nodes"]:
                        ps = per[n["id"]]
                        keep_jev(n, [(x.get("id"), x) for x in ps])
                        res[n["id"]] = {"perItem": ps, "noul": max((x.get("noul") or 0 for x in ps), default=0) if n["kind"] == "noul" else None,
                                        "input": used, "sig": sigs[n["id"]], "inputHash": h(text)}
                    continue
                r, c = (jev_round if fam == "jev" else extract_round)(g["nodes"], text, used)
                cost += c; calls += 1
                for nid, a in r.items():
                    a = {**a, "sig": sigs[nid], "inputHash": h(text)}
                    if fam == "extract" and not a.get("error"):
                        a = keep_call(nodes[nid], a, old.get(nid))
                    if fam == "jev":
                        keep_jev(nodes[nid], [(p["id"], a)])
                    res[nid] = a
        results[p["id"]] = {**{k: v for k, v in old.items() if k not in nodes}, **{k: v for k, v in res.items() if not v.get("isDefault")}}   # defaults aren't answers   # inactive or deleted nodes keep theirs
        reached[p["id"]] = [nid for nid in nodes if reach(nid)]
        for k in [k for k in lim_cache if k[1] == p["id"]]:        # its answers and gates are new: others re-read them
            del lim_cache[k]
        paper_ran[p["id"]] = stamp
        print(p["title"][:60], "| reached:", [nodes[x].get("code") for x in reached[p["id"]]], flush=True)
        paper_s = _time.perf_counter() - paper_t0
        ms = save(); save_ms.append(ms)
        print(f"  timing: paper {paper_s:.1f}s ({calls - calls0} calls), save {ms:.0f} ms", flush=True)
        print("@progress " + json.dumps({"done": i_paper + 1, "total": len(queue), "elapsedS": round(_time.perf_counter() - run_t0, 1),
                                         "paper": p["title"][:80], "calls": calls, "cost": round(cost, 5), "saveMs": round(ms)}), flush=True)
        if i_paper + 1 == len(queue) and not redone:   # pairs are final once every paper's gates are known: ask about them now
            redone = True
            again = [q for q in queue if any(nodes[x]["kind"] == "pairs" for x in reached.get(q["id"], []))]
            again += [q for q in pairs_stale() if q not in again]    # and papers whose pairs changed because others did
            if again:
                print(f"pairs: {len(again)} paper{'s' if len(again) != 1 else ''} again, now that the pairs are known", flush=True)
            stale = [q for q in lim_stale() if q not in again]       # and papers a Limit now keeps or drops
            if stale:
                print(f"limit: {len(stale)} paper{'s' if len(stale) != 1 else ''} again, now that every paper's place is known", flush=True)
            again += stale
            if again:
                queue += again
    if not todo_papers:
        save()
    embed_err = {}
    for model, texts in to_embed.items():                      # Embed: vectors for the texts not yet cached
        try:
            c, k = E.ensure(model, list(texts.values()))
            cost += c; calls += k
        except Exception as ex:                                # the card says what went wrong
            embed_err[model] = str(ex)[:300]
            print(f"embedding with {model} failed: {ex}", flush=True)
    if to_embed:
        save()                                                 # the embedding cost and calls
    for nid, n in nodes.items():                               # ... and similarities among everything that reached it
        if n["kind"] != "embed" or nid not in allowed:
            continue
        model, units, label = config.model_of(n), [], None
        for q in PAPERS:
            a = (results.get(q["id"]) or {}).get(nid)
            if a and not a.get("error") and a.get("model") == model and nid in reached.get(q["id"], []):
                units += [{**u, "pid": q["id"]} for u in a.get("units") or []]
                label = label or a.get("input")
        doc = {**E.similarity(model, units, label), "node": nid, "ranAt": stamp, **({"error": embed_err[model]} if model in embed_err else {})}
        f = DOCS / f"embeddings__{nid}.json"; tmp = f.with_name(f.name + ".tmp")
        tmp.write_text(json.dumps(doc)); os.replace(tmp, f)
        print(f"{n.get('code', nid)}: {doc['n']} embedded with {model}", flush=True)
    if save_ms:
        print(f"saves: {len(save_ms)}, mean {sum(save_ms) / len(save_ms):.0f} ms, max {max(save_ms):.0f} ms; "
              f"run {_time.perf_counter() - run_t0:.0f}s", flush=True)
    print(f"{calls} calls, ${cost:.4f} -> {out_path}")


if __name__ == "__main__":
    try:
        main()
    except (config.MissingKey, NotReady) as e:
        print(e, flush=True)
        sys.exit(1)

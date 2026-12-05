#!/usr/bin/env python3
"""Make the model calls a page planned (refactor step 5): the page works out which items reach which question; this
asks them and writes the answers as statements (flowm/calls.py). It decides nothing about the flow.

    python3 -m flowm.execute --project=<name> --asks=<file>

The file is a run request whose "asks" list says exactly what to ask: [{node, entity, paper, source | text, label,
rider}], where
  - node: a Jev (noul, choice) or extraction node of the project's flow; its definition is read from the saved flow;
  - entity: the item asked about (a paper, an extraction's item, a pair); paper: the paper it belongs to. A pair the
    page made but nothing has been said about yet is "first~next": its FlowMPair item is found or minted when its first
    answer is written (calls.pair_ids);
  - source: "title + abstract" or "full text", read here from the paper; or text: the exact text the page assembled
    (a Concatenate node's joined answers, an item's state, a Fill node's text), with label naming it;
  - rider: asked only if it can share a call that is being made anyway (Jev bills the text once).

An ask is skipped when the node's current call already has an answer about the entity that read the same text
(theInputDigest), or one given before digests were kept. Asks that read the same text about the same entity with the
same model go in one call: every Jev question in one Jev call, every extraction question in one extraction call.
"@progress {...}" lines report progress to the server; the last line is "@done {...}" (calls, cost, asked, skipped).
"""
import datetime as dt, json, os, re, sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent)); __package__ = "flowm"
from . import calls as C, config, fulltext, store, vocab  # noqa: E402
from . import embed as E  # noqa: E402
from . import runner as R  # noqa: E402  the call functions (jev_round, extract_round, text_of)

JEV, EXTRACT = ("noul", "choice"), ("extract",)


def arg(name, default=""):
    return next((a.split("=", 1)[1] for a in sys.argv[1:] if a.startswith(f"--{name}=")), default)


def current_answers(rows):
    """{(call, entity): [digest or None, ...]}: the digests of the answers each call has about each entity."""
    dig = {r["entity"]: r["value"] for r in rows if r["attribute"] == vocab.THE_INPUT_DIGEST}
    out = {}
    for r in rows:
        out.setdefault((r["attribute"], r["entity"]), []).append(dig.get(r["handle"]))
    return out


def plan(asks, nodes, papers, call_of, have):
    """Group the asks into calls: {(family, model, entity, digest): {nodes, text, label, paper, asks}}, dropping asks
    already answered and calls only riders would make. Returns (groups, skipped, problems)."""
    groups, skipped, problems = {}, 0, []
    for a in asks:
        n = nodes.get(a.get("node"))
        if not n or n["kind"] not in JEV + EXTRACT:
            problems.append(f"{a.get('node')}: not a question in the saved flow"); continue
        if not str(n.get("question") or n.get("title") or "").strip():
            problems.append(f"{n.get('code') or n['id']}: no question yet"); continue
        if a.get("source"):
            p = papers.get(a.get("paper"))
            if not p:
                problems.append(f"{n.get('code')}: paper {a.get('paper')} isn't in the project"); continue
            text, label = R.text_of(p, a["source"])
        else:
            text, label = str(a.get("text") or ""), str(a.get("label") or "text")
        if not text.strip():
            skipped += 1; continue
        digest = C.digest_of(text)
        got = have.get((call_of(n), a["entity"]), [])
        if any(d is None or d == digest for d in got):
            skipped += 1; continue
        fam = "jev" if n["kind"] in JEV else "extract"
        g = groups.setdefault((fam, config.model_of(n), a["entity"], digest),
                              {"nodes": [], "text": text, "label": label, "paper": a.get("paper"), "riders": []})
        if any(m["id"] == n["id"] for m in g["nodes"] + g["riders"]):
            continue
        (g["riders"] if a.get("rider") else g["nodes"]).append(n)
    for k in [k for k, g in groups.items() if not g["nodes"]]:   # riders alone would be a new call: wait
        skipped += len(groups.pop(k)["riders"])
    return groups, skipped, problems


def derive(items, nodes, papers, project, lat, docs):
    """The non-question work a round lists ("derive"), written into runs/latest's results as the page reads them:
      - {kind: "pairs", node, paper, mates}: the pair items (paper, mate), minted in the store once (calls.pair_ids);
      - {kind: "fill", node, paper}: the Fill node's template filled in for each of the paper's pairs (Pairs results);
      - {kind: "embed", node, label, units: {paper: [{key, text | source, ...}]}, reaching: [papers]}: a vector for
        each text (cached by model and text), then the node's similarity doc over every paper reaching it.
    The page decides which papers pair up and what each Embed node reads; this reads the store and calls the API.
    Returns (cost, calls)."""
    res, cost, calls = lat.setdefault("results", {}), 0.0, 0
    for d in [d for d in items if d.get("kind") == "pairs" and d.get("node") in nodes and d.get("paper") in papers]:
        mates = [q for q in d.get("mates") or [] if q in papers and q != d["paper"]]
        ids = C.pair_ids(project, [(d["paper"], q) for q in mates])
        res.setdefault(d["paper"], {})[d["node"]] = {"items": [{"id": i, "first": d["paper"], "next": q, "text": f"{papers[d['paper']]['title']} → {papers[q]['title']}"}
                                                              for i, q in zip(ids, mates)], "pairsWith": mates}
    fills = [d for d in items if d.get("kind") == "fill" and d.get("node") in nodes and d.get("paper") in papers]
    if fills:
        vals = store.values(list(papers))
        named = {v.lower(): k for k, v in store.names().items()}

        def slot(pid, name):                                  # runner.py slot: title, abstract, or any attribute by name
            q, k = papers.get(pid) or {}, name.strip().lower()
            if k in ("title", "abstract"):
                return str(q.get(k) or "").strip() or "none"
            a = named.get(k) or named.get("the" + k)
            return "; ".join((vals.get(pid) or {}).get(a, [])) or "none"
        for d in fills:
            n = nodes[d["node"]]
            src = (res.get(d["paper"]) or {}).get(d.get("pairs") or "") or {}
            fill = lambda it: re.sub(r"\{\s*(first|next)\.([^{}]+?)\s*\}", lambda m: slot(it[m.group(1)], m.group(2)), str(n.get("template") or ""))
            res.setdefault(d["paper"], {})[d["node"]] = {"items": [{**it, "pair": it["text"], "text": fill(it)} for it in src.get("items") or []],
                                                         "template": n.get("template") or ""}
    for d in [d for d in items if d.get("kind") == "embed" and d.get("node") in nodes]:
        n, model = nodes[d["node"]], config.model_of(nodes[d["node"]])
        texts, by_paper = {}, {}
        for pid, units in (d.get("units") or {}).items():
            if pid not in papers:
                continue
            us = []
            for u in units:
                t = R.text_of(papers[pid], u["source"])[0] if u.get("source") else str(u.get("text") or "")
                if t.strip():
                    texts[E.key(t)] = t; us.append({**{k: v for k, v in u.items() if k not in ("text", "source")}, "h": E.key(t)})
            by_paper[pid] = us
        err = None
        try:
            c, k = E.ensure(model, list(texts.values())); cost += c; calls += k
        except Exception as ex:                                # the card says what went wrong
            err = str(ex)[:300]; print(f"embedding with {model} failed: {ex}", flush=True)
        for pid, us in by_paper.items():
            res.setdefault(pid, {})[d["node"]] = {"model": model, "input": d.get("label"), "units": us}
        units = [{**u, "pid": q} for q in d.get("reaching") or [] for u in ((res.get(q) or {}).get(d["node"]) or {}).get("units") or []
                 if ((res.get(q) or {}).get(d["node"]) or {}).get("model") == model]
        doc = {**E.similarity(model, units, d.get("label")), "node": d["node"], "ranAt": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
               **({"error": err} if err else {})}
        f = docs / f"embeddings__{d['node']}.json"; tmp = f.with_name(f.name + ".tmp")
        tmp.write_text(json.dumps(doc)); os.replace(tmp, f)
        print(f"{n.get('code', d['node'])}: {doc['n']} embedded with {model}", flush=True)
    return cost, calls


def main():
    project = arg("project") or store.default_project()
    req = json.loads(Path(arg("asks")).read_text())
    docs = config.PROJECTS / project / "docs"
    flow = json.loads((docs / "flows__flow.json").read_text())
    flow = flow.get("data", flow)
    nodes = C.with_inputs(flow, project)                      # each question's "_input": what its call reads
    for n in nodes.values():                                  # an empty Model field: this FlowM's default
        if n["kind"] in JEV + EXTRACT:
            n["model"] = config.model_of(n)
    papers = {p["id"]: p for p in store.project_papers(project)}
    calls = {}

    def call_of(n):                                           # the call the node's text makes now (minted if new)
        if n["id"] not in calls:
            calls[n["id"]] = C.jev_call_for(project, n) if n["kind"] in JEV else C.call_for(project, n)
        return calls[n["id"]]

    out = docs / "runs__latest.json"
    lat = json.loads(out.read_text()) if out.exists() else {}
    lat = lat.get("data", lat) if isinstance(lat, dict) else {}
    cost, made = derive(req.get("derive") or [], nodes, papers, project, lat, docs) if req.get("derive") else (0.0, 0)
    groups, skipped, problems = plan(req.get("asks") or [], nodes, papers, call_of, current_answers(store.current(nil=True)))
    for x in problems:
        print("  " + x, flush=True)
    total, errors = len(groups), 0
    print("@progress " + json.dumps({"done": 0, "total": total, "skipped": skipped}), flush=True)
    minted = {}

    def item_of(entity):                                      # a virtual pair: its item, found or minted now
        if "~" not in entity:
            return entity
        if entity not in minted:
            a, b = entity.split("~", 1)
            minted[entity] = C.pair_ids(project, [(a, b)])[0]
        return minted[entity]
    for i, ((fam, _model, entity, digest), g) in enumerate(groups.items()):
        asked = g["nodes"] + g["riders"]
        try:
            r, c = (R.jev_round if fam == "jev" else R.extract_round)(asked, g["text"], g["label"])
        except Exception as ex:                                # one failed call: the rest still go
            errors += 1
            print(f"  call failed ({', '.join(n.get('code') or n['id'] for n in asked)} on {entity[:8]}): {ex}", flush=True)
            continue
        cost += c; made += 1
        for n in asked:
            a = r.get(n["id"]) or {}
            if a.get("error"):
                errors += 1; print(f"  {n.get('code')}: {a['error']}", flush=True); continue
            try:
                e = item_of(entity)
                if fam == "jev":
                    C.record_jev(project, n, call_of(n), [(e, a)], digests={e: digest})
                else:
                    C.record(project, n, call_of(n), e, a, digest=digest)
            except Exception as ex:                            # the call was paid for: say so loudly
                errors += 1; print(f"  couldn't write {n.get('code')}'s answer: {ex}", flush=True)
        print(f"{fam} {', '.join(n.get('code') or n['id'] for n in asked)} on {entity[:8]} ({g['label']})", flush=True)
        print("@progress " + json.dumps({"done": i + 1, "total": total, "skipped": skipped, "calls": made, "cost": round(cost, 5)}), flush=True)
    stamp = dt.datetime.now().astimezone().isoformat(timespec="seconds")   # the papers, and the running cost the page shows
    pdfs = {q: f"/pdf/{q}" for q in papers if (config.PDFS / f"{q}.pdf").exists()}
    lat["papers"] = [{"id": q["id"], "title": q["title"], "abstract": q.get("abstract", ""), "pdf": pdfs.get(q["id"]), "fullText": fulltext.has(q["id"])}
                     for q in papers.values()]
    ran = lat.setdefault("paperRanAt", {})
    for a in req.get("asks") or []:
        if a.get("paper") in papers:
            ran[a["paper"]] = stamp
    lat.update(ranAt=dt.datetime.now().astimezone().isoformat(timespec="seconds"), lastCalls=made, lastCost=round(cost, 5),
               calls=lat.get("calls", 0) + made, cost=round(lat.get("cost", 0) + cost, 5))
    tmp = out.with_name(out.name + ".tmp"); tmp.write_text(json.dumps(lat, indent=1)); os.replace(tmp, out)
    print("@done " + json.dumps({"calls": made, "cost": round(cost, 5), "groups": total, "skipped": skipped, "errors": errors,
                                 "problems": problems[:20]}), flush=True)


if __name__ == "__main__":
    try:
        main()
    except config.MissingKey as e:
        print(e, flush=True)
        sys.exit(1)

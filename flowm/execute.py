#!/usr/bin/env python3
"""Make the model calls a page planned (refactor step 5): the page works out which items reach which question; this
asks them and writes the answers as statements (flowm/calls.py). It decides nothing about the flow.

    python3 -m flowm.execute --project=<name> --asks=<file>

The file is a run request whose "asks" list says exactly what to ask: [{node, entity, source | text, label, rider}],
where
  - node: a Jev (noul, choice) or extraction node of the project's flow; its definition is read from the saved flow;
  - entity: the item asked about (an included item, an extraction's item, a row, a pair). A pair the page made but nothing has
    been said about yet is "first~next": its FlowMPair item is found or minted when its first answer is written;
  - source: the name of one of the entity's own texts (flowm/sources.py; papers: "title + abstract", "full text"),
    read here; or
    text: the exact text the page assembled (a StringFormat's text, an item's state, an attribute's values), with label
    naming it;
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
from . import calls as C, config, sources, store, vocab  # noqa: E402
from . import embed as E  # noqa: E402
from . import runner as R  # noqa: E402  the call functions (jev_round, extract_round)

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


def plan(asks, nodes, project, call_of, have):
    """Group the asks into calls: {(family, model, entity, digest): {nodes, text, label, asks}}, dropping asks
    already answered and calls only riders would make. Returns (groups, skipped, problems)."""
    groups, skipped, problems = {}, 0, []
    for a in asks:
        n = nodes.get(a.get("node"))
        if not n or n["kind"] not in JEV + EXTRACT:
            problems.append(f"{a.get('node')}: not a question in the saved flow"); continue
        if not str(n.get("question") or n.get("title") or "").strip():
            problems.append(f"{n.get('code') or n['id']}: no question yet"); continue
        if a.get("source"):
            got = sources.read(project, a.get("entity"), a["source"])
            if not got:
                problems.append(f"{n.get('code')}: {a.get('source')} of {a.get('entity')}, which has no such text in this project"); continue
            text, label = got
        else:
            text, label = str(a.get("text") or ""), str(a.get("label") or "text")
        if not text.strip():
            skipped += 1; continue
        digest = C.digest_of(text)
        mode = a.get("mode") or n.get("runMode") or "performed"
        got = have.get((call_of(n), a["entity"]), [])
        if mode == "missing":                                  # only items with no value yet (in Writes' attribute, else from this call)
            attr = C.named_attr(project, n, mint=False)
            if have.get((attr, a["entity"])) if attr else got:
                skipped += 1; continue
        elif mode != "force" and any(d is None or d == digest for d in got):
            skipped += 1; continue
        fam = "jev" if n["kind"] in JEV else "extract"
        g = groups.setdefault((fam, config.model_of(n), a["entity"], digest),
                              {"nodes": [], "text": text, "label": label, "riders": []})
        if any(m["id"] == n["id"] for m in g["nodes"] + g["riders"]):
            continue
        (g["riders"] if a.get("rider") else g["nodes"]).append(n)
    for k in [k for k, g in groups.items() if not g["nodes"]]:   # riders alone would be a new call: wait
        skipped += len(groups.pop(k)["riders"])
    return groups, skipped, problems


def derive(items, nodes, project):
    """The non-question work a round lists ("derive"): {kind: "embed", node, units: [{id, text | source}]}, a vector
    for each text an Embed node reads (cached by model and text: flowm/embed.py). Similarities are worked out when a page
    asks for them (/api/embed/sim), from the cache; nothing else is kept. Returns (cost, calls)."""
    cost, calls = 0.0, 0
    for d in [d for d in items if d.get("kind") == "embed" and d.get("node") in nodes]:
        n, model, texts = nodes[d["node"]], config.model_of(nodes[d["node"]]), {}
        for u in d.get("units") or []:
            got = sources.read(project, u.get("id"), u["source"]) if u.get("source") else None
            t = got[0] if got else ("" if u.get("source") else str(u.get("text") or ""))
            if t.strip():
                texts[E.key(t)] = t
        try:
            c, k = E.ensure(model, list(texts.values())); cost += c; calls += k
            print(f"{n.get('code', d['node'])}: {len(texts)} texts embedded with {model} ({k} new)", flush=True)
        except Exception as ex:                                # the card says how many texts have vectors
            print(f"embedding with {model} failed: {ex}", flush=True)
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
    sources.load()
    calls = {}

    def call_of(n):                                           # the call the node's text makes now (minted if new)
        if n["id"] not in calls:
            calls[n["id"]] = C.jev_call_for(project, n) if n["kind"] in JEV else C.call_for(project, n)
        return calls[n["id"]]

    out = docs / "runs__log.json"
    log = json.loads(out.read_text()) if out.exists() else {}
    log = log.get("data", log) if isinstance(log, dict) else {}
    cost, made = derive(req.get("derive") or [], nodes, project) if req.get("derive") else (0.0, 0)
    groups, skipped, problems = plan(req.get("asks") or [], nodes, project, call_of, current_answers(store.current(nil=True)))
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
    fresh = {}                                                # node id -> items answered this run
    for i, ((fam, _model, entity, digest), g) in enumerate(groups.items()):
        asked = g["nodes"] + g["riders"]
        try:
            r, c = R.jev_round(asked, g["text"], g["label"]) if fam == "jev" else \
                R.extract_round(asked, g["text"], g["label"], sources.noun(project, entity))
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
                fresh.setdefault(n["id"], set()).add(e)
            except Exception as ex:                            # the call was paid for: say so loudly
                errors += 1; print(f"  couldn't write {n.get('code')}'s answer: {ex}", flush=True)
        print(f"{fam} {', '.join(n.get('code') or n['id'] for n in asked)} on {entity[:8]} ({g['label']})", flush=True)
        print("@progress " + json.dumps({"done": i + 1, "total": total, "skipped": skipped, "calls": made, "cost": round(cost, 5)}), flush=True)
    asked_of = {}                                             # Writes: each Ask's current answers copied to the attribute it names
    for a in req.get("asks") or []:
        if "~" not in str(a.get("entity")):
            asked_of.setdefault(a.get("node"), set()).add(a["entity"])
    for nid, es in asked_of.items():
        n = nodes.get(nid)
        if not n or n["kind"] not in JEV + EXTRACT or not (str(n.get("target") or "").strip() or (n.get("terms") or {}).get("attr")):
            continue
        try:
            k = C.sync_named(project, n, call_of(n), es | fresh.get(nid, set()), fresh.get(nid, set()))
            if k:
                print(f"{n.get('code') or nid}: {k} value{'s' if k != 1 else ''} written to {n.get('target') or 'its attribute'}", flush=True)
        except Exception as ex:
            errors += 1; print(f"  couldn't copy {n.get('code')}'s answers to its attribute: {ex}", flush=True)
    stamp = dt.datetime.now().astimezone().isoformat(timespec="seconds")   # the run log: when, what it cost, when each item was asked
    ran = log.setdefault("itemRanAt", {})
    for a in req.get("asks") or []:
        ran[a["entity"]] = stamp
    log.update(ranAt=stamp, lastCalls=made, lastCost=round(cost, 5), calls=log.get("calls", 0) + made, cost=round(log.get("cost", 0) + cost, 5))
    tmp = out.with_name(out.name + ".tmp"); tmp.write_text(json.dumps(log, indent=1)); os.replace(tmp, out)
    print("@done " + json.dumps({"calls": made, "cost": round(cost, 5), "groups": total, "skipped": skipped, "errors": errors,
                                 "problems": problems[:20]}), flush=True)


if __name__ == "__main__":
    try:
        main()
    except config.MissingKey as e:
        print(e, flush=True)
        sys.exit(1)

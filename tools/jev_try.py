#!/usr/bin/env python3
"""Tune a Jev choice question against your hand sorting at a Manual node, one round at a time.

Reads the Manual node's answers (never writes them) and asks Jev the question for each labeled paper, reading
"Title: …\\n\\nAbstract: …" exactly as a Jev node with nothing wired in reads it. Writes each round to
data/projects/<project>/tuning/<node>/round-<N>.json and refuses rounds above --max-rounds (default 5), so an agent
iterating on it can't run away. See docs/manual-to-jev.md for the whole recipe.

    python3 tools/jev_try.py --project P --node <manual node id> --round N spec.json [--unlabeled]
    # spec.json: {"instructions": str, "options": [{"name": <a group name, exactly>, "criterion": str}], "notes": str}
"""
import argparse, concurrent.futures as cf, datetime as dt, json, sys, urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from flowm import config, papers, store  # noqa: E402


def ask(spec, p):
    state = f"Title: {p['title']}\n\nAbstract: {p.get('abstract') or ''}"
    q = {"q": {"type": "choice", "instructions": spec["instructions"],
               "criteria": {o["name"]: o.get("criterion") or None for o in spec["options"]}}}
    req = urllib.request.Request(config.OPENROUTER_URL + "/alpha/decisions",
                                 data=json.dumps({"model": config.JEV_MODEL, "questions": q, "state": state}).encode(),
                                 headers={"Authorization": f"Bearer {config.openrouter_key()}", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=120) as r:
        res = json.load(r)
    a = res["answers"]["q"]
    return {"choice": a.get("choice"), "probabilities": a.get("probabilities"), "cost": (res.get("usage") or {}).get("cost", 0)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--project", default=store.default_project())
    ap.add_argument("--node", required=True, help="the Manual node whose answers are the labels")
    ap.add_argument("--round", type=int, required=True)
    ap.add_argument("--max-rounds", type=int, default=5)
    ap.add_argument("--unlabeled", action="store_true", help="also ask the unlabeled papers (shown, not scored)")
    ap.add_argument("spec")
    a = ap.parse_args()
    if not 1 <= a.round <= a.max_rounds:
        raise SystemExit(f"rounds are 1 to {a.max_rounds}")
    spec = json.loads(Path(a.spec).read_text())
    mf = config.PROJECTS / a.project / "docs" / "manual__answers.json"
    m = json.loads(mf.read_text()) if mf.exists() else {}
    m = m.get("data", m)
    labels = {pid: x["value"] for pid, x in (m.get(a.node) or {}).items() if x.get("value")}
    if not labels:
        raise SystemExit(f"no answers at node {a.node} in project {a.project}")
    papers = papers.project_papers(a.project)
    num = {p["id"]: i + 1 for i, p in enumerate(papers)}
    missing = sorted(set(labels.values()) - {o["name"] for o in spec["options"]})
    if missing:
        raise SystemExit(f"every group needs an option with exactly its name; missing: {missing}")
    todo = [p for p in papers if p["id"] in labels] + ([p for p in papers if p["id"] not in labels] if a.unlabeled else [])
    with cf.ThreadPoolExecutor(8) as ex:
        got = dict(zip([p["id"] for p in todo], ex.map(lambda p: ask(spec, p), todo)))
    rows, cost = [], 0.0
    for p in todo:
        g = got[p["id"]]; cost += g["cost"] or 0
        t = labels.get(p["id"])
        rows.append({"paper": f"P{num[p['id']]}", "id": p["id"], "title": p["title"], "target": t, "choice": g["choice"],
                     "pTarget": None if t is None else round((g["probabilities"] or {}).get(t, 0), 3), "probabilities": g["probabilities"]})
    scored = [r for r in rows if r["target"]]
    summary = {"correct": sum(r["choice"] == r["target"] for r in scored), "labeled": len(scored),
               "meanPTarget": round(sum(r["pTarget"] for r in scored) / len(scored), 3),
               "minPTarget": min(r["pTarget"] for r in scored), "cost": round(cost, 5), "calls": len(rows)}
    out_dir = config.PROJECTS / a.project / "tuning" / a.node
    out_dir.mkdir(parents=True, exist_ok=True)
    out = {"round": a.round, "at": dt.datetime.now().astimezone().isoformat(timespec="seconds"), "spec": spec, "summary": summary, "rows": rows}
    (out_dir / f"round-{a.round}.json").write_text(json.dumps(out, indent=1, ensure_ascii=False))
    print(json.dumps(summary))
    for r in rows:
        print(f"{r['paper']:>4} target={r['target'] or '-':32} choice={r['choice']:32} P(target)={r['pTarget']}  {r['title'][:50]}")


if __name__ == "__main__":
    main()

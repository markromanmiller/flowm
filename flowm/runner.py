#!/usr/bin/env python3
"""The model calls FlowM makes, and the text a question reads from a paper. The page plans each run and
flowm/execute.py asks what it lists, through these:

  - jev_round: one Jev call for every Jev question (noul, choice) that reads the same text about the same item; Jev
    bills the text once and output is free.
  - extract_round: one extraction call for every extraction question that reads the same text, answered in a strict
    JSON shape with verbatim passages, each scored against the text (flowm/quotes.py).
  - text_of: a paper's title + abstract, or its full text (data/fulltext/), else the title + abstract.

ASKED_WITH and sig() are the signature runs/latest stored with each answer before answers were statements
(tools/migrate.py reads them). Models: each question node's own Model field; an empty one uses this FlowM's default
(FLOWM_JEV_MODEL, FLOWM_EXTRACT_MODEL; Menu → Settings).
"""
import json, re, sys, urllib.request
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent)); __package__ = "flowm"
from . import config, fulltext  # noqa: E402
from . import quotes as Q  # noqa: E402  fuzzy matcher for quoted passages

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


ASKED_WITH = {"noul": ("question", "title", "trueCrit", "falseCrit", "input", "model"),
              "choice": ("question", "title", "options", "input", "model"),
              "extract": ("question", "title", "target", "multi", "itemFields", "quotes", "input", "model")}


def sig(n):
    """What an answer depends on: the node's wording, input and model (not its position, arrows, threshold or notes).
    A stored answer with the same signature is reused; wiring and thresholds are applied to stored answers."""
    import hashlib
    keys = ASKED_WITH.get(n["kind"], ())
    return hashlib.sha1(json.dumps({k: n.get(k) for k in keys}, sort_keys=True).encode()).hexdigest()[:12]

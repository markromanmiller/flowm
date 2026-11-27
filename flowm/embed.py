"""Embed node (E#): a vector for each text that reaches it, and the cosine similarity among them.

Vectors come from OpenRouter's embeddings endpoint and are cached on disk, one .npy file per (model, text), under
<data>/cache/embeddings/<model>/; a text already embedded with that model is never sent again. After a run, the
runner writes the node's similarity doc (docs/embeddings__<node>.json): every unit that reached it, an order that puts
similar units next to each other (average-linkage clustering), the full cosine matrix (×1000, as integers), each
unit's nearest neighbors, and the spread of the pairwise values."""
import hashlib, json, re, urllib.request

import numpy as np

from . import config

BATCH = 64                 # texts per request
FULL_MAX = 1200            # above this many units the doc keeps only the nearest neighbors, not the whole matrix
NEAR = 10                  # neighbors kept per unit


def key(text):
    return hashlib.sha1(text.encode()).hexdigest()[:16]


def _dir(model):
    d = config.CACHE / "embeddings" / re.sub(r"[^A-Za-z0-9._-]+", "_", model)
    d.mkdir(parents=True, exist_ok=True)
    return d


def _post(body):
    req = urllib.request.Request(config.OPENROUTER_URL + "/v1/embeddings", data=json.dumps(body).encode(),
                                 headers={"Authorization": f"Bearer {config.openrouter_key()}", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=300) as r:
        return json.load(r)


def ensure(model, texts):
    """Make sure every text has a cached vector for this model. Returns (cost, requests made)."""
    d, need, seen = _dir(model), [], set()
    for t in texts:
        k = key(t)
        if k not in seen and not (d / f"{k}.npy").exists():
            need.append(t)
        seen.add(k)
    cost, calls = 0.0, 0
    for i in range(0, len(need), BATCH):
        chunk = need[i:i + BATCH]
        r = _post({"model": model, "input": chunk})
        calls += 1
        cost += (r.get("usage") or {}).get("cost", 0) or 0
        rows = sorted(r.get("data") or [], key=lambda x: x.get("index", 0))
        if len(rows) != len(chunk):
            raise RuntimeError(f"{model} returned {len(rows)} vectors for {len(chunk)} texts: {str(r)[:200]}")
        for t, row in zip(chunk, rows):
            np.save(d / f"{key(t)}.npy", np.asarray(row["embedding"], dtype=np.float32))
    return cost, calls


def similarity(model, units, label):
    """The similarity doc for these units ([{pid, key, h, label?, first?, next?}], h = key(text))."""
    d = _dir(model)
    units = [u for u in units if (d / f"{u['h']}.npy").exists()]
    out = {"model": model, "input": label, "units": units, "n": len(units)}
    if len(units) < 2:
        return out
    V = np.stack([np.load(d / f"{u['h']}.npy") for u in units]).astype(np.float64)
    V /= np.maximum(np.linalg.norm(V, axis=1, keepdims=True), 1e-12)
    S = V @ V.T
    n = len(units)
    tri = S[np.triu_indices(n, 1)]
    q = lambda p: round(float(np.quantile(tri, p)), 3)
    lo = np.floor(tri.min() * 20) / 20
    edges = np.arange(lo, 1.0001, 0.05)
    counts, _ = np.histogram(tri, bins=edges)
    order = list(range(n))
    if n >= 3:
        try:
            from scipy.cluster.hierarchy import leaves_list, linkage
            from scipy.spatial.distance import squareform
            D = np.clip(1 - S, 0, 2); np.fill_diagonal(D, 0)
            order = leaves_list(linkage(squareform(D, checks=False), "average", optimal_ordering=n <= 600)).tolist()
        except ImportError:                                 # no scipy: the order the units came in
            pass
    M = S.copy(); np.fill_diagonal(M, -np.inf)
    near = np.argsort(-M, axis=1)[:, :NEAR]
    out.update(dims=int(V.shape[1]), order=order,
               stats={"pairs": int(tri.size), "mean": round(float(tri.mean()), 3), "min": q(0), "p10": q(0.1), "median": q(0.5),
                      "p90": q(0.9), "max": q(1)},
               hist={"from": round(float(lo), 2), "step": 0.05, "counts": counts.tolist()},
               near=[[[int(j), int(round(S[i, j] * 1000))] for j in near[i]] for i in range(n)])
    if n <= FULL_MAX:
        out["sim"] = np.rint(S * 1000).astype(int).ravel().tolist()
    return out

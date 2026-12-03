"""Dendrogram node (G#): hierarchical clustering of what an Embed node compared, drawn as a tree on the page.

It reads the Embed node's similarity doc (docs/embeddings__<embed>.json, written by the runner), so it makes no calls
and is recomputed on every request: changing the linkage or the cut costs nothing.

Distances: average, complete and single linkage use cosine distance (1 - similarity). Ward needs Euclidean distances;
for unit vectors the Euclidean distance is sqrt(2 (1 - cosine)), so it is derived from the same matrix.
"""
import numpy as np

METHODS = ("average", "complete", "single", "ward")


def tree(doc, method="average", cut="none", value=None):
    """{n, method, distance, Z: [[a, b, height, size]], order, groups: [group per unit] | None, cutAt} or {error}."""
    n = doc.get("n") or 0
    if n < 2:
        return {"error": "Fewer than two texts reached the Embed node."}
    if not doc.get("sim"):
        return {"error": f"The Embed node kept only nearest neighbors for its {n} texts; too many for a tree."}
    from scipy.cluster.hierarchy import fcluster, leaves_list, linkage
    from scipy.spatial.distance import squareform
    method = method if method in METHODS else "average"
    S = np.array(doc["sim"], dtype=np.float64).reshape(n, n) / 1000
    D = np.sqrt(np.clip(2 * (1 - S), 0, None)) if method == "ward" else np.clip(1 - S, 0, 2)
    np.fill_diagonal(D, 0)
    D = (D + D.T) / 2                                   # the ×1000 rounding can leave it a hair off symmetric
    Z = linkage(squareform(D, checks=False), method, optimal_ordering=n <= 600)
    out = {"n": n, "method": method, "distance": "euclidean" if method == "ward" else "cosine",
           "Z": [[int(a), int(b), round(float(h), 4), int(s)] for a, b, h, s in Z],
           "order": leaves_list(Z).tolist(), "groups": None, "cutAt": None}
    try:
        v = float(value)
    except (TypeError, ValueError):
        v = None
    if cut == "k" and v and v >= 1:
        k = int(min(v, n))
        out["groups"] = fcluster(Z, k, "maxclust").tolist()
        out["cutAt"] = round(float((Z[n - k - 1, 2] + Z[n - k, 2]) / 2), 4) if 1 < k < n else None
    elif cut == "height" and v is not None and v > 0:
        out["groups"] = fcluster(Z, v, "distance").tolist()
        out["cutAt"] = v
    return out

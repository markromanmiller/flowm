#!/usr/bin/env python3
"""Link every node in project A with the node of the same id in project B (one link group each), so the editor shows
a dot when one copy's settings change (see "Linked nodes" in AGENTS.md). Run once after copying a project's flow into a new one.
Written through each project's flows/additions document, so open pages pick it up and can't overwrite it.

    python3 tools/link_projects.py A B [--server http://127.0.0.1:8744]
"""
import argparse, json, urllib.request, uuid

LOCAL = {"id", "x", "y", "w", "h", "code", "editedAt", "view", "board", "collapsed", "hideHave", "inactive", "link", "attrNameOld", "status"}


def group_of(project, n):
    """The node's link group; an older two-copy link {project, id} is named after the pair, as the editor does."""
    ln = n.get("link") or {}
    if ln.get("group"):
        return ln["group"]
    if ln.get("project"):
        return "pair:" + "|".join(sorted([f"{project}/{n['id']}", f"{ln['project']}/{ln['id']}"]))
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("a"); ap.add_argument("b")
    ap.add_argument("--server", default="http://127.0.0.1:8744")
    x = ap.parse_args()
    get = lambda path, p: json.load(urllib.request.urlopen(f"{x.server}/api/doc?path={path}&project={p}"))

    def put(path, p, data):
        r = urllib.request.Request(f"{x.server}/api/doc?path={path}&project={p}", data=json.dumps(data).encode(), method="PUT",
                                   headers={"Content-Type": "application/json"})
        return json.load(urllib.request.urlopen(r))
    fa, fb = (get("flows/flow", p)["data"] for p in (x.a, x.b))
    ia, ib = {n["id"]: n for n in fa["nodes"]}, {n["id"]: n for n in fb["nodes"]}
    pending = {}
    for i, n in ia.items():                      # same-id nodes form a link group (kept if one copy already has one)
        if i not in ib:
            continue
        group = group_of(x.a, n) or group_of(x.b, ib[i]) or "g-" + uuid.uuid4().hex[:12]
        base = {k: v for k, v in sorted(n.items()) if k not in LOCAL}     # the agreed version: A's settings now
        for p in (x.a, x.b):
            pending.setdefault(p, []).append({"node": i, "set": {"link": {"group": group, "base": base, "at": None}}})
    for p, patches in pending.items():
        adds = get("flows/additions", p)["data"] or {"items": []}
        adds["items"].append({"id": f"link-{x.a}-{x.b}-{uuid.uuid4().hex[:6]}", "label": f"Link nodes with their copies in {x.b if p == x.a else x.a}",
                              "nodes": [], "edges": [], "patches": patches})
        print(p, len(patches), "links", put("flows/additions", p, adds))


if __name__ == "__main__":
    main()

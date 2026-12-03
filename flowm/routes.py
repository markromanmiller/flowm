"""Route nodes are points on a wire (the page's thru()): a wire out of one stands for the wire into it.

through(flow) returns the flow's edges as they mean, with route nodes taken out, so nothing downstream needs to know
they exist.
"""


def through(nodes, edges):
    routes = {n["id"] for n in nodes if n.get("kind") == "route"}
    if not routes:
        return edges
    into = {}
    for e in edges:
        if e["to"] in routes:
            into.setdefault(e["to"], e)

    def up(e, seen=()):
        if e["from"] not in routes:
            return e
        u = into.get(e["from"])
        if u is None or e["from"] in seen:
            return None                         # a route point with nothing wired in, or a loop of them: carries nothing
        t = up(u, seen + (e["from"],))
        return t and {**e, "from": t["from"], "port": t["port"]}

    out = []
    for e in edges:
        if e["to"] in routes:
            continue
        r = up(e)
        if r is not None:
            out.append(r)
    return out

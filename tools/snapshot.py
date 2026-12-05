#!/usr/bin/env python3
"""What reaches every node and wire today, per project, as the page computes it: the "before" picture the refactor
is checked against. No model calls: the server runs from a temporary copy of the code and data, without .env.

    python3 tools/snapshot.py freeze --data ~/flowm-data --to ~/flowm-snapshots/data-YYYY-MM-DD
    python3 tools/snapshot.py take --data <frozen copy> [--code <checkout>] [--rules old|sets] [--out DIR] [--project P ...]
    python3 tools/snapshot.py compare A B          # two snapshot folders: what changed, per project

Compare like with like: the same frozen data, read by the old code (--code a checkout of master) and the new.

Each <project>.json holds, for every node, the items that reach it (and the Sheet rows that come into it), and for
every wire (as it means, through route points), the items it fires for (and the rows or items it carries). Ids only.
It also keeps what the page shows: each card's text and the wires as drawn (the SVG), so a change meant to be
invisible can be checked as invisible.
A wire that carries paper × item also lists the items (the page's itemsOn(), for each paper the wire fires for); an
item without an id is written <paper>:#<index>.
"""
import argparse, html, json, os, re, shutil, socket, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Put before the page's first script: counts requests in flight, so the probe can wait for the page to settle.
NETWATCH = """<script>window.__inflight = 0; window.__lastNet = Date.now(); window.__errors = [];
addEventListener("error", e => __errors.push(String(e.message) + " @" + (e.lineno || "?")));
addEventListener("unhandledrejection", e => __errors.push("promise: " + String(e.reason && (e.reason.message || e.reason))));
(() => { const f = window.fetch; window.fetch = function (...a) { __inflight++; __lastNet = Date.now();
  return f.apply(this, a).finally(() => { __inflight--; __lastNet = Date.now(); }); }; })();</script>
"""
# Appended to a copy of flow.html. It waits for the flow and the run to load, then asks the page's own rules.
PROBE = r"""
<script>
(function () {
  const RULES = "@RULES@", t0 = Date.now();
  const ready = () => typeof flow !== "undefined" && flow && flow.nodes && typeof libReady === "function" && libReady() && (typeof stmts === "undefined" || stmts);
  const key = e => `${e.from}.${e.port || ""}>${e.to}${e.slot ? "#" + e.slot : ""}`;
  function go() {
    let out;
    try {
      const papers = libIds(), nodes = {}, ws = {}, W = wires();
      for (const n of flow.nodes) nodes[n.id] = { kind: n.kind, code: n.code || "", inactive: !!n.inactive, reached: [] };
      for (const e of W) {
        const k = key(e); ws[k] = { from: e.from, port: e.port || "", to: e.to, slot: e.slot || "", order: !!isOrderWire(e), fires: [] };
        if (typeof rowsOnWire === "function") try { const r = rowsOnWire(e); if (r) ws[k].rows = r.map(rowId).sort(); } catch (x) { ws[k].rowError = String(x); }
      }
      if (RULES === "sets") {                          // the set evaluator (refactor step 1)
        const E = evalSets();          // a set is ids and a type: rows, parts (through the type's ▹) and the rest are told apart by lookups
        const isRow = (S, id) => typeof rowOf === "function" && !!rowOf(S.type, id);
        const rowsIn = S => typeof rowOf !== "function" ? [] : [...S.ids].map(id => rowOf(S.type, id)).filter(Boolean).map(rowId);
        const wholes = S => [...new Set([...S.ids].filter(id => !isRow(S, id)).map(id => biggerOf(S.type, id) || id))];
        const parts = S => [...S.ids].filter(id => !isRow(S, id) && (biggerOf(S.type, id) || itemOf(id)));
        for (const n of flow.nodes) { const S = E.nodeIn.get(n.id); if (!S) continue; nodes[n.id].reached = wholes(S); nodes[n.id].ids = [...S.ids]; const r = rowsIn(S); if (r.length) nodes[n.id].rows = r; }
        for (const e of W) { const S = E.wire.get(wireId(e)), w = ws[key(e)]; if (!S) continue; w.fires = wholes(S); w.ids = [...S.ids]; if (S.type) w.type = typeText(S.type);
          const its = parts(S); if (its.length) w.items = its; }
      } else for (const pid of papers) {               // as reachedFor() does
        const res = resOf(pid), memo = {};
        for (const n of flow.nodes) if (reaches(n.id, res, [], memo)) nodes[n.id].reached.push(pid);
        for (const e of W) if (arrowFires(e, res, [e.to], memo)) {
          const w = ws[key(e)]; w.fires.push(pid);
          let g = []; try { g = edgeGrain(e); } catch (x) {}
          if (g.length > 1 && g[0] === "paper") {        // paper × item: the items this paper sends, as the page's itemsOn() gives them
            w.items = w.items || [];
            try { itemsOn(e, pid).forEach((it, i) => w.items.push(it.id || `${pid}:#${i}`)); } catch (x) { w.itemError = String(x); }
          }
        }
      }
      if (RULES !== "sets") for (const n of flow.nodes) { try { const rs = rowsInto(n); if (rs.length) nodes[n.id].rows = rs.map(rowId).sort(); } catch (x) {} }
      for (const v of [...Object.values(nodes), ...Object.values(ws)]) { (v.reached || v.fires).sort(); if (v.items) v.items.sort(); if (v.rows) v.rows.sort(); if (v.ids) v.ids.sort(); }
      if (typeof matchPick === "object") { Object.keys(matchPick).forEach(k => delete matchPick[k]); render(); }   // its first pick depends on load order
      const cards = {}, flat = t => String(t || "").replace(/\s+/g, " ").trim();     // what the page shows: each card's text, and the wires as drawn
      document.querySelectorAll(".node[data-id]").forEach(el => { cards[el.dataset.id] = flat(el.textContent); });
      const g = document.getElementById("edgeG"), gc = g ? g.cloneNode(true) : null;   // wires as drawn, without coordinates (they follow card heights)
      if (gc) gc.querySelectorAll("*").forEach(x => ["d", "x", "y", "x1", "x2", "y1", "y2", "cx", "cy", "points", "transform", "width", "height"].forEach(a => x.removeAttribute(a)));
      out = { project: SAVE_CUR, rules: RULES, items: papers.slice().sort(), nodes, wires: ws, view: { cards, wires: gc ? gc.innerHTML : "" }, errors: [...new Set(window.__errors || [])] };
    } catch (err) { out = { error: String((err && err.stack) || err) }; }
    const pre = document.createElement("pre"); pre.id = "flowm-snapshot"; pre.textContent = JSON.stringify(out);
    document.body.appendChild(pre);
  }
  const quiet = () => window.__inflight === 0 && Date.now() - window.__lastNet > 1200;
  const peersIn = () => !flow.nodes.some(n => n.link) || (Array.isArray(peerList) && peerList.every(p => PEERS[p]));   // linked copies compared
  const loaded = () => ![...document.querySelectorAll(".node[data-id]")].some(el => /loading…/.test(el.textContent));
  const settled = () => ready() && quiet() && ((peersIn() && loaded()) || Date.now() - t0 > 20000);
  (function wait() { if (settled()) setTimeout(go, 500); else if (Date.now() - t0 < 30000) setTimeout(wait, 200); else go(); })();
})();
</script>
"""


def data_dir(arg):
    if arg:
        return Path(os.path.expanduser(arg))
    env = ROOT / ".env"
    for line in (env.read_text().splitlines() if env.exists() else []):
        if line.startswith("FLOWM_DATA="):              # read only this line: .env also holds keys
            return Path(os.path.expanduser(line.split("=", 1)[1].strip()))
    return ROOT / "data"


SKIP = shutil.ignore_patterns("pdfs", "docling", "backups", "logs", "history", "run-logs", "tuning", "__pycache__")


def freeze(a):
    src, dst = data_dir(a.data), Path(os.path.expanduser(a.to))
    if dst.exists():
        sys.exit(f"{dst} exists already")
    shutil.copytree(src, dst, ignore=SKIP)
    for f in dst.glob("projects/*/docs/runs__request.json"):
        f.unlink()
    print(f"froze {src} at {dst}")


def take(a):
    src = data_dir(a.data)
    root = Path(os.path.expanduser(a.code)) if a.code else ROOT
    out = Path(os.path.expanduser(a.out)); out.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="flowm-snapshot-"))
    try:
        code = tmp / "code"
        shutil.copytree(root / "flowm", code / "flowm", ignore=shutil.ignore_patterns("__pycache__"))
        (code / "web").mkdir(parents=True)
        page = (root / "web" / "flow.html").read_text()
        i = page.index("<script")
        (code / "web" / "flow.html").write_text(page[:i] + NETWATCH + page[i:] + PROBE.replace("@RULES@", a.rules))
        data = tmp / "data"
        shutil.copytree(src, data, ignore=SKIP)
        for f in data.glob("projects/*/docs/runs__request.json"):     # no queued run can start here
            f.unlink()
        s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
        env = {k: v for k, v in os.environ.items() if "KEY" not in k.upper()}
        env["FLOWM_DATA"] = str(data)
        srv = subprocess.Popen([sys.executable, "-m", "flowm.server", "--host", "127.0.0.1", "--port", str(port)], cwd=code,
                               env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        base = f"http://127.0.0.1:{port}"
        try:
            for _ in range(100):
                try:
                    projects = json.load(urllib.request.urlopen(base + "/api/projects", timeout=5))["projects"]; break
                except Exception:
                    time.sleep(0.2)
            names = [p if isinstance(p, str) else p.get("name") for p in projects]
            chrome = next((shutil.which(c) for c in ("google-chrome", "chromium", "chromium-browser", "chrome") if shutil.which(c)), None)
            if not chrome:
                sys.exit("needs Chrome or Chromium")
            for name in names:
                if a.project and name not in a.project:
                    continue
                dom = subprocess.run([chrome, "--headless=new", "--disable-gpu", "--no-sandbox", f"--user-data-dir={tmp / 'chrome'}",
                                      "--virtual-time-budget=60000", "--dump-dom", f"{base}/?project={name}"],
                                     capture_output=True, text=True, timeout=180).stdout
                m = re.search(r'<pre id="flowm-snapshot">(.*?)</pre>', dom, re.S)
                snap = json.loads(html.unescape(m.group(1))) if m else {"error": "no snapshot in the page"}
                (out / f"{name}.json").write_text(json.dumps(snap, indent=1, sort_keys=True))
                if "error" in snap:
                    print(f"{name}: ERROR {snap['error'][:300]}")
                else:
                    print(f"{name}: {len(snap.get('items', snap.get('papers')) or [])} items, {len(snap['nodes'])} nodes, {len(snap['wires'])} wires")
        finally:
            srv.terminate(); srv.wait(timeout=10)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def compare(a):
    A, B = Path(os.path.expanduser(a.a)), Path(os.path.expanduser(a.b))
    same = True
    for name in sorted({p.stem for p in A.glob("*.json")} | {p.stem for p in B.glob("*.json")}):
        fa, fb = A / f"{name}.json", B / f"{name}.json"
        if not fa.exists() or not fb.exists():
            print(f"{name}: only in {'B' if not fa.exists() else 'A'}"); same = False; continue
        x, y = json.loads(fa.read_text()), json.loads(fb.read_text())
        lines = []
        for lab, z in (("A", x), ("B", y)):
            if "error" in z:
                lines.append(f"  error in {lab}: {z['error'].splitlines()[0][:200]}")
        x.pop("rules", None); y.pop("rules", None)
        ix, iy = x.get("items", x.get("papers")), y.get("items", y.get("papers"))      # older snapshots said papers
        if ix != iy:
            lines.append(f"  items: {len(ix or [])} -> {len(iy or [])}")
        for part, field in (("nodes", "reached"), ("wires", "fires")):
            xs, ys = x.get(part) or {}, y.get(part) or {}
            for k in sorted(set(xs) | set(ys)):
                if k not in xs or k not in ys:
                    lines.append(f"  {part[:-1]} {k}: only in {'B' if k not in xs else 'A'}"); continue
                for f in (field, "rows", "items", "ids"):
                    p, q = set(xs[k].get(f) or []), set(ys[k].get(f) or [])
                    if p != q:
                        lab = xs[k].get("code") or k
                        lines.append(f"  {part[:-1]} {lab} {f}: -{len(p - q)} +{len(q - p)} (of {len(p)})")
        if (x.get("errors") or []) != (y.get("errors") or []):
            lines.append(f"  page errors: {x.get('errors') or []} -> {y.get('errors') or []}")
        vx, vy = x.get("view") or {}, y.get("view") or {}
        if vx and vy:
            cx, cy = vx.get("cards") or {}, vy.get("cards") or {}
            codes = {k: v.get("code") or k for k, v in (x.get("nodes") or {}).items()}
            for k in sorted(set(cx) | set(cy)):
                if cx.get(k) != cy.get(k):
                    a_, b_ = cx.get(k) or "", cy.get(k) or ""
                    i = next((j for j in range(min(len(a_), len(b_))) if a_[j] != b_[j]), min(len(a_), len(b_)))
                    lines.append(f"  card {codes.get(k, k)}: ...{a_[max(0, i - 40):i + 60]!r} -> ...{b_[max(0, i - 40):i + 60]!r}")
            if vx.get("wires") != vy.get("wires"):
                lines.append("  wires drawn differently")
        if lines:
            same = False
            print(f"{name}:"); print("\n".join(lines))
    print("same" if same else "differs")
    return 0 if same else 1


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    t = sub.add_parser("take"); t.add_argument("--data"); t.add_argument("--out", default="~/flowm-snapshots/before")
    t.add_argument("--project", action="append"); t.add_argument("--code")
    t.add_argument("--rules", choices=["old", "sets"], default="old", help="old: reaches()/arrowFires(); sets: evalSets()")
    f = sub.add_parser("freeze"); f.add_argument("--data"); f.add_argument("--to", required=True)
    c = sub.add_parser("compare"); c.add_argument("a"); c.add_argument("b")
    a = ap.parse_args()
    sys.exit({"take": take, "freeze": freeze, "compare": compare}[a.cmd](a))


if __name__ == "__main__":
    main()

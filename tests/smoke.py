#!/usr/bin/env python3
"""Smoke test: a server over a temporary copy of data/, the API, an addition, and (with Chrome) the page. No model calls,
no OpenAlex calls beyond what's already cached.

    python3 tests/smoke.py
"""
import json, os, shutil, socket, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ok = True


def check(what, cond, detail=""):
    global ok
    ok &= bool(cond)
    print(("PASS " if cond else "FAIL ") + what + (f"  ({detail})" if detail and not cond else ""))


def main():
    tmp = Path(tempfile.mkdtemp(prefix="flowm-smoke-"))
    shutil.copytree(ROOT / "data", tmp / "data", ignore=shutil.ignore_patterns("pdfs", "run-logs", "history"))
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    env = {**os.environ, "FLOWM_DATA": str(tmp / "data")}
    srv = subprocess.Popen([sys.executable, "-m", "flowm.server", "--host", "127.0.0.1", "--port", str(port)], cwd=ROOT, env=env,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    base = f"http://127.0.0.1:{port}"
    get = lambda p: json.load(urllib.request.urlopen(base + p, timeout=20))
    try:
        for _ in range(50):
            try:
                get("/api/projects"); break
            except Exception:
                time.sleep(0.2)
        pr = get("/api/projects")
        check("projects listed", pr["projects"], pr)
        name = pr["default"]
        st = get(f"/api/statements?project={name}")
        papers = [{"id": r[3]} for r in st["statements"] if r[2] == st["root"] and r[1] == "a320ff74-4942-4de1-9fe9-876803331d26"]
        check("paper list (anInclusion statements)", papers, st.get("root"))
        flow = get(f"/api/doc?path=flows/flow&project={name}")["data"]
        check("flow has nodes", flow and flow["nodes"])
        post = lambda p, body: json.load(urllib.request.urlopen(urllib.request.Request(base + p, data=json.dumps(body).encode(),
                                                                               headers={"Content-Type": "application/json"}, method="POST"), timeout=20))
        check("attributes", isinstance(post(f"/api/attrs/of?project={name}", {"ids": [p["id"] for p in papers[:5]]}), list))
        check("citations (backward)", "refs" in get(f"/api/cites?forward=0&project={name}"))
        c = get(f"/api/search/check?project={name}&q=" + urllib.parse.quote('"augmented reality" OR AR'))
        check("search check", c.get("ok"), c)
        bad = get(f"/api/search/check?project={name}&q=" + urllib.parse.quote("(a OR b"))
        check("search check reports a bad query", not bad.get("ok") and bad.get("error"), bad)
        add = {"items": [{"id": "smoke-1", "label": "smoke", "nodes": [{"id": "smoke1", "kind": "sketch", "code": "S99", "title": "smoke",
                                                                          "x": 0, "y": 0, "status": "draft"}], "edges": [], "patches": []}]}
        req = urllib.request.Request(f"{base}/api/doc?path=flows/additions&project={name}", data=json.dumps(add).encode(),
                                     method="PUT", headers={"Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=20)
        flow2 = get(f"/api/doc?path=flows/flow&project={name}")["data"]
        check("an addition is merged into the flow", any(n["id"] == "smoke1" for n in flow2["nodes"]))
        check("unknown project refused", _status(base + "/api/doc?path=flows/flow&project=nope") == 404)
        chrome = next((shutil.which(c) for c in ("google-chrome", "chromium", "chromium-browser", "chrome") if shutil.which(c)), None)
        if chrome:
            dom = subprocess.run([chrome, "--headless=new", "--disable-gpu", "--no-sandbox", f"--user-data-dir={tmp / 'chrome'}",
                                  "--virtual-time-budget=8000", "--dump-dom", base + "/"], capture_output=True, text=True, timeout=120).stdout
            n = dom.count('class="node ')
            check("page renders the nodes", n == len([x for x in flow2["nodes"] if not x.get("inactive")]), f"{n} drawn")
        else:
            print("SKIP page render (no Chrome/Chromium)")
    finally:
        srv.terminate()
        shutil.rmtree(tmp, ignore_errors=True)
    print("OK" if ok else "FAILED")
    sys.exit(0 if ok else 1)


def _status(url):
    try:
        return urllib.request.urlopen(url, timeout=20).status
    except urllib.error.HTTPError as e:
        return e.code


if __name__ == "__main__":
    import urllib.parse  # noqa: F401
    main()

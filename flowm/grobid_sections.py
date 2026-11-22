"""Summarize GROBID TEI output: the section outline a model would pick from, with word counts.

usage: python3 sections.py out/*.tei.xml          -> prints each paper's outline
       python3 sections.py --json out/x.tei.xml   -> JSON [{"n", "head", "words", "text"}] for one paper
"""
import json, re, sys
import xml.etree.ElementTree as ET

NS = {"t": "http://www.tei-c.org/ns/1.0"}


def words(el):
    return len(" ".join(el.itertext()).split())


def outline(path):
    root = ET.parse(path).getroot()
    title = " ".join(root.find(".//t:titleStmt/t:title", NS).itertext()) if root.find(".//t:titleStmt/t:title", NS) is not None else ""
    abstract = root.find(".//t:profileDesc/t:abstract", NS)
    secs = [{"n": "", "head": "(abstract)", "words": words(abstract) if abstract is not None else 0,
             "text": " ".join(abstract.itertext()).strip() if abstract is not None else ""}]
    for part in ("body", "back"):
        container = root.find(f".//t:text/t:{part}", NS)
        if container is None:
            continue
        for div in container.iter(f"{{{NS['t']}}}div"):
            head = div.find("t:head", NS)
            if head is None:
                continue
            paras = [" ".join(p.itertext()).strip() for p in div.findall("t:p", NS)]
            secs.append({"n": head.get("n", ""), "head": ("" if part == "body" else "[back] ") + " ".join(head.itertext()).strip(),
                         "words": sum(len(p.split()) for p in paras), "text": "\n".join(paras)})
    figs = root.findall(".//t:figure", NS)
    total = sum(s["words"] for s in secs)
    add_paths(secs)
    return title, secs, len(figs), total


MERGED = re.compile(r"^(.*?)\s+(\d+(?:\.\d+)+)\.?\s+(\S.*)$")


def add_paths(secs):
    """Give each section a "path" like "4 RESULTS > 4.2 Movement ...", rebuilt from section numbers.
    GROBID's TEI divs are flat, and it sometimes merges a parent heading with its first child
    ("EXPERIMENT 3.1 Apparatus" numbered 3); those are split so the parent appears in the path."""
    stack = {}  # number -> label
    for s in secs:
        n, head = s["n"].rstrip("."), s["head"]
        m = MERGED.match(head) if n else None
        if m and m.group(2).startswith(n + "."):
            stack[n] = f"{n} {m.group(1)}"
            n, head = m.group(2), m.group(3)
        if not n or head.startswith("[back]") or s["head"] == "(abstract)":
            s["path"] = head
            continue
        parts = n.split(".")
        stack = {k: v for k, v in stack.items() if n.startswith(k + ".")}
        stack[n] = f"{n} {head}"
        s["path"] = " > ".join(stack[".".join(parts[:i])] for i in range(1, len(parts) + 1) if ".".join(parts[:i]) in stack)



if __name__ == "__main__":
    if sys.argv[1] == "--json":
        print(json.dumps(outline(sys.argv[2])[1], indent=1))
    else:
        for p in sys.argv[1:]:
            title, secs, nfig, total = outline(p)
            print(f"\n=== {p.rsplit('/', 1)[-1][:4]} {title[:80]}  ({len(secs)} sections, {total} words in sections, {nfig} figures/tables)")
            for s in secs:
                print(f"  {s['path'][:80]:80} {s['words']:>5}w")

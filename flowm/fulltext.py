#!/usr/bin/env python3
"""A paper's PDF -> data/fulltext/<id8>.txt, the text that full-text questions read.

GROBID (GROBID_URL) turns the PDF into TEI XML (kept next to the PDF as <paper id>.tei.xml); grobid_sections.outline
turns that into titled sections. GROBID's docker image is started if it isn't running (GROBID_AUTOSTART).

    python3 -m flowm.fulltext <paper.pdf> <paper id>
"""
import subprocess, sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent)); __package__ = "flowm"
from . import config, grobid_sections, pdf_match  # noqa: E402


def path(pid):
    return config.FULLTEXT / f"{pid[:8]}.txt"


def has(pid):
    return path(pid).exists()


def convert(pdf, pid):
    """Returns (path, words); raises SystemExit with a reason when it can't."""
    if not pdf_match.grobid_up():
        raise SystemExit(f"GROBID isn't answering at {config.GROBID_URL}")
    config.PDFS.mkdir(parents=True, exist_ok=True)
    tei = config.PDFS / f"{pid}.tei.xml"
    subprocess.run(["curl", "-s", "-m", "300", "-F", f"input=@{pdf}", "-F", "consolidateHeader=0",
                    config.GROBID_URL + "/api/processFulltextDocument", "-o", str(tei)], check=True)
    title, secs, _, _ = grobid_sections.outline(str(tei))
    out = [f"TITLE: {title}", ""]
    for s in secs:
        if s["text"].strip():
            out += [f"{'ABSTRACT' if s['head'] == '(abstract)' else s.get('path', s['head'])}:", s["text"], ""]
    text = "\n".join(out)
    if len(text.split()) < 300:
        raise SystemExit(f"too little text came out ({len(text.split())} words)")
    dest = path(pid)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(text)
    return dest, len(text.split())


if __name__ == "__main__":
    d, n = convert(Path(sys.argv[1]), sys.argv[2])
    print(d, n, "words")

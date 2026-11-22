"""FlowM settings: one .env file at the repo root (see .env.example), overridable by real environment variables.

Everything else has a default. Paths are under the data directory (FLOWM_DATA, default ./data):
    data/sets/*.csv                Trunky-format statement sets: papers, their attributes, citations, PDF locations
    data/projects/<name>/          one project (a review): project.json, docs/ (flow, answers, results), history/
    data/fulltext/<id8>.txt        full text of a paper, from its PDF (GROBID)
    data/pdfs/<paper id>.pdf       uploaded PDFs
    data/cache/                    OpenAlex responses (works, searches, citing works)
"""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load_env(path):
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


_load_env(ROOT / ".env")


def get(name, default=""):
    return os.environ.get(name, default)


def key(name):
    """A required secret; a clear message if it's missing (never printed)."""
    v = get(name)
    if not v:
        raise SystemExit(f"{name} is not set: copy .env.example to .env and fill it in")
    return v


DATA = Path(get("FLOWM_DATA", str(ROOT / "data"))).expanduser().resolve()
SETS = DATA / "sets"
PROJECTS = DATA / "projects"
FULLTEXT = DATA / "fulltext"
PDFS = DATA / "pdfs"
CACHE = DATA / "cache"
WEB = ROOT / "web"

HOST = get("FLOWM_HOST", "127.0.0.1")
PORT = int(get("FLOWM_PORT", "8744"))
DEFAULT_PROJECT = get("FLOWM_DEFAULT_PROJECT", "")          # empty: the first project, alphabetically

OPENROUTER_URL = get("OPENROUTER_URL", "https://openrouter.ai/api")
JEV_MODEL = get("FLOWM_JEV_MODEL", "typesafe/jev-1.14")      # yes/no and choice questions (OpenRouter decisions endpoint)
EXTRACT_MODEL = get("FLOWM_EXTRACT_MODEL", "deepseek/deepseek-v4.1-flash")   # extraction questions (chat completions)

GROBID_URL = get("GROBID_URL", "http://127.0.0.1:8070")
GROBID_IMAGE = get("GROBID_IMAGE", "lfoppiano/grobid:0.8.1")
GROBID_AUTOSTART = get("GROBID_AUTOSTART", "1") == "1"       # start the docker image when it isn't running


def openrouter_key():
    return key("OPENROUTER_API_KEY")


def openalex_key():
    return get("OPENALEX_API_KEY")                            # optional: OpenAlex works without one, with lower limits

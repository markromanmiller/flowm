"""FlowM settings: one .env file at the repo root (see .env.example), overridable by real environment variables.

Everything else has a default. Paths are under the data directory (FLOWM_DATA, default ./data):
    data/sets/*.csv                Trunky-format statement sets: items, what is said about them, answers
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


class MissingKey(RuntimeError):
    """A required key isn't set. The message says how to set it."""


KEY_LABEL = {"OPENROUTER_API_KEY": "OpenRouter key", "OPENALEX_API_KEY": "OpenAlex key"}


def key(name):
    """A required secret; a clear message if it's missing (never printed)."""
    v = get(name)
    if not v:
        raise MissingKey(f"No {KEY_LABEL.get(name, name)} is set, so this can't run. Add it in Menu → Settings "
                         f"(or put {name}=… in the .env file and restart FlowM).")
    return v


def set_key(name, value):
    """Save a key in .env (replacing its line, or adding one) and use it from now on, without a restart."""
    f = ROOT / ".env"
    lines = f.read_text().splitlines() if f.exists() else []
    lines = [x for x in lines if not x.strip().startswith(name + "=")] + ([f"{name}={value}"] if value else [])
    f.write_text("\n".join(lines) + "\n")
    os.chmod(f, 0o600)
    if value:
        os.environ[name] = value
    else:
        os.environ.pop(name, None)


DATA = Path(get("FLOWM_DATA", str(ROOT / "data"))).expanduser().resolve()
SETS = DATA / "sets"
PROJECTS = DATA / "projects"
FULLTEXT = DATA / "fulltext"
PDFS = DATA / "pdfs"
CACHE = DATA / "cache"
LIBRARIES = ("papers", "canvas")       # modules that add kinds of item (flowm/sources.py load()): texts, nouns, routes, docs
WEB = ROOT / "web"

HOST = get("FLOWM_HOST", "127.0.0.1")
PORT = int(get("FLOWM_PORT", "8744"))
DEFAULT_PROJECT = get("FLOWM_DEFAULT_PROJECT", "")          # empty: the first project, alphabetically

OPENROUTER_URL = get("OPENROUTER_URL", "https://openrouter.ai/api")
# The models a new question node starts with (its Model field), and the one a node with an empty Model field uses: this
# FlowM's own setting (Menu → Settings, kept in .env), so each person's FlowM has its own defaults.
MODEL_DEFAULTS = {"FLOWM_JEV_MODEL": "typesafe/jev-1.14",              # yes/no and choice questions (OpenRouter decisions endpoint)
                  "FLOWM_EXTRACT_MODEL": "deepseek/deepseek-v4.1-flash",  # extraction questions (chat completions)
                  "FLOWM_EMBED_MODEL": "qwen/qwen3-embedding-8b"}         # Embed nodes (embeddings endpoint)
JEV_MODEL = get("FLOWM_JEV_MODEL", MODEL_DEFAULTS["FLOWM_JEV_MODEL"])
EXTRACT_MODEL = get("FLOWM_EXTRACT_MODEL", MODEL_DEFAULTS["FLOWM_EXTRACT_MODEL"])


def jev_model():
    return get("FLOWM_JEV_MODEL") or MODEL_DEFAULTS["FLOWM_JEV_MODEL"]


def extract_model():
    return get("FLOWM_EXTRACT_MODEL") or MODEL_DEFAULTS["FLOWM_EXTRACT_MODEL"]


def embed_model():
    return get("FLOWM_EMBED_MODEL") or MODEL_DEFAULTS["FLOWM_EMBED_MODEL"]


def model_of(n):
    """The model a question or Embed node is asked with: its own Model field, or this FlowM's default for its kind."""
    return str(n.get("model") or "").strip() or {"extract": extract_model, "embed": embed_model}.get(n.get("kind"), jev_model)()

GROBID_URL = get("GROBID_URL", "http://127.0.0.1:8070")
GROBID_IMAGE = get("GROBID_IMAGE", "lfoppiano/grobid:0.8.1")
GROBID_AUTOSTART = get("GROBID_AUTOSTART", "1") == "1"       # start the docker image when it isn't running


def openrouter_key():
    return key("OPENROUTER_API_KEY")


def openalex_key():
    return get("OPENALEX_API_KEY")                            # optional: OpenAlex works without one, with lower limits

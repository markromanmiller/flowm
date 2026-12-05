"""OpenAlex client shared by the Search and Citations nodes and tools/fetch_openalex.py.

Responses are cached as JSON files in data/cache/openalex/ (one per request), so a repeated request costs nothing.
OpenAlex works without a key; OPENALEX_API_KEY in .env raises the limits. It reports about $0.001 per call.
"""
import hashlib, json, re, time, urllib.error, urllib.parse, urllib.request

from . import config

DIR = config.CACHE / "openalex"


def get(path, cache=True, only_cached=False, **params):
    """GET https://api.openalex.org/<path>?<params>, retrying on 429. Cached unless cache=False; only_cached returns
    None instead of calling when the response isn't cached yet."""
    f = DIR / (re.sub(r"[^A-Za-z0-9]+", "_", path + "_" + json.dumps(params, sort_keys=True))[:150] + "_" +
               hashlib.sha1(json.dumps([path, params], sort_keys=True).encode()).hexdigest()[:10] + ".json")
    if cache and f.exists():
        return json.loads(f.read_text())
    if only_cached:
        return None
    q = dict(params)
    if config.openalex_key():
        q["api_key"] = config.openalex_key()
    url = f"https://api.openalex.org/{path}?" + urllib.parse.urlencode(q)
    for attempt in range(5):
        try:
            with urllib.request.urlopen(url, timeout=60) as r:
                data = json.load(r)
            break
        except urllib.error.HTTPError as e:
            if e.code != 429:
                raise RuntimeError(f"OpenAlex said {e.code}: {e.read()[:300].decode(errors='replace')}")
            time.sleep(2 ** attempt)
    else:
        raise RuntimeError("OpenAlex kept saying too many requests")
    if isinstance(data, dict):
        data["_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")          # when it was fetched (shown on Search nodes)
    if cache:
        DIR.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(data))
    return data


def short(wid):
    """W123 from a W123 or https://openalex.org/W123."""
    return str(wid).strip().rstrip("/").rsplit("/", 1)[-1]


def abstract(work):
    inv = work.get("abstract_inverted_index") or {}
    return " ".join(t for _, t in sorted((i, t) for t, ix in inv.items() for i in ix))


def row(w):
    """A work as a short display row."""
    au = [a.get("author", {}).get("display_name", "") for a in w.get("authorships") or []]
    return {"id": short(w["id"]), "title": w.get("display_name") or "", "year": w.get("publication_year"),
            "authors": (au[0].split()[-1] + (" et al." if len(au) > 2 else f" & {au[1].split()[-1]}" if len(au) == 2 else "")) if au and au[0] else "",
            "citedBy": w.get("cited_by_count"), "doi": (w.get("doi") or "").replace("https://doi.org/", ""),
            "venue": ((w.get("primary_location") or {}).get("source") or {}).get("display_name") or ""}


def paper_fields(w):
    """A work as the fields papers.add_paper takes."""
    return {"title": (w.get("display_name") or "").rstrip("."), "abstract": abstract(w), "year": w.get("publication_year"),
            "authors": [a.get("author", {}).get("display_name", "") for a in w.get("authorships") or [] if a.get("author")],
            "venue": ((w.get("primary_location") or {}).get("source") or {}).get("display_name") or "",
            "doi": (w.get("doi") or "").replace("https://doi.org/", ""), "openalex": short(w["id"])}


def citers(wid):
    """OpenAlex IDs of the works citing wid (paged, cached)."""
    out, cursor = [], "*"
    while cursor:
        r = get("works", filter=f"cites:{wid}", per_page=200, cursor=cursor, select="id")
        out += [short(w["id"]) for w in r["results"]]
        cursor = r["meta"].get("next_cursor") if r["results"] else None
    return out


def works(ids):
    """{W: row} for these OpenAlex IDs, 50 per call (cached per batch)."""
    ids = [i for i in dict.fromkeys(ids) if i.startswith("W") and i[1:].isdigit()]
    out = {}
    for i in range(0, len(ids), 50):
        batch = sorted(ids[i:i + 50])
        r = get("works", filter="openalex:" + "|".join(batch), per_page=50,
                select="id,display_name,publication_year,authorships,cited_by_count,doi,primary_location")
        out.update({short(w["id"]): row(w) for w in r["results"]})
    return out

"""An item's own texts, read by name ("title + abstract", "full text", ...) without the core knowing what the items are.

A library registers a reader for each text its items have, and a noun for its items (the prompts say what the text is:
"Below is a research paper."). config.LIBRARIES lists the libraries; load() imports them, and they register.
"""
import importlib

from . import config

READERS = {}          # text name -> fn(project, item) -> (text, label) or None (not one of its items)
NOUNS = []            # fn(project, item) -> (noun, short noun) or None
DEFAULTS = {}         # "jev" | "extract" -> the text a new question of that family reads when its Reads is empty


def register(name, fn):
    READERS[name] = fn


def register_noun(fn):
    NOUNS.append(fn)


def register_default(family, name):
    DEFAULTS[family] = name


def default_text(family):
    """The text a question of this family ("jev", "extract") reads when its Reads is empty."""
    load()
    return DEFAULTS.get(family, "")


def read(project, item, name):
    """(text, label) of the item's text called name, or None when no library has that text for it."""
    load()
    fn = READERS.get(name)
    return fn(project, item) if fn else None


def noun(project, item):
    """What the item is, for a prompt: (noun, short noun), e.g. ("research paper", "paper"); ("item", "item") if no
    library says."""
    load()
    for fn in NOUNS:
        r = fn(project, item)
        if r:
            return r
    return ("item", "item")


def article(word):
    return ("an " if word[:1].lower() in "aeiou" else "a ") + word


_loaded = []


def load():
    """Import the libraries (config.LIBRARIES) once; each registers its texts, nouns and routes. Returns the modules."""
    if not _loaded:
        _loaded.extend(importlib.import_module(f"{__package__}.{name}") for name in config.LIBRARIES)
    return _loaded

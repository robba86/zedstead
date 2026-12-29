"""The names a config editor shows, for the Configs page's card filter.

Read from the editor's own `load()`, so a search for a setting finds the card
whose file holds it (IdleModeStartup finds Globals). A form gives its field
keys, labels and section titles; a table gives its column names and the cells
that read as an identifier (an event's name), never a number, a URL, a
sentence or a `redact.SECRET_KEYS` column. Values of form fields are never
read: they hold the passwords.

Cached per file version (path, mtime, size), so the listing loads a file again
only after it changed.
"""

from __future__ import annotations

import re
from typing import Any

from app.shared.config import DayzConfig
from app.web.editors import EditorSpec
from app.web.editors._raw import RawTarget
from app.web.redact import SECRET_KEYS

# A cell worth searching: a class or setting name, not a value.
_IDENTIFIER = re.compile(r"[A-Za-z_][A-Za-z0-9_.\-]{2,79}")
_NAME_FIELDS = ("key", "label", "title")

# Keyed by editor id and file paths (one per instance), holding the version.
_cache: dict[tuple, tuple[tuple, list[str]]] = {}


def _file_version(targets: list[RawTarget]) -> tuple | None:
    out = []
    for t in targets:
        try:
            st = t.source.stat()
        except OSError:
            return None
        out.append((st.st_mtime_ns, st.st_size))
    return tuple(out)


def _collect(payload: Any, names: set[str]) -> None:
    if isinstance(payload, list):
        for item in payload:
            _collect(item, names)
        return
    if not isinstance(payload, dict):
        return
    for field in _NAME_FIELDS:
        if isinstance(payload.get(field), str):
            names.add(payload[field])
    columns = payload.get("columns")
    if isinstance(columns, list) and isinstance(payload.get("rows"), list):
        keys = [c["key"] for c in columns if isinstance(c, dict) and c.get("key") not in SECRET_KEYS]
        for row in payload["rows"]:
            values = row.get("values", {}) if isinstance(row, dict) else {}
            for key in keys:
                cell = values.get(key)
                if isinstance(cell, str) and _IDENTIFIER.fullmatch(cell):
                    names.add(cell)
    for key, value in payload.items():
        if key not in ("value", "values", "help", "rows") and isinstance(value, (dict, list)):
            _collect(value, names)


def editor_keywords(spec: EditorSpec, config: DayzConfig, targets: list[RawTarget]) -> list[str]:
    """The sorted names `spec`'s editor shows; [] when its file does not load
    (the editor itself then says why)."""
    if spec.kind == "text":
        return []
    version = _file_version(targets) if targets else None
    slot = (spec.id, *(str(t.source) for t in targets))
    cached = _cache.get(slot)
    if version is not None and cached and cached[0] == version:
        return cached[1]
    try:
        names: set[str] = set()
        _collect(spec.load(config), names)
    except Exception:  # noqa: BLE001 - a broken file must not break the listing
        return []
    result = sorted(n for n in names if n.strip())
    if version is not None:
        _cache[slot] = (version, result)
    return result

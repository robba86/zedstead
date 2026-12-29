"""A mod list file: the DayZ Launcher's export, or plain text.

The Launcher export (Mods → Share → Export to file) is an HTML page with one
``<tr data-type="ModContainer">`` per mod: a ``<td data-type="DisplayName">``
holds the mod's name and an ``<a data-type="Link">`` its Workshop address
(``…filedetails/?id=<id>``). A local mod (not from the Workshop) has no link,
so it cannot be installed from here and is reported as skipped.

The text form (.txt or .csv) has one mod a line: ``name, id``. The ID is the
last field (after a comma, semicolon or tab), so a name may hold commas; it can
also be a Workshop address, or stand alone. Blank lines and ``#`` lines are
ignored.

The file is third-party input: an ID passes only through
``mods.is_workshop_id`` and a name only through ``mod_ops.title_mod_name``.
A name that fails is dropped, and the install then names the mod the way it
names any mod installed by ID.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from html.parser import HTMLParser

# The most a list file may be. The Launcher writes about 450 bytes a mod plus
# a 2 KB stylesheet, so 2 MB is thousands of mods in either form.
MAX_LIST_BYTES = 2 * 1024 * 1024

_WORKSHOP_ID = re.compile(r"[?&]id=(\d+)")
_TEXT_FIELD_SPLIT = re.compile(r"[,;\t]")


class LauncherListError(ValueError):
    """The file is not a mod list: neither a Launcher export nor ``name, id`` lines."""


@dataclass(frozen=True)
class LauncherMod:
    workshop_id: str
    title: str  # the Launcher's display name, as written
    name: str | None  # the ``@Name`` it gives the mod, or None when it cannot be one


@dataclass
class LauncherList:
    mods: list[LauncherMod] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)  # display names of rows with no Workshop ID

    def id_names(self) -> dict[str, str]:
        """``{workshop_id: "@Name"}`` for the install's name hints."""
        return {m.workshop_id: m.name for m in self.mods if m.name}


class _RowCollector(HTMLParser):
    """Collects (display name, link href) per ModContainer row."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.rows: list[tuple[str, str]] = []
        self._in_row = False
        self._in_name = False
        self._name: list[str] = []
        self._href = ""

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        kind = a.get("data-type")
        if tag == "tr" and kind == "ModContainer":
            self._in_row, self._name, self._href = True, [], ""
        elif self._in_row and tag == "td" and kind == "DisplayName":
            self._in_name = True
        elif self._in_row and tag == "a" and kind == "Link" and not self._href:
            self._href = a.get("href") or ""

    def handle_endtag(self, tag):
        if tag == "td":
            self._in_name = False
        elif tag == "tr" and self._in_row:
            self._in_row = False
            self.rows.append((" ".join("".join(self._name).split()), self._href))

    def handle_data(self, data):
        if self._in_name:
            self._name.append(data)


def _id_from(field: str) -> str:
    """The Workshop ID a field names: the number itself or an address's ``id=``."""
    field = field.strip().strip('"\'').strip()
    match = _WORKSHOP_ID.search(field)
    return match.group(1) if match else field


def _html_rows(text: str) -> list[tuple[str, str]]:
    """``(display name, workshop id field)`` per Launcher ModContainer row."""
    collector = _RowCollector()
    collector.feed(text)
    collector.close()
    return [(title, _id_from(href)) for title, href in collector.rows]


def _text_rows(text: str) -> list[tuple[str, str]]:
    """``(name, workshop id field)`` per ``name, id`` line. The first line with
    content, after any ``#`` comments, is a header (``name,id``) and is left out
    when its last field is not a number."""
    rows: list[tuple[str, str]] = []
    first = True
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = _TEXT_FIELD_SPLIT.split(line)
        wid = _id_from(parts[-1])
        name = line[: len(line) - len(parts[-1])].rstrip(",;\t ").strip().strip('"\'').strip()
        if first:
            first = False
            if not wid.isdigit():
                continue
        rows.append((" ".join(name.split()), wid))
    return rows


def parse(text: str) -> LauncherList:
    """The mods in a list file, in the file's order, each ID once.

    Raises ``LauncherListError`` when the file names no mod at all.
    """
    from app.modmgr.mod_ops import title_mod_name
    from app.modmgr.mods import is_workshop_id

    rows = _html_rows(text) or ([] if "<html" in text.lower() else _text_rows(text))
    if not rows:
        raise LauncherListError(
            "No mods found. Export the list from the DayZ Launcher (Mods → Share → Export to "
            "file), or write one mod a line as: name, workshop id."
        )

    result = LauncherList()
    seen: set[str] = set()
    for title, wid in rows:
        if not is_workshop_id(wid):
            result.skipped.append(title or wid or "(unnamed)")
            continue
        if wid in seen:
            continue
        seen.add(wid)
        result.mods.append(LauncherMod(wid, title, title_mod_name(title) if title else None))
    return result


def decode(data: bytes) -> str:
    """The file's text. The Launcher writes UTF-8, sometimes with a BOM."""
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError as e:
        raise LauncherListError("The file is not UTF-8 text, so it is not a mod list.") from e


def installed_ids(config) -> set[str]:
    """The Workshop IDs of the mods already in the mod list."""
    from app.modmgr import modlist
    from app.modmgr.mod_ops import resolve_names_to_ids

    names, cached = modlist.installed_and_ids(config)
    return set(resolve_names_to_ids(names, cached).values())

"""Fit a types file to a map whose loot flags are not Bohemia's.

Namalsk defines no ``<usage>`` flag in its cfglimitsdefinition.xml. Its
mapgroupproto.xml places loot by ``<tag>`` (military, industrial, civilian ...)
and its areaflags by value tier. A mod's entry written for Chernarus
(``<usage name="Military"/>``, ``<tag name="shelves"/>``) names flags such a map
does not have, matches no spawn point and never spawns, and nothing says so.

On a map that defines no usage flag, `fit_types_copy` rewrites the copy that
goes into ``custom/``: a usage becomes the map's tag of the same meaning
(`USAGE_TAGS`), and a tag, usage or value the map does not define is dropped.
The mod's file and the admin's manual file stay as they are, so the same file
still spawns as written on Chernarus. A map with usage flags is never touched:
there a usage it lacks is the admin's to see in the RPT, not ours to guess.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

#: Bohemia's usage flag -> the tag a usage-less map uses for the same places.
#: Only a name the map's own limits define is ever written, so a map with other
#: tags gets the exact-name match or nothing.
USAGE_TAGS = {
    "town": "civilian",
    "village": "civilian",
    "office": "civilian",
    "school": "civilian",
    "lunapark": "civilian",
    "medic": "medical",
    "prison": "police",
}


@dataclass(frozen=True)
class MapFlags:
    """The loot flag names a mission's limits files define, keyed lowercase to
    the map's own spelling."""

    tags: dict[str, str]
    usages: frozenset[str]
    values: frozenset[str]
    usage_groups: frozenset[str]
    value_groups: frozenset[str]

    @property
    def without_usage(self) -> bool:
        return not self.usages and not self.usage_groups


def map_flags(mission_dir: Path) -> MapFlags | None:
    """The flags *mission_dir* defines, or None when its cfglimitsdefinition.xml
    is missing or unreadable: then nothing is known and nothing is rewritten."""
    from app.xml.limitsdefinition_xml import (
        get_limitsdefinition_path,
        get_limitsdefinitionuser_path,
        parse_limitsdefinition,
        parse_limitsdefinitionuser,
    )

    try:
        path = get_limitsdefinition_path(mission_dir) if mission_dir.is_dir() else None
        if path is None:
            return None
        limits = parse_limitsdefinition(path)
        user_path = get_limitsdefinitionuser_path(mission_dir)
        user = parse_limitsdefinitionuser(user_path) if user_path else None
    except (ET.ParseError, OSError, ValueError):
        return None

    def lower(entries) -> frozenset[str]:
        return frozenset(e.name.lower() for e in entries if e.name)

    return MapFlags(
        tags={e.name.lower(): e.name for e in limits.tags if e.name},
        usages=lower(limits.usages),
        values=lower(limits.values),
        usage_groups=lower(user.usage_groups) if user else frozenset(),
        value_groups=lower(user.value_groups) if user else frozenset(),
    )


def _defined(el: ET.Element, names: frozenset[str], groups: frozenset[str]) -> bool:
    """Whether a ``<usage>``/``<value>`` names a flag (``name=``) or a user group
    (``user=``) the map defines. An element with neither (``<usage />``) is kept."""
    if el.get("name"):
        return el.get("name", "").lower() in names
    if el.get("user"):
        return el.get("user", "").lower() in groups
    return True


def fit_types_root(root: ET.Element, flags: MapFlags) -> list[str]:
    """Rewrite every ``<type>`` under *root* for *flags* in place; the names of
    the entries that changed. Only for a map without usage flags."""
    changed: list[str] = []
    for entry in root.iter("type"):
        before = ET.tostring(entry)
        tags = [t.get("name", "").lower() for t in entry.findall("tag")]
        for usage in entry.findall("usage"):
            name = usage.get("name", "").lower()
            tag = name if name in flags.tags else USAGE_TAGS.get(name, "")
            if tag in flags.tags and tag not in tags:
                ET.SubElement(entry, "tag", name=flags.tags[tag])
                tags.append(tag)
            if not _defined(usage, flags.usages, flags.usage_groups):
                entry.remove(usage)
        for tag_el in entry.findall("tag"):
            if tag_el.get("name", "").lower() not in flags.tags:
                entry.remove(tag_el)
        for value in entry.findall("value"):
            if not _defined(value, flags.values, flags.value_groups):
                entry.remove(value)
        if ET.tostring(entry) != before:
            changed.append(entry.get("name", ""))
    return changed


def fit_types_copy(path: Path, flags: MapFlags | None) -> list[str]:
    """Fit the ``custom/`` copy at *path* to the map (module docstring); the
    names of the entries that changed. Writes only when one did, and only on a
    map without usage flags."""
    from app.xml.xml_utils import load_xml, save_xml

    if flags is None or not flags.without_usage:
        return []
    try:
        tree = load_xml(path, preserve_comments=True)
    except (ET.ParseError, OSError):
        return []
    changed = fit_types_root(tree.getroot(), flags)
    if changed:
        save_xml(tree, path, snapshot=False)
    return changed


def fitted_note(changed: list[str]) -> str:
    """The log sentence for a copy `fit_types_copy` changed, or ""."""
    if not changed:
        return ""
    return (
        f" Fitted {len(changed)} entr{'y' if len(changed) == 1 else 'ies'} to this map's loot flags"
        " (it has no usage flags: usage became its tag, flags it lacks were dropped)."
    )

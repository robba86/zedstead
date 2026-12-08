"""The loot budget: how many loot points a map has per usage and category,
and how much of them every types file asks for (plans/96).

DayZ caps the items on the map by its loot points, not by a total count. A
building kind in ``mapgroupproto.xml`` has containers with points, and a
``lootmax`` on each container and on the whole building caps how many items it
holds at once. The Central Economy (CE) refills the items furthest below their
nominal first, so a mod whose items ask for more than a key's points takes
them from the vanilla items of that key. Measured on stock Chernarus (plans/96
step 0): ten Military weapons at nominal 200 cut the other Military weapons on
the map by 18 %, and the same ten at nominal 20 changed nothing.

A key is ``(usage, category)``. On a map without usage flags (Namalsk), it is
``(tag, category)``. ``*`` stands for "not limited by it": an item with no
usage, or no category. A container that takes several categories counts in
every key it can serve, so the keys overlap and their sum is more than the
map's real point count. The budget is a cap per key, and every surface says so.

The value tier stays unchecked, as in `app.maps.loot_map`: tiers live in
``areaflags.map``, which nothing in Zedstead reads. A capacity is therefore an
upper bound.

This module is the one place the budget is computed (`app/ops/CLAUDE.md`).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from app.maps import loot_map
from app.maps.loot_map import Container, LootIndex, TypeInfo
from app.ops.mission_baseline import MISSION

#: A key's part that does not limit: an item with no usage or no category.
ANY = "*"

Key = tuple[str, str]

VANILLA = "vanilla"
SHIPPED = "shipped"
AUTO = "auto"

#: The manual file id of the vanilla raise (`raise_vanilla`). It has no mod,
#: and its entries count as vanilla.
VANILLA_FILE_ID = "balance-vanilla"

#: The note `mod_autoconfig.apply` writes on its files. A manual file with it
#: is Auto configure's, so the balancer may scale it. A library file or the
#: admin's own file counts as shipped.
AUTO_NOTE_PREFIX = "Auto configure"


# ── Keys ─────────────────────────────────────────────────────────────────


def tag_mode(index: LootIndex) -> bool:
    """Whether the map keys loot by tag: no building has a usage (Namalsk)."""
    return bool(index.groups) and not index.usage_to_groups


def item_keys(item: TypeInfo, *, tags: bool) -> list[Key]:
    """The keys *item* takes points from, sorted. Its nominal splits evenly
    over them (an item with two usages asks for half in each)."""
    category = item.category or ANY
    if tags:
        firsts = [item.tag] if item.tag else [ANY]
    else:
        firsts = sorted(item.usages) or [ANY]
    return [(first, category) for first in firsts]


def key_label(key: Key) -> str:
    """How a key reads in the panel: ``Military / weapons``, ``any usage``."""
    first, category = key
    return f"{'any' if first == ANY else first} / {'any category' if category == ANY else category}"


def _probe(key: Key, tags: bool) -> TypeInfo:
    """An item that stands for every item of *key*, for `loot_map.groups_for`
    and `loot_map.container_matches` (the one matching rule)."""
    first, category = key
    return TypeInfo(
        name="", owner="", nominal=1,
        category="" if category == ANY else category,
        tag=first if tags and first != ANY else "",
        usages=frozenset() if tags or first == ANY else frozenset({first}),
        values=frozenset(), crafted=False, deloot=False, defined_by=(),
    )


# ── Capacity ─────────────────────────────────────────────────────────────


def _container_cap(c: Container) -> int:
    """The items *c* holds at once: its points, capped by its ``lootmax``."""
    return c.points if c.lootmax is None else min(c.points, c.lootmax)


def capacity_of(index: LootIndex, key: Key, *, tags: bool | None = None) -> int:
    """The loot points of *key* on the whole map.

    Per building kind that the key's items can spawn in: the sum of
    `_container_cap` over the containers that take them, capped by the group's
    ``lootmax``, times the number of such buildings on the map.
    """
    tags = tag_mode(index) if tags is None else tags
    probe = _probe(key, tags)
    total = 0
    for group_key in loot_map.groups_for(probe, index):
        count = len(index.positions.get(group_key, ()))
        if not count:
            continue
        group = index.groups[group_key]
        held = sum(
            _container_cap(c) for c in group.containers
            if c.points > 0 and loot_map.container_matches(probe, c)
        )
        if group.lootmax is not None:
            held = min(held, group.lootmax)
        total += held * count
    return total


def map_keys(index: LootIndex) -> set[Key]:
    """Every key a building on the map can serve."""
    tags = tag_mode(index)
    keys: set[Key] = set()
    for group_key, group in index.groups.items():
        if not index.positions.get(group_key):
            continue
        for c in group.containers:
            if c.points <= 0:
                continue
            firsts = c.tags if tags else group.usages
            for first in firsts:
                for category in c.categories:
                    keys.add((first, category))
    return keys


def capacity(index: LootIndex, keys=None) -> dict[Key, int]:
    """``{key: loot points}`` for *keys*, by default every key of the map."""
    tags = tag_mode(index)
    return {key: capacity_of(index, key, tags=tags) for key in (map_keys(index) if keys is None else keys)}


# ── Demand ───────────────────────────────────────────────────────────────


@dataclass
class Demand:
    """The nominal that one key's items ask for, by who owns the entry."""

    vanilla: float = 0.0
    shipped: float = 0.0
    auto: float = 0.0

    @property
    def total(self) -> float:
        return self.vanilla + self.shipped + self.auto

    def add(self, kind: str, amount: float) -> None:
        setattr(self, kind, getattr(self, kind) + amount)


def owner_kind(owner: str, auto_files: frozenset[str] | set[str]) -> str:
    """`VANILLA`, `SHIPPED` or `AUTO` for a `TypeInfo.owner`.

    The mission's own ``db/types.xml``, `VANILLA_FILE_ID` and a foreign
    ``<ce>`` folder (a map's own files, such as Namalsk's) are vanilla. An
    Auto configure file (*auto_files*) is auto. Everything else is shipped:
    a mod's own files, a library file and the admin's own manual files.
    """
    if owner == MISSION:
        return VANILLA
    if owner.startswith("@user:"):
        file_id = owner[len("@user:"):]
        if file_id == VANILLA_FILE_ID:
            return VANILLA
        return AUTO if file_id in auto_files else SHIPPED
    if owner.startswith("@") or owner.startswith("custom/"):
        return SHIPPED
    return VANILLA


def demand(
    index: LootIndex, extra: list[TypeInfo] | tuple = (), auto_files: frozenset[str] | set[str] = frozenset(),
) -> dict[Key, Demand]:
    """``{key: Demand}``: the nominal per key of every item the CE places.

    *extra* is entries not yet in the mission (a preview's); one replaces the
    mission's entry of the same class, as the last definition would. Items the
    CE never places (`loot_map._never_placed`) ask for nothing.
    """
    tags = tag_mode(index)
    items = dict(index.types)
    for item in extra:
        items[item.name.lower()] = item
    out: dict[Key, Demand] = {}
    for item in items.values():
        if loot_map._never_placed(item) is not None:
            continue
        keys = item_keys(item, tags=tags)
        share = item.nominal / len(keys)
        kind = owner_kind(item.owner, auto_files)
        for key in keys:
            out.setdefault(key, Demand()).add(kind, share)
    return out


def entries_from_xml(xml_text: str, mission_dir: Path, owner: str) -> list[TypeInfo]:
    """The `TypeInfo` of every ``<type>`` in *xml_text*, owned by *owner*, as
    the CE would read them on *mission_dir*'s map.

    On a map without usage flags the merge fits only the ``custom/`` copy
    (`types_adapt.fit_types_copy`), so a preview is fitted here in memory, by
    the same test. Raises ``ET.ParseError`` on XML that does not parse.
    """
    from app.xml import types_adapt
    from app.xml.types_xml import entry_from_element
    from app.xml.xml_text import parse_xml_text

    root = parse_xml_text(xml_text).getroot()
    flags = types_adapt.map_flags(mission_dir)
    if flags is not None and flags.without_usage:
        types_adapt.fit_types_root(root, flags)
    usage_groups, value_groups = loot_map.user_groups(mission_dir)
    out = []
    for el in root.iter("type"):
        entry = entry_from_element(el)
        if entry.name.strip():
            out.append(loot_map.type_info(entry, owner, usage_groups, value_groups))
    return out


def auto_file_ids(manual_dir: Path) -> set[str]:
    """The manual files Auto configure wrote (`AUTO_NOTE_PREFIX`). An
    unreadable ``files.json`` reads as none."""
    from app.xml import xml_manual

    try:
        rows = xml_manual.load_files(manual_dir=manual_dir)
    except (OSError, ValueError):
        return set()
    return {
        str(row.get("id", "")) for row in rows
        if str(row.get("note", "")).startswith(AUTO_NOTE_PREFIX)
    }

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

from dataclasses import dataclass, field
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
    ``lootmax``, times the number of such buildings on the map. The count is
    `LootIndex.positions`' cells, so two buildings of one kind within 5 m
    (`building_map.CELL_METRES`) count once.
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
        """Add *amount* to the share of owner kind *kind* (vanilla, shipped or auto)."""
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


# ── Settings ─────────────────────────────────────────────────────────────

MODES = ("shared_budget", "per_mod", "vanilla_density")
PERCENTS = ("15", "25", "40")
SCOPES = ("mod_only", "raise_vanilla", "report_only")
QUESTIONS = ("automatic", "one_question", "sliders")
INSIGHTS = ("preview", "apply_and_notify", "ask_each_run")
AUTHOR_VALUES = ("keep_and_warn", "scale")

#: `one_question`'s answers and their weights (plans/96 decision 14, assumed).
RARITY_WEIGHTS = {"common": 1.0, "uncommon": 0.5, "rare": 0.2}


#: Each balance setting's `DayzConfig` field (settings_registry, "Mod loot balance").
SETTING_FIELDS = {
    "mode": "loot_balance_mode", "percent": "loot_budget_percent", "scope": "loot_balance_scope",
    "questions": "loot_questions", "insight": "loot_insight", "author_values": "loot_author_values",
}


def setting_fields() -> list[dict]:
    """The six settings as the Auto configure dialog's override pickers show
    them, from the settings registry: {key, label, help, choices,
    choice_help, choice_labels}."""
    from app.shared.settings_registry import _BY_KEY, choice_labels, web_description

    out = []
    for key, field_name in SETTING_FIELDS.items():
        s = _BY_KEY[field_name]
        out.append({
            "key": key, "label": s.label or field_name, "help": web_description(s),
            "choices": list(s.choices or ()), "choice_help": dict(s.choice_help or {}),
            "choice_labels": choice_labels(s),
        })
    return out


@dataclass(frozen=True)
class BalanceSettings:
    """Decisions 2 to 7 of plans/96 for one balance: the instance's values
    (`DayzConfig`'s ``loot_*`` fields), with a mod's override on top."""

    mode: str = "shared_budget"
    percent: int = 25
    scope: str = "mod_only"
    questions: str = "automatic"
    insight: str = "preview"
    author_values: str = "keep_and_warn"

    @classmethod
    def from_config(cls, config, override: dict | None = None) -> "BalanceSettings":
        """The instance's settings, each replaced by *override*'s value when
        that value is one of the setting's choices. An unknown value keeps the
        instance's, so a hand-edited overrides file cannot break a preview."""
        values = {
            key: getattr(config, field_name, str(getattr(cls, key)))
            for key, field_name in SETTING_FIELDS.items()
        }
        choices = {
            "mode": MODES, "percent": PERCENTS, "scope": SCOPES, "questions": QUESTIONS,
            "insight": INSIGHTS, "author_values": AUTHOR_VALUES,
        }
        for key, value in (override or {}).items():
            if key in choices and str(value) in choices[key]:
                values[key] = str(value)
        for key, allowed in choices.items():
            if str(values[key]) not in allowed:
                values[key] = str(getattr(cls, key))
        return cls(**{**values, "percent": int(values["percent"])})

    def to_dict(self) -> dict:
        """The JSON shape the web and the CLI read. `labels` holds the text
        the web shows for each value ("Shared budget", "25 %")."""
        from app.shared.settings_registry import _BY_KEY, choice_labels

        values = {
            "mode": self.mode, "percent": self.percent, "scope": self.scope,
            "questions": self.questions, "insight": self.insight,
            "author_values": self.author_values,
        }
        labels = {
            key: choice_labels(_BY_KEY[SETTING_FIELDS[key]]).get(str(value), str(value))
            for key, value in values.items()
        }
        return {**values, "labels": labels}


# ── Balancer ─────────────────────────────────────────────────────────────


@dataclass
class AutoFile:
    """One Auto configure file to balance: its ``<types>`` root, changed in
    place by `balance`.

    *authored* are the classes whose values came from the author's Workshop
    description (decision 7). *weight* is the mod's weight (`one_question`)
    and *category_weights* one per category (`sliders`); 1 when unset. *base*
    holds each class's values before any balance, ``{name: (nominal, min)}``,
    so a rebalance starts from them and never shrinks a file twice.
    *edited* marks a file the admin changed and then ticked: its changes say
    that the admin's value is replaced, not that it goes back.
    *settings* are this file's own (its mod's saved override on the
    instance's, `rebalance_all`), None for the balance's; *override* says
    that a saved override made them, so each change can say so.
    """

    file_id: str
    mod: str
    root: "ET.Element"
    authored: frozenset[str] = frozenset()
    weight: float = 1.0
    category_weights: dict[str, float] | None = None
    base: dict[str, tuple[int, int]] | None = None
    edited: bool = False
    settings: "BalanceSettings | None" = None
    override: bool = False


@dataclass
class Change:
    """One entry the balance changes, with why (decision 9)."""

    file_id: str
    mod: str
    name: str
    nominal: tuple[int, int]
    min: tuple[int, int]
    reason: str

    def to_dict(self) -> dict:
        """The JSON shape the web and the CLI read."""
        return {
            "file_id": self.file_id, "mod": self.mod, "name": self.name,
            "nominal_old": self.nominal[0], "nominal_new": self.nominal[1],
            "min_old": self.min[0], "min_new": self.min[1], "reason": self.reason,
        }


@dataclass
class KeyRow:
    """One key of the preview's table (Result for the admin 1)."""

    key: Key
    capacity: int
    vanilla: float
    shipped: float
    other_auto: float
    before: float
    after: float
    budget: float

    def to_dict(self) -> dict:
        """The JSON shape the web and the CLI read."""
        return {
            "key": list(self.key), "label": key_label(self.key), "capacity": self.capacity,
            "vanilla": round(self.vanilla), "shipped": round(self.shipped),
            "other_auto": round(self.other_auto), "before": round(self.before),
            "after": round(self.after), "budget": round(self.budget),
        }


@dataclass
class BalanceResult:
    """What a balance changes and why. Nothing is written by `balance`: the
    caller writes ``xml`` per file (and ``vanilla_xml``) unless ``scope`` is
    ``report_only``."""

    settings: BalanceSettings
    changes: list[Change]
    rows: list[KeyRow]
    xml: dict[str, str]
    #: The vanilla raise of `raise_vanilla`, for the manual file `VANILLA_FILE_ID`.
    vanilla_raise: list[Change]
    vanilla_xml: str
    #: Author values kept over the budget: {file_id, mod, name, key, nominal}.
    over_budget: list[dict]
    #: Keys where shipped XML alone uses the budget: {key, label, shipped, budget, mods}.
    shipped_over: list[dict]
    #: Auto files left alone because the admin edited them (rebalance only).
    edited: list[str]
    #: Files whose own scope is ``report_only``: their changes are suggestions.
    report_only: list[str] = field(default_factory=list)
    #: The mods whose saved override applied (rebalance only):
    #: {mod, file_ids, settings, rarity?, weights?}.
    overrides: list[dict] = field(default_factory=list)
    #: Keys over their files' own budget before scaling (`balance`).
    over: list[Key] = field(default_factory=list)

    @property
    def writes(self) -> bool:
        """Whether applying this result writes anything: a vanilla raise, or
        a change in a file that is not report only."""
        return bool(self.vanilla_raise) or any(c.file_id not in self.report_only for c in self.changes)

    def to_dict(self) -> dict:
        """The JSON shape the web and the CLI read."""
        return {
            "settings": self.settings.to_dict(),
            "changes": [c.to_dict() for c in self.changes],
            "rows": [r.to_dict() for r in self.rows],
            "vanilla_raise": [c.to_dict() for c in self.vanilla_raise],
            "over_budget": self.over_budget,
            "shipped_over": self.shipped_over,
            "edited": self.edited,
            "report_only": self.report_only,
            "overrides": self.overrides,
            "writes": self.writes,
            "overlap_note": OVERLAP_NOTE,
        }


#: What every surface says about the numbers (module docstring).
OVERLAP_NOTE = (
    "Loot points are counted per usage and category. A container that takes "
    "several categories counts in each, so the rows overlap. Value tiers are "
    "not checked, so each capacity is an upper bound."
)


def _int_child(el, tag: str) -> int:
    """A whole-number child value of *el*, 0 when it is missing or not a number."""
    try:
        return int((el.findtext(tag) or "0").strip())
    except ValueError:
        return 0


def _set_child(el, tag: str, value: int) -> None:
    """Set child *tag* of *el* to *value*, adding the child when it is missing."""
    import xml.etree.ElementTree as ET

    child = el.find(tag)
    if child is None:
        child = ET.SubElement(el, tag)
    child.text = str(value)


def _scaled(nominal: int, min_: int, factor: float) -> tuple[int, int]:
    """*nominal* and *min* times *factor*: an item that spawned keeps nominal
    1 at least, and min stays at most nominal."""
    if nominal <= 0:
        return nominal, min_
    new_nominal = max(1, int(nominal * factor))
    new_min = max(1 if min_ > 0 else 0, round(min_ * factor))
    return new_nominal, min(new_min, new_nominal)


def _render(root) -> str:
    """A ``<types>`` root as the XML text a manual file holds."""
    import copy
    import xml.etree.ElementTree as ET

    out = copy.deepcopy(root)
    ET.indent(out, space="\t")
    return '<?xml version="1.0" encoding="UTF-8" standalone="yes" ?>\n' + ET.tostring(out, encoding="unicode") + "\n"


def _shipped_owners(index: LootIndex, key: Key, auto_files) -> list[str]:
    """The labels of the shipped owners whose items ask for points in *key*."""
    tags = tag_mode(index)
    owners = {
        item.owner for item in index.types.values()
        if loot_map._never_placed(item) is None
        and owner_kind(item.owner, auto_files) == SHIPPED
        and key in item_keys(item, tags=tags)
    }
    return sorted(loot_map.label_of(o) for o in owners)


def balance(
    files: list[AutoFile],
    index: LootIndex,
    settings: BalanceSettings,
    *,
    mission_dir: Path,
    auto_files: set[str] | frozenset[str] = frozenset(),
    every_key: bool = False,
) -> BalanceResult:
    """Scale the nominal and min of *files*' entries so that the mode's cap
    holds per key (plans/96 step 2), and say why for each change.

    ``over`` lists the keys where this balance acts on *files* as they
    start: a ``per_mod`` file over its own share, a shared pool file it
    scales, or a ``raise_vanilla`` raise. *every_key* adds, under the
    balance's ``shared_budget``, every other key of the map where the mods
    already pass the budget (the Doctor's measure, `doctor_summary`).

    *auto_files* names every Auto configure file in the mission; the ones not
    in *files* keep their values and take their share of the room first.
    Each file's root is changed in place and rendered into ``xml``.
    """
    import xml.etree.ElementTree as ET

    tags = tag_mode(index)
    ids = {f.file_id for f in files}
    all_auto = set(auto_files) | ids

    # Each file's entries as the CE reads them, starting from their base values.
    per_file: list[tuple[AutoFile, list[tuple[ET.Element, TypeInfo, int, int]]]] = []
    extra: list[TypeInfo] = []
    # What each entry holds now, before the base is put back: a change is
    # reported against it, so a file already at its balanced values shows none.
    current: dict[int, tuple[int, int]] = {}
    for f in files:
        elements = {el.get("name", "").lower(): el for el in f.root.iter("type")}
        for el in elements.values():
            current[id(el)] = (_int_child(el, "nominal"), _int_child(el, "min"))
        for name, (nom, mn) in (f.base or {}).items():
            el = elements.get(name.lower())
            if el is not None:
                _set_child(el, "nominal", nom)
                _set_child(el, "min", mn)
        infos = entries_from_xml(ET.tostring(f.root, encoding="unicode"), mission_dir, f"@user:{f.file_id}")
        rows = []
        for info in infos:
            el = elements.get(info.name.lower())
            if el is None:
                continue
            rows.append((el, info, _int_child(el, "nominal"), _int_child(el, "min")))
            extra.append(info)
        per_file.append((f, rows))

    need = demand(index, extra, all_auto)
    # Each file's own settings: its mod's override on the instance's
    # (`rebalance_all`), or the balance's.
    own_settings = {f.file_id: f.settings or settings for f, _ in per_file}
    own_share = {fid: s.percent / 100.0 for fid, s in own_settings.items()}
    # This balance's own files, per key: wanted nominal and weight, split
    # into author values (kept under keep_and_warn) and the rest.
    keys: set[Key] = set()
    on_key: dict[Key, set[str]] = {}
    want: dict[tuple[str, Key], float] = {}
    weight: dict[tuple[str, Key], float] = {}
    fixed: dict[Key, float] = {}
    for f, rows in per_file:
        keep_authored = own_settings[f.file_id].author_values == "keep_and_warn"
        for el, info, nom, _ in rows:
            if loot_map._never_placed(info) is not None:
                continue
            item_k = item_keys(info, tags=tags)
            for key in item_k:
                keys.add(key)
                on_key.setdefault(key, set()).add(f.file_id)
                share = nom / len(item_k)
                if keep_authored and info.name in f.authored:
                    fixed[key] = fixed.get(key, 0.0) + share
                    continue
                want[(f.file_id, key)] = want.get((f.file_id, key), 0.0) + share
                w = f.weight * (f.category_weights or {}).get(info.category, 1.0)
                weight[(f.file_id, key)] = weight.get((f.file_id, key), 0.0) + w / len(item_k)

    cap = {key: capacity_of(index, key, tags=tags) for key in keys}
    share = settings.percent / 100.0
    factor: dict[tuple[str, Key], float] = {}
    shipped_over: list[dict] = []
    raise_keys: dict[Key, float] = {}
    raise_share: dict[Key, float] = {}
    over: set[Key] = set()
    for key in sorted(keys):
        d = need.get(key, Demand())
        own = sum(v for (fid, k), v in want.items() if k == key) + fixed.get(key, 0.0)
        other_auto = d.auto - own
        members = sorted(on_key.get(key, ()))
        # per_mod: each file gets its own share of the key.
        for fid in members:
            wanted = want.get((fid, key), 0.0)
            if own_settings[fid].mode != "per_mod":
                continue
            if wanted > 0:
                factor[(fid, key)] = min(1.0, own_share[fid] * cap[key] / wanted)
            if cap[key] and wanted > own_share[fid] * cap[key] + 0.5:
                over.add(key)
        # shared_budget: the files in that mode share one pool. The files of
        # this balance in another mode take their room first, at what they
        # ask for after their own scaling.
        pool = [fid for fid in members if own_settings[fid].mode == "shared_budget"]
        if not pool:
            continue
        outside = sum(
            want.get((fid, key), 0.0) * factor.get((fid, key), 1.0)
            for fid in members if fid not in pool
        )
        taken = d.shipped + max(other_auto, 0.0) + fixed.get(key, 0.0) + outside
        # Each pool file measures the room against its own budget, so a file
        # whose override has a larger share gets a larger part.
        room = {fid: own_share[fid] * cap[key] - taken for fid in pool}
        # The pool's limit: the largest budget among its files.
        budget = max(own_share[fid] for fid in pool) * cap[key]
        if d.shipped >= budget and d.shipped > 0:
            shipped_over.append({
                "key": list(key), "label": key_label(key), "shipped": round(d.shipped),
                "budget": round(budget), "mods": _shipped_owners(index, key, all_auto),
            })
        wanting = [fid for fid in pool if want.get((fid, key), 0.0) > 0]
        total_want = sum(want[(fid, key)] for fid in wanting)
        if all(total_want <= max(room[fid], 0.0) for fid in wanting):
            continue
        # raise_vanilla files keep their values and raise vanilla instead;
        # the others share what is left after them.
        kept = [fid for fid in wanting if own_settings[fid].scope == "raise_vanilla"]
        if kept:
            raise_keys[key] = sum(want[(fid, key)] for fid in kept)
            raise_share[key] = min(own_share[fid] for fid in kept)
            over.add(key)
        kept_want = raise_keys.get(key, 0.0)
        scaled = [fid for fid in wanting if fid not in kept]
        total_weight = sum(weight.get((fid, key), 0.0) for fid in scaled) or 1.0
        for fid in scaled:
            alloc = max(room[fid] - kept_want, 0.0) * weight.get((fid, key), 0.0) / total_weight
            factor[(fid, key)] = min(1.0, alloc / want[(fid, key)])
            # ``over`` is exactly where this scales a file (beyond rounding),
            # so the Doctor and a rebalance never disagree.
            if want[(fid, key)] > alloc + 0.5:
                over.add(key)

    changes: list[Change] = []
    over_budget: list[dict] = []
    after: dict[Key, float] = {}
    # What the files hold now, per key: the table's Before, so an edited file
    # shows the admin's values and not Zedstead's base.
    now: dict[Key, float] = {}
    for f, rows in per_file:
        s_f = own_settings[f.file_id]
        keep_authored = s_f.author_values == "keep_and_warn"
        for el, info, nom, mn in rows:
            item_k = item_keys(info, tags=tags)
            if loot_map._never_placed(info) is None:
                now_nom = current.get(id(el), (nom, mn))[0]
                for key in item_k:
                    now[key] = now.get(key, 0.0) + now_nom / len(item_k)
            f_item = min((factor.get((f.file_id, k), 1.0) for k in item_k), default=1.0)
            authored = info.name in f.authored
            if authored and keep_authored:
                if _authored_over(item_k, fixed, cap, own_share[f.file_id], need):
                    over_budget.append({
                        "file_id": f.file_id, "mod": f.mod, "name": info.name,
                        "key": key_label(item_k[0]), "nominal": nom,
                    })
                f_item = 1.0
            new_nom, new_min = _scaled(nom, mn, f_item) if f_item < 1.0 else (nom, mn)
            _set_child(el, "nominal", new_nom)
            _set_child(el, "min", new_min)
            for key in item_k:
                after[key] = after.get(key, 0.0) + (new_nom / len(item_k) if loot_map._never_placed(info) is None else 0)
            old_nom, old_min = current.get(id(el), (nom, mn))
            if (new_nom, new_min) != (old_nom, old_min):
                reason = (
                    f"{s_f.mode.replace('_', ' ')} {s_f.percent} % of "
                    f"{', '.join(key_label(k) for k in item_k)}"
                )
                if f.override:
                    reason += " (this mod's override)"
                if authored:
                    reason += " (author's value scaled)"
                if f.edited:
                    reason = (
                        "your edit is replaced by Zedstead's value"
                        if (new_nom, new_min) == (nom, mn)
                        else f"your edit is replaced by Zedstead's value, scaled to the {reason}"
                    )
                elif (new_nom, new_min) == (nom, mn):
                    reason = "back to the value before the balance: the budget has room again"
                changes.append(Change(f.file_id, f.mod, info.name, (old_nom, new_nom), (old_min, new_min), reason))

    if every_key and settings.mode == "shared_budget":
        # A key no file of this balance uses: the instance's budget.
        rest = {k for k, d in need.items() if k not in keys and d.shipped + d.auto > 0}
        for key, key_cap in capacity(index, rest).items():
            if key_cap and need[key].shipped + need[key].auto > share * key_cap + 0.5:
                over.add(key)

    vanilla_raise, vanilla_xml = _vanilla_raise(index, mission_dir, raise_keys, need, raise_share, all_auto)

    rows_out = []
    for key in sorted(keys):
        d = need.get(key, Demand())
        own_before = sum(v for (fid, k), v in want.items() if k == key) + fixed.get(key, 0.0)
        rows_out.append(KeyRow(
            key=key, capacity=cap[key], vanilla=d.vanilla, shipped=d.shipped,
            other_auto=max(d.auto - own_before, 0.0), before=now.get(key, 0.0),
            after=after.get(key, 0.0), budget=share * cap[key],
        ))

    return BalanceResult(
        settings=settings, changes=changes, rows=rows_out,
        xml={f.file_id: _render(f.root) for f, _ in per_file},
        vanilla_raise=vanilla_raise, vanilla_xml=vanilla_xml,
        over_budget=over_budget, shipped_over=shipped_over, edited=[],
        report_only=sorted(fid for fid, s in own_settings.items() if s.scope == "report_only"),
        over=sorted(over),
    )


def impact(index: LootIndex, infos: list[TypeInfo], *, settings: BalanceSettings,
           auto_files=frozenset()) -> list[dict]:
    """Per key that *infos* use: the loot points, what the setup asks for, and
    what *infos* add, as shipped XML that is shown and never scaled (a library
    file, decision 11). ``over`` says whether the mods then pass the budget."""
    tags = tag_mode(index)
    need = demand(index, [], auto_files)
    this: dict[Key, float] = {}
    for info in infos:
        if loot_map._never_placed(info) is not None:
            continue
        keys = item_keys(info, tags=tags)
        for key in keys:
            this[key] = this.get(key, 0.0) + info.nominal / len(keys)
    rows = []
    for key in sorted(this):
        d = need.get(key, Demand())
        cap = capacity_of(index, key, tags=tags)
        budget = settings.percent / 100.0 * cap
        row = KeyRow(key, cap, d.vanilla, d.shipped, d.auto, this[key], this[key], budget).to_dict()
        row["over"] = d.shipped + d.auto + this[key] > budget
        rows.append(row)
    return rows


def _authored_over(key_list, fixed, cap, share, need) -> bool:
    """Whether the author values and shipped XML in any of *key_list* go over
    the budget."""
    for key in key_list:
        d = need.get(key, Demand())
        if fixed.get(key, 0.0) + d.shipped > share * cap.get(key, 0):
            return True
    return False


def _vanilla_raise(index, mission_dir, raise_keys, need, shares, auto_files) -> tuple[list[Change], str]:
    """`raise_vanilla`: the mod keeps its values, and the vanilla items of each
    key in *raise_keys* are raised so that the mods' nominal is the budget's
    share (*shares*, per key) of the key's nominal again (plans/96 decision 17, assumed). Returns
    the changes and the XML of the manual file `VANILLA_FILE_ID`, "" for none.
    The admin's ``db/types.xml`` is never written."""
    import copy
    import xml.etree.ElementTree as ET

    if not raise_keys:
        return [], ""
    tags = tag_mode(index)
    factors: dict[Key, float] = {}
    for key, own in raise_keys.items():
        d = need.get(key, Demand())
        mods = d.shipped + d.auto
        share = shares.get(key, 0.0)
        target_vanilla = mods / share - mods if share > 0 else d.vanilla
        if d.vanilla > 0 and target_vanilla > d.vanilla:
            factors[key] = target_vanilla / d.vanilla
    from app.xml.types_xml import parse_types_file

    elements: dict[str, ET.Element] = {}
    try:
        for entry in parse_types_file(mission_dir / "db" / "types.xml").entries:
            elements.setdefault(entry.name.lower(), entry.element)
    except (OSError, ET.ParseError, ValueError):
        return [], ""
    changes: list[Change] = []
    out = ET.Element("types")
    for name, item in sorted(index.types.items()):
        if owner_kind(item.owner, auto_files) != VANILLA or loot_map._never_placed(item) is not None:
            continue
        f = max((factors.get(k, 1.0) for k in item_keys(item, tags=tags)), default=1.0)
        el = elements.get(name)
        if f <= 1.0 or el is None:
            continue
        el = copy.deepcopy(el)
        nom, mn = _int_child(el, "nominal"), _int_child(el, "min")
        new_nom, new_min = max(nom, round(nom * f)), max(mn, round(mn * f))
        if new_nom == nom:
            continue
        _set_child(el, "nominal", new_nom)
        _set_child(el, "min", min(new_min, new_nom))
        out.append(el)
        changes.append(Change(
            VANILLA_FILE_ID, "", item.name, (nom, new_nom), (mn, min(new_min, new_nom)),
            "raise vanilla: keeps the vanilla share of "
            + ", ".join(key_label(k) for k in item_keys(item, tags=tags) if k in factors),
        ))
    return changes, (_render(out) if changes else "")


# ── Rebalance every auto file ────────────────────────────────────────────
#
# Each Auto configure file keeps, in `BASE_FILE` beside files.json, the values
# it had before any balance and the classes whose values are the author's. A
# rebalance starts from those, so a file is never shrunk twice, and a mod
# removed later gives its room back. The row in files.json carries the sha256
# of what Zedstead last wrote (`written_sha256`): content with another hash
# was edited by the admin and is left alone unless the admin ticks it
# (decision 10).

BASE_FILE = "loot-base.json"


def content_hash(text: str) -> str:
    """The sha256 Zedstead stores for a file it wrote."""
    import hashlib

    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def load_base(*, manual_dir: Path) -> dict[str, dict]:
    """``{file_id: {"entries": {name: [nominal, min]}, "authored": [name]}}``.
    Missing or unreadable reads as empty: the files' current values are then
    the base."""
    from app.shared.json_utils import load_json

    path = manual_dir / BASE_FILE
    try:
        data = load_json(path) if path.exists() else {}
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def save_base(file_id: str, root, authored, *, manual_dir: Path) -> None:
    """Record *root*'s current values as *file_id*'s base, before a balance
    changes them. Written through `atomic_write_text`."""
    import json

    from app.shared.json_utils import atomic_write_text

    data = load_base(manual_dir=manual_dir)
    data[file_id] = {
        "entries": {
            el.get("name", ""): [_int_child(el, "nominal"), _int_child(el, "min")]
            for el in root.iter("type") if el.get("name")
        },
        "authored": sorted(authored),
    }
    manual_dir.mkdir(parents=True, exist_ok=True)
    atomic_write_text(manual_dir / BASE_FILE, json.dumps(data, indent=2, sort_keys=True))


def drop_base(file_id: str, *, manual_dir: Path) -> None:
    """Forget *file_id*'s base (its file was deleted)."""
    import json

    from app.shared.json_utils import atomic_write_text

    data = load_base(manual_dir=manual_dir)
    if data.pop(file_id, None) is not None:
        atomic_write_text(manual_dir / BASE_FILE, json.dumps(data, indent=2, sort_keys=True))


def is_edited(row: dict, text: str) -> bool:
    """Whether the admin changed a file after Zedstead wrote it. A file with
    no recorded hash (written before plans/96) counts as edited, the safe side."""
    written = str(row.get("written_sha256", ""))
    return not written or content_hash(text) != written


def rebalance_all(config, *, ticked=(), settings: BalanceSettings | None = None,
                  as_stored: bool = False) -> BalanceResult:
    """`balance` over every Auto configure file of *config*'s instance at once
    (decision 10). A file the admin edited is listed in ``edited`` and keeps
    its values, unless its id is in *ticked*. Writes nothing.

    Each file is balanced with its mod's saved override on the instance's
    settings, as that mod's own Auto configure preview is (plans/96 decision
    19), with the override's ``rarity`` or ``weights`` as the answers. The
    mods it applied to are listed in ``overrides``. An unreadable overrides
    file reads as none.

    *as_stored* measures what the mission asks for now instead: every
    readable auto file as stored, edited ones included, from its current
    values (no base), with every key of the map in ``over``. The Doctor's
    Mod loot row reads that (`doctor_summary`).

    Raises `ValueError` when there is no mission or its loot files are
    unusable.
    """
    import xml.etree.ElementTree as ET

    from app.xml import xml_manual
    from app.xml.xml_text import parse_xml_text
    from app.xml.xml_utils import get_mission_dir

    mission_dir = get_mission_dir(config)
    if mission_dir is None:
        raise ValueError("Could not determine the current mission from serverDZ.cfg.")
    index = loot_map.index_for(mission_dir)
    if index.problem:
        raise ValueError(f"The map's loot files cannot be used: {index.problem}.")
    manual_dir = config.paths.custom_xml_dir
    auto_ids = auto_file_ids(manual_dir)
    base = load_base(manual_dir=manual_dir)
    settings = settings or BalanceSettings.from_config(config)
    overrides = load_overrides(manual_dir=manual_dir)
    workshop_ids = _workshop_ids(config) if overrides else {}
    applied: dict[str, dict] = {}
    files: list[AutoFile] = []
    edited: list[str] = []
    for row in xml_manual.load_files(manual_dir=manual_dir):
        file_id = str(row.get("id", ""))
        if file_id not in auto_ids:
            continue
        path = xml_manual.file_content_path(file_id, manual_dir=manual_dir)
        try:
            text = path.read_text(encoding="utf-8")
            root = parse_xml_text(text).getroot()
        except (OSError, UnicodeDecodeError, ET.ParseError):
            edited.append(file_id)
            continue
        if not as_stored and is_edited(row, text) and file_id not in ticked:
            edited.append(file_id)
            continue
        record = base.get(file_id) or {}
        entries = record.get("entries") if isinstance(record.get("entries"), dict) else {}
        mod = str(row.get("mod", ""))
        override = _override_in(overrides, *_mod_and_id(mod, workshop_ids))
        own, weight, category_weights = _file_settings(config, override)
        if override:
            entry = applied.setdefault(mod, {"mod": mod, "file_ids": [], "settings": own.to_dict(),
                                             **_answers_of(override, own)})
            entry["file_ids"].append(file_id)
        files.append(AutoFile(
            file_id=file_id, mod=mod, root=root,
            authored=frozenset(record.get("authored") or ()),
            weight=weight, category_weights=category_weights,
            base=None if as_stored else {k: (int(v[0]), int(v[1])) for k, v in entries.items()
                                         if isinstance(v, list) and len(v) == 2},
            edited=not as_stored and file_id in ticked and is_edited(row, text),
            settings=own if override else None, override=bool(override),
        ))
    result = balance(files, index, settings, mission_dir=mission_dir, auto_files=auto_ids, every_key=as_stored)
    result.edited = edited
    result.overrides = [applied[m] for m in sorted(applied)]
    return result


def _workshop_ids(config) -> dict[str, str]:
    """``{mod dir name: Workshop ID}`` of the mod list, {} when it cannot be read."""
    from app.modmgr import modlist

    try:
        return modlist.workshop_ids(config)
    except (modlist.ModListError, OSError, ValueError):  # an override then matches by name only
        return {}


def _mod_and_id(mod: str, workshop_ids: dict[str, str]) -> tuple[str, str]:
    """``(dir name, Workshop ID)`` for a files.json ``mod`` value, which is
    either of the two (`xml_manual.mod_matches`)."""
    mod = mod.strip()
    if mod.isdigit():
        return next((name for name, wid in workshop_ids.items() if wid == mod), ""), mod
    return mod, workshop_ids.get(mod, "")


def _override_in(overrides: dict[str, dict], mod: str, workshop_id: str = "") -> dict:
    """*mod*'s entry of *overrides*, matched as `override_for` matches it, or {}."""
    from app.xml.xml_manual import mod_matches

    for key, values in overrides.items():
        if mod_matches(key, mod) or (workshop_id and key.strip() == workshop_id):
            return dict(values)
    return {}


def _file_settings(config, override: dict) -> tuple[BalanceSettings, float, dict[str, float] | None]:
    """A file's settings, weight and category weights from its mod's
    *override* on the instance's, as the mod's Auto configure preview takes
    them: the saved ``rarity`` under ``one_question``, the saved ``weights``
    under ``sliders``. No saved answer leaves the weight at 1."""
    own = BalanceSettings.from_config(config, override)
    weight, category_weights = 1.0, None
    if own.questions == "one_question" and override.get("rarity") in RARITY_WEIGHTS:
        weight = RARITY_WEIGHTS[override["rarity"]]
    elif own.questions == "sliders" and isinstance(override.get("weights"), dict):
        try:
            category_weights = _clean_weights(override["weights"])
        except OverridesError:
            category_weights = None
    return own, weight, category_weights


def _answers_of(override: dict, own: BalanceSettings) -> dict:
    """The saved answers a rebalance used, for the surfaces to show."""
    if own.questions == "one_question" and override.get("rarity") in RARITY_WEIGHTS:
        return {"rarity": override["rarity"]}
    if own.questions == "sliders" and isinstance(override.get("weights"), dict):
        return {"weights": dict(override["weights"])}
    return {}


# ── Per-mod overrides ────────────────────────────────────────────────────
#
# `OVERRIDES_FILE` beside files.json: ``{mod value: {setting: value}}``, the
# mod value spelled as files.json spells it (a dir name or a Workshop ID,
# `xml_manual.mod_matches`, `resolve_mod_value`). A setting key is a
# `BalanceSettings` field. The file is the admin's to edit too, so a reader
# takes an unreadable one as empty and a writer refuses (`OverridesError`).

OVERRIDES_FILE = "loot-overrides.json"
_OVERRIDE_CHOICES = {
    "mode": MODES, "percent": PERCENTS, "scope": SCOPES, "questions": QUESTIONS,
    "insight": INSIGHTS, "author_values": AUTHOR_VALUES,
}
#: Override values that are not one of a setting's choices: the answers.
_OVERRIDE_FREE = {"rarity": tuple(RARITY_WEIGHTS), "weights": None}


class OverridesError(ValueError):
    """The overrides file cannot be changed; the message says why (a 400)."""


def _read_overrides(manual_dir: Path) -> tuple[dict, str]:
    """``(overrides, problem)``: problem is "" or why the file is unreadable."""
    from app.shared.json_utils import load_json

    path = manual_dir / OVERRIDES_FILE
    if not path.exists():
        return {}, ""
    try:
        data = load_json(path)
    except (OSError, ValueError) as e:
        return {}, f"{OVERRIDES_FILE} cannot be read ({e})"
    if not isinstance(data, dict):
        return {}, f"{OVERRIDES_FILE} is not a JSON object"
    return {str(k): v for k, v in data.items() if isinstance(v, dict)}, ""


def load_overrides(*, manual_dir: Path) -> dict[str, dict]:
    """Every mod's override; an unreadable file reads as none."""
    return _read_overrides(manual_dir)[0]


def override_for(mod_name: str, workshop_id: str = "", *, manual_dir: Path) -> dict:
    """The override stored for *mod_name* (by dir name or *workshop_id*), or {}."""
    return _override_in(load_overrides(manual_dir=manual_dir), mod_name, workshop_id)


#: The answers an override may hold beside the six settings.
ANSWER_KEYS = ("rarity", "weights")


def with_answers(values: dict | None, answers: dict | None) -> dict:
    """*values* (an override's settings) with *answers*' ``rarity`` and
    ``weights`` on top, as Save as this mod's override and ``--save-override``
    store them. A saved answer stays when the questions setting changes, and
    counts only under its own setting (`_file_settings`, the preview)."""
    out = dict(values or {})
    for key in ANSWER_KEYS:
        value = (answers or {}).get(key)
        if value not in (None, "", {}):
            out[key] = value
    return out


def _clean_weights(value) -> dict[str, float]:
    """The ``sliders`` weights as ``{category: weight}``, each from 0 to 5. Raises `OverridesError` on anything else."""
    if not isinstance(value, dict):
        raise OverridesError("weights must map a category to a number.")
    out = {}
    for category, weight in value.items():
        try:
            number = float(weight)
        except (TypeError, ValueError):
            raise OverridesError(f"The weight of {category!r} is not a number.") from None
        if not 0 <= number <= 5:
            raise OverridesError(f"The weight of {category!r} must be from 0 to 5.")
        out[str(category)] = number
    return out


def set_override(mod_value: str, values: dict | None, *, manual_dir: Path) -> dict:
    """Store *values* as *mod_value*'s override, or remove it when *values* is
    empty. Returns the stored override. Raises `OverridesError` for an unknown
    setting or value, and when the file is there and unreadable."""
    import json

    from app.shared.json_utils import atomic_write_text

    mod_value = (mod_value or "").strip()
    if not mod_value:
        raise OverridesError("Name the mod the override is for.")
    data, problem = _read_overrides(manual_dir)
    if problem:
        raise OverridesError(f"{problem}, so nothing is saved: saving would replace it.")
    clean: dict = {}
    for key, value in (values or {}).items():
        if key in _OVERRIDE_CHOICES:
            if str(value) not in _OVERRIDE_CHOICES[key]:
                raise OverridesError(f"{key} must be one of {', '.join(_OVERRIDE_CHOICES[key])}.")
            clean[key] = str(value)
        elif key == "rarity":
            if value not in _OVERRIDE_FREE["rarity"]:
                raise OverridesError(f"rarity must be one of {', '.join(RARITY_WEIGHTS)}.")
            clean[key] = value
        elif key == "weights":
            clean[key] = _clean_weights(value)
        else:
            raise OverridesError(f"Unknown override: {key}.")
    stale = [k for k in data if k.strip().lstrip("@").lower() == mod_value.lstrip("@").lower()]
    for k in stale:
        data.pop(k)
    if clean:
        data[mod_value] = clean
    manual_dir.mkdir(parents=True, exist_ok=True)
    atomic_write_text(manual_dir / OVERRIDES_FILE, json.dumps(data, indent=2, sort_keys=True))
    return clean


def clear_override(mod_name: str, workshop_id: str = "", *, manual_dir: Path) -> bool:
    """Reset to Settings: remove *mod_name*'s whole entry (by dir name or
    *workshop_id*, as `override_for` matches), settings and saved answers.
    Returns whether there was one. Raises `OverridesError` when the file is
    there and unreadable, since writing it back would replace it."""
    import json

    from app.shared.json_utils import atomic_write_text
    from app.xml.xml_manual import mod_matches

    data, problem = _read_overrides(manual_dir)
    if problem:
        raise OverridesError(f"{problem}, so nothing is removed: removing would replace it.")
    keys = [k for k in data if mod_matches(k, mod_name) or (workshop_id and k.strip() == workshop_id)]
    if not keys:
        return False
    for k in keys:
        data.pop(k)
    atomic_write_text(manual_dir / OVERRIDES_FILE, json.dumps(data, indent=2, sort_keys=True))
    return True


# ── Writing a balance, its undo, and the offer after a mod change ────────
#
# Every write names what changed and why (decision 9): the `BalanceResult`
# that caused it is returned, and the files' earlier content is kept in
# `UNDO_FILE` for the Undo button of `apply_and_notify`. Earlier versions are
# also in Versions, since `xml_manual` snapshots each write.

UNDO_FILE = "loot-undo.json"
_VANILLA_NOTE = "Zedstead's loot balance: vanilla items raised (plans/96)"


def _mission_name(config) -> str:
    """The mission folder name a manual file is applied to, from serverDZ.cfg."""
    from app.modmgr.mods import get_current_mission

    mission = get_current_mission(config.server_cfg_path)
    if not mission:
        raise ValueError("Could not determine the current mission from serverDZ.cfg.")
    return mission


def write_auto_file(config, file_id: str, xml: str, *, mission: str, written_sha256: str | None = None) -> bool:
    """Rewrite an existing Auto configure file with *xml*, record the hash
    Zedstead wrote, and put it into the mission. Returns whether it applied.

    *written_sha256* replaces the recorded hash: an undo puts back the hash
    the file had, so an edit of the admin's it restores still counts as
    edited (decision 10)."""
    from app.xml import xml_manual

    manual_dir = config.paths.custom_xml_dir
    written = content_hash(xml) if written_sha256 is None else written_sha256
    xml_manual.update_file(file_id, manual_dir=manual_dir, content=xml, written_sha256=written)
    return xml_manual.apply_manual_file(config.server_dir_path, mission, file_id, manual_dir=manual_dir)


def write_vanilla_file(config, xml: str, *, mission: str) -> bool:
    """Create or rewrite the manual file `VANILLA_FILE_ID` (no mod) with *xml*
    and put it into the mission."""
    from app.xml import xml_manual

    manual_dir = config.paths.custom_xml_dir
    if xml_manual.get_file(VANILLA_FILE_ID, manual_dir=manual_dir) is None:
        xml_manual.create_file(VANILLA_FILE_ID, "types", xml, manual_dir=manual_dir, note=_VANILLA_NOTE)
    else:
        xml_manual.update_file(VANILLA_FILE_ID, manual_dir=manual_dir, content=xml)
    return xml_manual.apply_manual_file(config.server_dir_path, mission, VANILLA_FILE_ID, manual_dir=manual_dir)


def _current_content(file_id: str, manual_dir: Path) -> str | None:
    """A manual file's content, or None when there is no such file."""
    from app.xml import xml_manual

    if xml_manual.get_file(file_id, manual_dir=manual_dir) is None:
        return None
    try:
        return xml_manual.file_content_path(file_id, manual_dir=manual_dir).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def record_undo(manual_dir: Path, before: dict[str, str | None], summary: str) -> None:
    """Keep *before* (``{file_id: earlier content, or None for a new file}``)
    as the one undo `undo_last` restores, with each file's recorded
    ``written_sha256`` (``hashes``), which the undo puts back as well."""
    import json
    import time

    from app.shared.json_utils import atomic_write_text
    from app.xml import xml_manual

    hashes = {}
    for file_id, content in before.items():
        row = xml_manual.get_file(file_id, manual_dir=manual_dir) if content is not None else None
        if row is not None:
            hashes[file_id] = str(row.get("written_sha256", ""))
    manual_dir.mkdir(parents=True, exist_ok=True)
    atomic_write_text(
        manual_dir / UNDO_FILE,
        json.dumps({"at": int(time.time()), "summary": summary, "files": before, "hashes": hashes}, indent=2),
    )


def last_undo(*, manual_dir: Path) -> dict | None:
    """The undo `record_undo` kept, or None. None too when every file it
    names is gone (the admin deleted the auto file): `undo_last` would then
    change nothing, so the card offers no Undo (R89)."""
    from app.shared.json_utils import load_json
    from app.xml import xml_manual

    path = manual_dir / UNDO_FILE
    try:
        data = load_json(path) if path.exists() else None
    except (OSError, ValueError):
        return None
    if not (isinstance(data, dict) and isinstance(data.get("files"), dict)):
        return None
    if not any(xml_manual.get_file(fid, manual_dir=manual_dir) is not None for fid in data["files"]):
        return None
    return data


def undo_last(config) -> list[str]:
    """Put back what the last balance write replaced: delete a file it
    created, restore the earlier content of one it changed. Returns the file
    ids it changed. Raises `ValueError` when there is nothing to undo."""
    from app.xml import xml_manual

    manual_dir = config.paths.custom_xml_dir
    undo = last_undo(manual_dir=manual_dir)
    if not undo:
        raise ValueError("There is no loot balance to undo.")
    mission = _mission_name(config)
    done = []
    for file_id, content in undo["files"].items():
        if content is None:
            if xml_manual.delete_file(file_id, manual_dir=manual_dir,
                                      server_dir=config.server_dir_path, mission=mission):
                drop_base(file_id, manual_dir=manual_dir)
                done.append(file_id)
        elif xml_manual.get_file(file_id, manual_dir=manual_dir) is not None:
            if file_id == VANILLA_FILE_ID:
                write_vanilla_file(config, content, mission=mission)
            else:
                hashes = undo.get("hashes") if isinstance(undo.get("hashes"), dict) else {}
                write_auto_file(config, file_id, content, mission=mission,
                                written_sha256=hashes.get(file_id))
            done.append(file_id)
    (manual_dir / UNDO_FILE).unlink(missing_ok=True)
    return done


def apply_rebalance(config, result: BalanceResult) -> dict:
    """Write *result*: each changed auto file and the vanilla raise, each put
    into the mission, with an undo recorded. A file whose scope is
    ``report_only`` is never written, and a result without changes writes
    nothing. Returns
    ``{written: [file_id], result: result.to_dict()}``."""
    if not result.writes:
        return {"written": [], "result": result.to_dict()}
    manual_dir = config.paths.custom_xml_dir
    mission = _mission_name(config)
    changed = sorted({c.file_id for c in result.changes if c.file_id not in result.report_only})
    targets = list(changed) + ([VANILLA_FILE_ID] if result.vanilla_xml else [])
    record_undo(
        manual_dir, {fid: _current_content(fid, manual_dir) for fid in targets},
        f"{sum(c.file_id in changed for c in result.changes) + len(result.vanilla_raise)} entries rebalanced",
    )
    for file_id in changed:
        write_auto_file(config, file_id, result.xml[file_id], mission=mission)
    if result.vanilla_xml:
        write_vanilla_file(config, result.vanilla_xml, mission=mission)
    return {"written": targets, "result": result.to_dict()}


def offer_line(result: BalanceResult) -> str:
    """The one log sentence for a pending rebalance."""
    files = len({c.file_id for c in result.changes})
    entries = len(result.changes) + len(result.vanilla_raise)
    return (
        f"Loot balance: the mods changed, so {entries} entr{'y' if entries == 1 else 'ies'} in "
        f"{files or 1} Auto configure file{'s' if files != 1 else ''} would be rescaled. "
        "Review it on the Mods page (Loot balance) or with: zsm mods xml-rebalance --dry-run"
    )


def doctor_summary(config) -> dict:
    """What the Doctor's Mod loot row adds (plans/96 Result 5): ``over``, the
    keys where the mods together ask for more than the budget, and
    ``offer``, the pending rebalance as one sentence, or "".

    ``over`` counts every mod entry the mission loads, with each Auto
    configure file as stored (edited ones included, which a rebalance leaves
    alone), through `rebalance_all`'s own path (*as_stored*), so each mod is
    measured against its own saved budget and mode, as a rebalance measures
    it. It lists a key when shipped XML alone uses the budget, when an
    author's values stay over it, when a ``per_mod`` file passes its share,
    or where a rebalance would scale a file of a shared pool (`balance`'s
    ``over``), so the row warns exactly where a rebalance would act. A key with no loot
    point is left out: what spawns there comes from elsewhere (dynamic
    events), so it has no budget to break. Raises `ValueError` when the
    map's loot files are unusable.
    """
    result = rebalance_all(config)
    stored = rebalance_all(config, as_stored=True)
    over = {row["label"] for row in stored.shipped_over}
    over |= {key_label(tuple(o["key"])) for o in stored.over_budget if o.get("key")}
    over |= {key_label(k) for k in stored.over}
    pending = bool(result.changes or result.vanilla_raise)
    return {"over": sorted(over), "offer": offer_line(result) if pending else "", "edited": result.edited}


def after_mod_change(config, *, log=None, unattended: bool = False) -> dict | None:
    """After a mod was installed, removed, enabled or disabled: the rebalance
    offer of decision 10, following ``loot_insight`` (decision 12).

    With ``apply_and_notify`` and a person present it is written at once and
    logged with what changed. Otherwise, and always for an unattended run, it
    is only logged and offered. ``loot_insight`` is the instance's here: a
    mod's override of it counts in that mod's own Auto configure only, while
    the rest of its override counts in this rebalance (`rebalance_all`).
    Returns ``{"offer"|"applied": …}`` or None when
    nothing would change. Never raises: a report must not fail the change it
    follows.
    """
    try:
        manual_dir = config.paths.custom_xml_dir
        if not auto_file_ids(manual_dir):
            return None
        result = rebalance_all(config)
        if not (result.changes or result.vanilla_raise):
            return None
        settings = result.settings
        if settings.insight == "apply_and_notify" and not unattended and result.writes:
            written = apply_rebalance(config, result)
            if log:
                count = sum(c.file_id not in result.report_only for c in result.changes)
                log(f"Loot balance: rescaled {count} entries in {', '.join(written['written'])}. "
                    "Undo it on the Mods page (Loot balance).")
            return {"applied": written}
        if log:
            log(offer_line(result))
        return {"offer": result.to_dict()}
    except Exception as e:  # noqa: BLE001 - a report must not sink the mod change
        if log:
            log(f"Loot balance: could not check the budget: {e}")
        return None

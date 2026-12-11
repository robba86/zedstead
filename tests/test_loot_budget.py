"""The loot budget (plans/96): app/ops/loot_budget.py.

Every fixture is invented, in Bohemia's shape and a few lines long. Never paste
a real mission or mod file into a test (plans/65, tests/CLAUDE.md).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from app.maps import building_map, loot_map
from app.ops import loot_budget as lb

PROTO = """<?xml version="1.0" encoding="UTF-8"?>
<prototype>
  <defaults>
    <default name="group" lootmax="6"/>
    <default name="container" lootmax="4"/>
  </defaults>
  <group name="Land_Barracks" lootmax="5">
    <usage name="Military"/>
    <container name="lootFloor" lootmax="2">
      <category name="weapons"/>
      <category name="clothes"/>
      <point pos="1 0 1" range="0.5" height="1"/>
      <point pos="2 0 1" range="0.5" height="1"/>
      <point pos="3 0 1" range="0.5" height="1"/>
    </container>
    <container name="lootShelves">
      <category name="weapons"/>
      <point pos="1 1 1" range="0.5" height="1"/>
      <point pos="2 1 1" range="0.5" height="1"/>
      <point pos="3 1 1" range="0.5" height="1"/>
      <point pos="4 1 1" range="0.5" height="1"/>
      <point pos="5 1 1" range="0.5" height="1"/>
    </container>
  </group>
  <group name="Land_Tent">
    <usage name="Military"/>
    <usage name="Hunting"/>
    <container name="lootFloor">
      <category name="weapons"/>
      <point pos="1 0 1" range="0.5" height="1"/>
    </container>
  </group>
  <group name="Land_Unplaced">
    <usage name="Military"/>
    <container name="lootFloor">
      <category name="weapons"/>
      <point pos="1 0 1" range="0.5" height="1"/>
    </container>
  </group>
</prototype>
"""

POS = """<?xml version="1.0" encoding="UTF-8"?>
<map>
  <group name="Land_Barracks" pos="100 1 200" rpy="0 0 0" a="0"/>
  <group name="Land_Barracks" pos="300 1 400" rpy="0 0 0" a="0"/>
  <group name="Land_Tent" pos="500 1 600" rpy="0 0 0" a="0"/>
</map>
"""

TYPES = """<?xml version="1.0" encoding="UTF-8"?>
<types>
  <type name="Rifle"><nominal>6</nominal><min>4</min><category name="weapons"/><usage name="Military"/></type>
  <type name="Bow"><nominal>4</nominal><min>2</min><category name="weapons"/><usage name="Military"/><usage name="Hunting"/></type>
  <type name="Coat"><nominal>3</nominal><category name="clothes"/><usage name="Military"/></type>
  <type name="Made"><nominal>9</nominal><flags crafted="1"/><category name="weapons"/><usage name="Military"/></type>
  <type name="Rock"><nominal>2</nominal><category name="tools"/></type>
</types>
"""

ECONOMYCORE = """<?xml version="1.0" encoding="UTF-8"?>
<economycore>
  <ce folder="custom">
    <file name="fox-guns-types.xml" type="types"/>
    <file name="user-auto-fox.xml" type="types"/>
    <file name="user-mine.xml" type="types"/>
  </ce>
</economycore>
"""


@pytest.fixture(autouse=True)
def _clear_caches():
    loot_map._cache.clear()
    building_map._cache.clear()
    yield
    loot_map._cache.clear()
    building_map._cache.clear()


@pytest.fixture()
def mission(tmp_path: Path) -> Path:
    server = tmp_path / "server"
    m = server / "mpmissions" / "dayzOffline.chernarusplus"
    (m / "db").mkdir(parents=True)
    (m / "custom").mkdir()
    (server / "@Fox Guns").mkdir()
    (m / "mapgroupproto.xml").write_text(PROTO)
    (m / "mapgrouppos.xml").write_text(POS)
    (m / "db" / "types.xml").write_text(TYPES)
    (m / "cfgeconomycore.xml").write_text(ECONOMYCORE)
    (m / "custom" / "fox-guns-types.xml").write_text(
        '<types><type name="Fox_Gun"><nominal>2</nominal><category name="weapons"/>'
        '<usage name="Military"/></type></types>'
    )
    (m / "custom" / "user-auto-fox.xml").write_text(
        '<types><type name="Fox_Auto"><nominal>5</nominal><category name="weapons"/>'
        '<usage name="Military"/></type></types>'
    )
    (m / "custom" / "user-mine.xml").write_text(
        '<types><type name="My_Hat"><nominal>1</nominal><category name="clothes"/>'
        '<usage name="Military"/></type></types>'
    )
    return m


def test_lootmax_is_read_from_the_element_or_the_files_defaults(mission):
    groups = loot_map.parse_proto(mission / "mapgroupproto.xml")
    barracks, tent = groups["land_barracks"], groups["land_tent"]
    assert barracks.lootmax == 5
    assert [c.lootmax for c in barracks.containers] == [2, 4]
    assert tent.lootmax == 6 and tent.containers[0].lootmax == 4


def test_a_proto_without_defaults_has_no_lootmax(tmp_path):
    path = tmp_path / "mapgroupproto.xml"
    path.write_text(
        '<prototype><group name="A"><container name="c"><category name="tools"/>'
        '<point pos="0 0 0"/></container></group></prototype>'
    )
    group = loot_map.parse_proto(path)["a"]
    assert group.lootmax is None and group.containers[0].lootmax is None


def test_capacity_caps_containers_then_the_group_and_counts_buildings(mission):
    index = loot_map.index_for(mission)
    # Barracks: floor min(3 points, lootmax 2) + shelves min(5, 4) = 6, group
    # lootmax 5, two on the map = 10. Tent: one point, one on the map = 1.
    # Land_Unplaced has no position and holds nothing.
    assert lb.capacity_of(index, ("Military", "weapons")) == 11
    assert lb.capacity_of(index, ("Hunting", "weapons")) == 1


def test_keys_overlap_where_a_container_takes_several_categories(mission):
    cap = lb.capacity(loot_map.index_for(mission))
    # The barracks floor counts for weapons and for clothes.
    assert cap[("Military", "clothes")] == 4
    assert cap[("Military", "weapons")] == 11
    assert sum(cap.values()) > 11


def test_an_item_without_usage_or_category_is_not_limited_by_it(mission):
    index = loot_map.index_for(mission)
    assert lb.capacity_of(index, (lb.ANY, "weapons")) == 11
    rock = index.types["rock"]
    assert lb.item_keys(rock, tags=False) == [(lb.ANY, "tools")]


def test_demand_splits_by_owner_and_skips_what_never_spawns(mission):
    index = loot_map.index_for(mission)
    d = lb.demand(index, auto_files={"auto-fox"})
    mil = d[("Military", "weapons")]
    # Rifle 6 + half of Bow 4 = 8 vanilla, Fox_Gun 2 shipped, Fox_Auto 5 auto.
    # Made is crafted and asks for nothing.
    assert (mil.vanilla, mil.shipped, mil.auto) == (8, 2, 5)
    assert d[("Hunting", "weapons")].vanilla == 2
    # The admin's own manual file counts as shipped.
    assert d[("Military", "clothes")].shipped == 1


def test_an_auto_file_not_named_counts_as_shipped(mission):
    d = lb.demand(loot_map.index_for(mission))
    assert d[("Military", "weapons")].shipped == 7


def test_extra_entries_replace_the_missions_definition(mission):
    index = loot_map.index_for(mission)
    extra = lb.entries_from_xml(
        '<types><type name="Rifle"><nominal>1</nominal><category name="weapons"/>'
        '<usage name="Military"/></type>'
        '<type name="New_Gun"><nominal>3</nominal><category name="weapons"/>'
        '<usage name="Military"/></type></types>',
        mission, "@user:auto-new",
    )
    d = lb.demand(index, extra, auto_files={"auto-new"})
    assert d[("Military", "weapons")].vanilla == 2  # half of Bow only
    assert d[("Military", "weapons")].auto == 4


def test_owner_kinds():
    auto = {"auto-x"}
    assert lb.owner_kind("", auto) == lb.VANILLA
    assert lb.owner_kind("@user:balance-vanilla", auto) == lb.VANILLA
    assert lb.owner_kind("@user:auto-x", auto) == lb.AUTO
    assert lb.owner_kind("@user:auto-y", auto) == lb.SHIPPED
    assert lb.owner_kind("@Fox", auto) == lb.SHIPPED
    assert lb.owner_kind("custom/odd.xml", auto) == lb.SHIPPED
    assert lb.owner_kind("db/types_map.xml", auto) == lb.VANILLA


# ── A map without usage flags ────────────────────────────────────────────

TAG_PROTO = """<prototype>
  <group name="Land_Hangar">
    <container name="lootFloor" lootmax="3">
      <category name="weapons"/>
      <tag name="military"/>
      <point pos="1 0 1"/><point pos="2 0 1"/><point pos="3 0 1"/><point pos="4 0 1"/>
    </container>
  </group>
</prototype>
"""

TAG_LIMITS = """<lists>
  <categories><category name="weapons"/></categories>
  <tags><tag name="military"/><tag name="civilian"/></tags>
  <valueflags><value name="Tier1"/></valueflags>
</lists>
"""


@pytest.fixture()
def tag_mission(tmp_path: Path) -> Path:
    m = tmp_path / "server" / "mpmissions" / "regular.namalsk"
    (m / "db").mkdir(parents=True)
    (m / "mapgroupproto.xml").write_text(TAG_PROTO)
    (m / "mapgrouppos.xml").write_text(
        '<map><group name="Land_Hangar" pos="1 0 1"/><group name="Land_Hangar" pos="9 0 9"/></map>'
    )
    (m / "db" / "types.xml").write_text(
        '<types><type name="Pistol"><nominal>4</nominal><category name="weapons"/>'
        '<tag name="military"/></type></types>'
    )
    (m / "cfglimitsdefinition.xml").write_text(TAG_LIMITS)
    (m / "cfgeconomycore.xml").write_text("<economycore/>")
    return m


def test_a_map_without_usages_keys_on_tags(tag_mission):
    index = loot_map.index_for(tag_mission)
    assert lb.tag_mode(index)
    assert lb.map_keys(index) == {("military", "weapons")}
    assert lb.capacity(index) == {("military", "weapons"): 6}
    assert lb.demand(index)[("military", "weapons")].vanilla == 4


def test_a_preview_is_fitted_to_a_map_without_usages(tag_mission):
    extra = lb.entries_from_xml(
        '<types><type name="Mod_Gun"><nominal>2</nominal><category name="weapons"/>'
        '<usage name="Military"/></type></types>',
        tag_mission, "@user:auto-mod",
    )
    assert extra[0].usages == frozenset() and extra[0].tag == "military"
    d = lb.demand(loot_map.index_for(tag_mission), extra, auto_files={"auto-mod"})
    assert d[("military", "weapons")].auto == 2


def test_auto_file_ids_reads_the_note(tmp_path):
    from app.xml import xml_manual

    manual = tmp_path / "manual"
    xml_manual.create_file("auto-a", "types", "<types/>", manual_dir=manual, note="Auto configure (pbo)")
    xml_manual.create_file("auto-lib", "types", "<types/>", manual_dir=manual,
                           note="Zedstead's types for a mod that ships none")
    assert lb.auto_file_ids(manual) == {"auto-a"}


# ── Balancer (step 2) ────────────────────────────────────────────────────

import xml.etree.ElementTree as ET  # noqa: E402


@pytest.fixture()
def big(mission: Path) -> Path:
    """The same mission with 100 barracks: Military / weapons holds 501."""
    rows = "".join(f'<group name="Land_Barracks" pos="{i * 10} 1 1" a="0"/>' for i in range(100))
    (mission / "mapgrouppos.xml").write_text(f'<map>{rows}<group name="Land_Tent" pos="9 1 9" a="0"/></map>')
    return mission


def _file(file_id: str, *items, authored=()) -> lb.AutoFile:
    xml = "".join(
        f'<type name="{name}"><nominal>{nom}</nominal><min>{mn}</min>'
        f'<category name="weapons"/>' + "".join(f'<usage name="{u}"/>' for u in usages) + "</type>"
        for name, nom, mn, usages in items
    )
    return lb.AutoFile(file_id=file_id, mod=f"@{file_id}", root=ET.fromstring(f"<types>{xml}</types>"),
                       authored=frozenset(authored))


def _run(mission, files, **settings):
    return lb.balance(files, loot_map.index_for(mission), lb.BalanceSettings(**settings), mission_dir=mission)


def _values(result, file_id):
    root = ET.fromstring(result.xml[file_id].split("?>", 1)[1])
    return {el.get("name"): (int(el.findtext("nominal")), int(el.findtext("min"))) for el in root.iter("type")}


def test_shared_budget_scales_the_auto_file_into_the_room_left(big):
    # Budget 25 % of 501 = 125.25, minus 7 shipped (Fox_Gun 2, auto-fox 5
    # counted as shipped here) = 118.25 for 200 wanted.
    result = _run(big, [_file("auto-a", ("A_Gun", 100, 50, ["Military"]), ("A_Pistol", 100, 50, ["Military"]))])
    assert _values(result, "auto-a") == {"A_Gun": (59, 30), "A_Pistol": (59, 30)}
    assert {c.name for c in result.changes} == {"A_Gun", "A_Pistol"}
    assert "Military / weapons" in result.changes[0].reason
    row = result.rows[0].to_dict()
    assert row["capacity"] == 501 and row["before"] == 200 and row["after"] == 118
    assert result.writes


def test_shared_budget_splits_the_room_between_mods_by_items_and_weight(big):
    a = _file("auto-a", ("A_Gun", 100, 50, ["Military"]))
    b = _file("auto-b", ("B_Gun", 100, 50, ["Military"]))
    b.weight = 0.2
    result = _run(big, [a, b])
    assert _values(result, "auto-a")["A_Gun"][0] == 98
    assert _values(result, "auto-b")["B_Gun"][0] == 19


def test_nothing_changes_under_the_budget(big):
    result = _run(big, [_file("auto-a", ("A_Gun", 10, 5, ["Military"]))])
    assert result.changes == [] and not result.writes


def test_other_auto_files_take_their_room_first(big):
    result = lb.balance(
        [_file("auto-a", ("A_Gun", 200, 100, ["Military"]))], loot_map.index_for(big),
        lb.BalanceSettings(), mission_dir=big, auto_files={"auto-fox"},
    )
    assert result.rows[0].other_auto == 5 and result.rows[0].shipped == 2
    assert _values(result, "auto-a")["A_Gun"][0] == 118


def test_shipped_mods_over_the_budget_are_named_and_auto_gets_the_floor(mission):
    result = _run(mission, [_file("auto-a", ("A_Gun", 30, 10, ["Military"]))], percent=40)
    assert _values(result, "auto-a")["A_Gun"] == (1, 1)
    over = result.shipped_over[0]
    assert over["label"] == "Military / weapons" and over["shipped"] == 7
    assert any("Fox" in m for m in over["mods"])


def test_per_mod_gives_each_mod_the_whole_share(big):
    a = _file("auto-a", ("A_Gun", 200, 100, ["Military"]))
    b = _file("auto-b", ("B_Gun", 200, 100, ["Military"]))
    result = _run(big, [a, b], mode="per_mod")
    assert _values(result, "auto-a")["A_Gun"][0] == 125
    assert _values(result, "auto-b")["B_Gun"][0] == 125


def test_vanilla_density_changes_nothing(big):
    result = _run(big, [_file("auto-a", ("A_Gun", 900, 100, ["Military"]))], mode="vanilla_density")
    assert result.changes == []


def test_report_only_lists_the_changes_and_writes_nothing(big):
    result = _run(big, [_file("auto-a", ("A_Gun", 900, 100, ["Military"]))], scope="report_only")
    assert result.changes and not result.writes


def test_raise_vanilla_keeps_the_mod_and_raises_vanilla_in_its_own_file(big):
    result = _run(big, [_file("auto-a", ("A_Gun", 200, 100, ["Military"]))], scope="raise_vanilla")
    assert result.changes == []
    raised = {c.name: c.nominal for c in result.vanilla_raise}
    # Mods ask 207; at 25 % vanilla should ask 621 instead of 8: x77.6.
    assert raised["Rifle"] == (6, 466)
    assert "Coat" not in raised  # Military / clothes is not over
    assert 'name="Rifle"' in result.vanilla_xml and lb.VANILLA_FILE_ID == result.vanilla_raise[0].file_id
    assert (big / "db" / "types.xml").read_text() == TYPES


def test_author_values_are_kept_and_warned_or_scaled(big):
    items = [("A_Gun", 200, 100, ["Military"]), ("A_Mag", 200, 100, ["Military"])]
    kept = _run(big, [_file("auto-a", *items, authored=["A_Gun"])])
    assert _values(kept, "auto-a")["A_Gun"] == (200, 100)
    assert [o["name"] for o in kept.over_budget] == ["A_Gun"]
    # The author's 200 used the room, so A_Mag gets the floor.
    assert _values(kept, "auto-a")["A_Mag"] == (1, 1)

    scaled = _run(big, [_file("auto-a", *items, authored=["A_Gun"])], author_values="scale")
    gun = next(c for c in scaled.changes if c.name == "A_Gun")
    assert gun.nominal == (200, 59) and "author" in gun.reason
    assert scaled.over_budget == []


def test_an_item_with_two_usages_takes_the_tighter_key(big):
    result = _run(big, [_file("auto-a", ("A_Bow", 40, 20, ["Military", "Hunting"]))])
    # Hunting holds 1 point and vanilla already asks 2: the floor.
    assert _values(result, "auto-a")["A_Bow"] == (1, 1)


@pytest.mark.parametrize("nominal,min_,factor,expected", [
    (10, 8, 0.5, (5, 4)), (10, 0, 0.01, (1, 0)), (3, 3, 0.1, (1, 1)), (0, 0, 0.5, (0, 0)), (10, 10, 0.55, (5, 5)),
])
def test_scaling_keeps_min_at_most_nominal_and_a_spawning_item_at_one(nominal, min_, factor, expected):
    assert lb._scaled(nominal, min_, factor) == expected


def test_settings_from_config_take_a_valid_override_only():
    class Cfg:
        loot_balance_mode = "per_mod"
        loot_budget_percent = "40"

    s = lb.BalanceSettings.from_config(Cfg(), {"percent": "15", "mode": "nonsense", "scope": "report_only"})
    assert (s.mode, s.percent, s.scope, s.author_values) == ("per_mod", 15, "report_only", "keep_and_warn")


# ── rebalance_all ────────────────────────────────────────────────────────


def _config_on(mission: Path, monkeypatch):
    from app.shared.config import DayzConfig
    from app.xml import xml_utils

    config = DayzConfig()
    monkeypatch.setattr(xml_utils, "get_mission_dir", lambda config=None: mission)
    return config


def _write_auto(config, file_id, xml, *, edited=False):
    from app.xml import xml_manual

    manual = config.paths.custom_xml_dir
    xml_manual.create_file(file_id, "types", xml, manual_dir=manual, mod=f"@{file_id}", note="Auto configure (pbo)")
    xml_manual.update_file(file_id, manual_dir=manual, written_sha256=lb.content_hash(xml))
    lb.save_base(file_id, ET.fromstring(xml), [], manual_dir=manual)
    if edited:
        xml_manual.file_content_path(file_id, manual_dir=manual).write_text(xml.replace("200", "150"))


GUN = ('<types><type name="{n}"><nominal>200</nominal><min>100</min><category name="weapons"/>'
       '<usage name="Military"/></type></types>')


def test_rebalance_all_skips_an_edited_file_unless_it_is_ticked(big, monkeypatch):
    config = _config_on(big, monkeypatch)
    _write_auto(config, "auto-a", GUN.format(n="A_Gun"))
    _write_auto(config, "auto-b", GUN.format(n="B_Gun"), edited=True)
    result = lb.rebalance_all(config)
    assert result.edited == ["auto-b"] and set(result.xml) == {"auto-a"}
    ticked = lb.rebalance_all(config, ticked={"auto-b"})
    assert ticked.edited == [] and set(ticked.xml) == {"auto-a", "auto-b"}


def test_rebalance_starts_from_the_base_values(big, monkeypatch):
    from app.xml import xml_manual

    config = _config_on(big, monkeypatch)
    _write_auto(config, "auto-a", GUN.format(n="A_Gun"))
    first = lb.rebalance_all(config)
    scaled = first.xml["auto-a"]
    manual = config.paths.custom_xml_dir
    xml_manual.update_file("auto-a", manual_dir=manual, content=scaled, written_sha256=lb.content_hash(scaled))
    again = lb.rebalance_all(config)
    assert again.xml["auto-a"] == scaled
    assert again.changes == []  # already at its balanced values


def test_an_undone_rebalance_keeps_an_edited_file_edited(big, monkeypatch):
    """Undo puts back the admin's edit and its recorded hash, so the next
    rebalance still leaves the file alone until it is ticked."""
    from app.xml import xml_manual

    config = _config_on(big, monkeypatch)
    monkeypatch.setattr(xml_manual, "apply_manual_file", lambda *a, **k: True)
    monkeypatch.setattr(lb, "_mission_name", lambda config: "dayzOffline.chernarusplus")
    _write_auto(config, "auto-b", GUN.format(n="B_Gun"), edited=True)
    out = lb.apply_rebalance(config, lb.rebalance_all(config, ticked={"auto-b"}))
    assert out["written"] == ["auto-b"]
    assert lb.rebalance_all(config).edited == []  # Zedstead's own write now
    assert lb.undo_last(config) == ["auto-b"]
    manual = config.paths.custom_xml_dir
    assert "150" in xml_manual.file_content_path("auto-b", manual_dir=manual).read_text()
    assert lb.rebalance_all(config).edited == ["auto-b"]


def test_a_ticked_edited_file_shows_the_admins_values_as_before(big, monkeypatch):
    """The table's Before is what the files hold now, so a ticked edit shows
    the admin's values, and each change says that the edit is replaced."""
    from app.xml import xml_manual

    config = _config_on(big, monkeypatch)
    xml = GUN.format(n="B_Gun").replace("200", "2")
    _write_auto(config, "auto-b", xml)
    manual = config.paths.custom_xml_dir
    xml_manual.file_content_path("auto-b", manual_dir=manual).write_text(xml.replace("<nominal>2", "<nominal>500"))
    result = lb.rebalance_all(config, ticked={"auto-b"})
    row = next(r for r in result.rows if r.key == ("Military", "weapons"))
    assert round(row.before) == 500
    (change,) = result.changes
    assert change.nominal == (500, 2)
    assert change.reason == "your edit is replaced by Zedstead's value"


# ── rebalance_all with per-mod overrides (plans/96 decision 19) ─────────


def _two_auto_files(big, monkeypatch):
    config = _config_on(big, monkeypatch)
    monkeypatch.setattr(lb, "_workshop_ids", lambda config: {"@auto-b": "1234567"})
    _write_auto(config, "auto-a", GUN.format(n="A_Gun"))
    _write_auto(config, "auto-b", GUN.format(n="B_Gun"))
    return config


def _nominals(result):
    return {fid: _values(result, fid) for fid in result.xml}


def test_a_rebalance_uses_a_mods_saved_override(big, monkeypatch):
    config = _two_auto_files(big, monkeypatch)
    # Both on the instance's shared budget: 118 of room, 59 each.
    plain = _nominals(lb.rebalance_all(config))
    assert plain["auto-a"]["A_Gun"][0] == 59 and plain["auto-b"]["B_Gun"][0] == 59

    lb.set_override("@auto-b", {"mode": "per_mod", "percent": "15"}, manual_dir=config.paths.custom_xml_dir)
    result = lb.rebalance_all(config)
    values = _nominals(result)
    # Its own 15 % of 501 points, as its own Auto configure preview takes it.
    assert values["auto-b"]["B_Gun"][0] == 75
    b = next(c for c in result.changes if c.file_id == "auto-b")
    assert b.reason.startswith("per mod 15 %") and "this mod's override" in b.reason
    # The mod without one keeps the instance's settings and shares what is
    # left after the other mod.
    a = next(c for c in result.changes if c.file_id == "auto-a")
    assert a.reason.startswith("shared budget 25 %") and "override" not in a.reason
    assert values["auto-a"]["A_Gun"][0] == 43  # 118 - 75
    (o,) = result.to_dict()["overrides"]
    assert o["mod"] == "@auto-b" and o["file_ids"] == ["auto-b"]
    assert o["settings"]["labels"]["mode"] == "Per mod" and result.settings.mode == "shared_budget"


def test_a_mod_without_an_override_is_balanced_as_before(big, monkeypatch):
    config = _two_auto_files(big, monkeypatch)
    plain = _nominals(lb.rebalance_all(config))
    lb.set_override("@Somebody_Else", {"percent": "40"}, manual_dir=config.paths.custom_xml_dir)
    result = lb.rebalance_all(config)
    assert _nominals(result) == plain and result.overrides == []


def test_an_override_matches_by_workshop_id_and_uses_its_saved_rarity(big, monkeypatch):
    config = _two_auto_files(big, monkeypatch)
    lb.set_override("1234567", {"questions": "one_question", "rarity": "rare"},
                    manual_dir=config.paths.custom_xml_dir)
    result = lb.rebalance_all(config)
    # Weight 1 against 0.2, as test_shared_budget_splits_the_room_between_mods_by_items_and_weight.
    assert _values(result, "auto-a")["A_Gun"][0] == 98
    assert _values(result, "auto-b")["B_Gun"][0] == 19
    assert result.overrides[0]["rarity"] == "rare"


def test_a_report_only_override_leaves_that_file_unwritten(big, monkeypatch):
    from app.xml import xml_manual

    config = _two_auto_files(big, monkeypatch)
    monkeypatch.setattr(xml_manual, "apply_manual_file", lambda *a, **k: True)
    monkeypatch.setattr(lb, "_mission_name", lambda config: "dayzOffline.chernarusplus")
    lb.set_override("@auto-b", {"scope": "report_only"}, manual_dir=config.paths.custom_xml_dir)
    result = lb.rebalance_all(config)
    assert {c.file_id for c in result.changes} == {"auto-a", "auto-b"}
    assert result.report_only == ["auto-b"] and result.writes
    assert lb.apply_rebalance(config, result)["written"] == ["auto-a"]


def test_an_unreadable_overrides_file_rebalances_with_the_instance_settings(big, monkeypatch):
    config = _two_auto_files(big, monkeypatch)
    plain = _nominals(lb.rebalance_all(config))
    (config.paths.custom_xml_dir / lb.OVERRIDES_FILE).write_text("{ not json")
    result = lb.rebalance_all(config)
    assert _nominals(result) == plain and result.overrides == []
    assert all("override" not in c.reason for c in result.changes)


def test_doctor_summary_names_an_edited_file_over_the_budget(big, monkeypatch):
    """An edited file keeps its values, so its key stays over the budget and
    the Doctor warns. A file Zedstead wrote is offered a rebalance instead."""
    config = _config_on(big, monkeypatch)
    _write_auto(config, "auto-b", GUN.format(n="B_Gun"), edited=True)
    summary = lb.doctor_summary(config)
    assert summary["over"] == ["Military / weapons"] and summary["offer"] == ""
    _write_auto(config, "auto-a", GUN.format(n="A_Gun"))
    summary = lb.doctor_summary(config)
    assert "would be rescaled" in summary["offer"]


def test_doctor_summary_measures_a_mod_against_its_own_override(big, monkeypatch):
    """The Doctor and a rebalance agree: with the instance's 25 % shared
    budget the file is over and a rebalance is offered; with the mod's
    saved per_mod 40 % (200 of 501 points) neither the Doctor nor a
    rebalance finds anything."""
    config = _config_on(big, monkeypatch)
    monkeypatch.setattr(lb, "_workshop_ids", lambda config: {})
    _write_auto(config, "auto-a", GUN.format(n="A_Gun"))
    summary = lb.doctor_summary(config)
    assert summary["over"] == ["Military / weapons"] and "would be rescaled" in summary["offer"]

    lb.set_override("@auto-a", {"mode": "per_mod", "percent": "40"}, manual_dir=config.paths.custom_xml_dir)
    assert lb.rebalance_all(config).changes == []
    summary = lb.doctor_summary(config)
    assert summary["over"] == [] and summary["offer"] == ""

    lb.set_override("@auto-a", {"mode": "per_mod", "percent": "15"}, manual_dir=config.paths.custom_xml_dir)
    summary = lb.doctor_summary(config)
    assert summary["over"] == ["Military / weapons"] and "would be rescaled" in summary["offer"]


def _guns(*items):
    return "<types>" + "".join(
        f'<type name="{n}"><nominal>{nom}</nominal><min>1</min><category name="weapons"/>'
        '<usage name="Military"/></type>' for n, nom in items
    ) + "</types>"


@pytest.mark.parametrize("b_nominal,acts", [(20, False), (40, True)])
def test_doctor_follows_the_rebalance_in_a_pool_of_25_and_15_percent(big, monkeypatch, b_nominal, acts):
    """One mod on the instance's 25 % and one with a 15 % override share the
    pool of Military / weapons (501 points, 7 shipped). With B at 20 every
    file fits its part of the room (A 78.8 of 118.25 by weight 2 of 3, B
    22.7 of 68.15), so the rebalance leaves the row as it is and the Doctor
    stays quiet, although the mods pass 15 %. With B at 40 the rebalance
    scales B, and the Doctor warns, although the mods stay under 25 %."""
    config = _config_on(big, monkeypatch)
    monkeypatch.setattr(lb, "_workshop_ids", lambda config: {})
    _write_auto(config, "auto-a", _guns(("A_Gun", 30), ("A_Rifle", 30)))
    _write_auto(config, "auto-b", _guns(("B_Gun", b_nominal)))
    lb.set_override("@auto-b", {"percent": "15"}, manual_dir=config.paths.custom_xml_dir)
    result = lb.rebalance_all(config)
    summary = lb.doctor_summary(config)
    assert bool(result.changes) is acts
    assert summary["over"] == (["Military / weapons"] if acts else [])
    assert bool(summary["offer"]) is acts


def test_the_doctor_row_warns_over_the_budget_and_lists_offers(monkeypatch):
    from app.commands import doctor
    from app.modmgr import modlist
    from app.ops import mod_autoconfig
    from app.shared.config import DayzConfig

    config = DayzConfig()
    monkeypatch.setattr(modlist, "installed", lambda config: ["@Fox"])
    monkeypatch.setattr(mod_autoconfig, "missing_types", lambda config: {})
    monkeypatch.setattr(lb, "auto_file_ids", lambda manual_dir: {"auto-fox"})
    monkeypatch.setattr(mod_autoconfig, "library_offers", lambda config: [{"mod": "@Wolf", "workshop_id": "1"}])
    monkeypatch.setattr(lb, "doctor_summary", lambda config: {"over": ["Military / weapons"], "offer": "Loot balance: x."})
    label, ok, detail = doctor._check_mod_loot(config)
    assert (label, ok) == ("Mod loot", False)
    assert "more than the loot budget (25 %) in Military / weapons" in detail
    assert "Loot balance: x." in detail and "Zedstead has types for @Wolf" in detail
    monkeypatch.setattr(lb, "doctor_summary", lambda config: {"over": [], "offer": ""})
    label, ok, detail = doctor._check_mod_loot(config)
    assert ok and detail.startswith("Info: Zedstead has types for @Wolf")


def test_a_file_written_before_the_hash_counts_as_edited():
    assert lb.is_edited({}, "<types/>")
    assert not lb.is_edited({"written_sha256": lb.content_hash("<types/>")}, "<types/>")


# ── Overrides (step 3) ───────────────────────────────────────────────────


def test_an_override_is_stored_per_mod_and_read_by_name_or_id(tmp_path):
    manual = tmp_path / "manual"
    assert lb.set_override("@Fox", {"percent": "40", "rarity": "rare"}, manual_dir=manual) == {
        "percent": "40", "rarity": "rare"}
    assert lb.override_for("@fox", manual_dir=manual)["percent"] == "40"
    lb.set_override("123456", {"mode": "per_mod"}, manual_dir=manual)
    assert lb.override_for("@Other", "123456", manual_dir=manual) == {"mode": "per_mod"}
    lb.set_override("Fox", {}, manual_dir=manual)
    assert lb.override_for("@Fox", manual_dir=manual) == {}


@pytest.mark.parametrize("values", [{"percent": "30"}, {"colour": "red"}, {"weights": {"weapons": "x"}},
                                    {"weights": {"weapons": 9}}, {"rarity": "legendary"}])
def test_a_bad_override_is_refused(tmp_path, values):
    with pytest.raises(lb.OverridesError):
        lb.set_override("@Fox", values, manual_dir=tmp_path)


def test_an_unreadable_overrides_file_reads_empty_and_refuses_a_write(tmp_path):
    (tmp_path / lb.OVERRIDES_FILE).write_text("{broken")
    assert lb.load_overrides(manual_dir=tmp_path) == {}
    with pytest.raises(lb.OverridesError, match="nothing is saved"):
        lb.set_override("@Fox", {"percent": "15"}, manual_dir=tmp_path)
    assert (tmp_path / lb.OVERRIDES_FILE).read_text() == "{broken"


def test_the_instance_settings_have_registry_entries_and_defaults():
    from app.shared.config import DayzConfig
    from app.shared.settings_registry import _BY_KEY

    config = DayzConfig()
    for key in ("loot_balance_mode", "loot_budget_percent", "loot_balance_scope", "loot_questions",
                "loot_insight", "loot_author_values"):
        setting = _BY_KEY[key]
        assert setting.section == "Mod loot balance" and not setting.editor
        assert getattr(config, key) in setting.choices
    assert lb.BalanceSettings.from_config(config) == lb.BalanceSettings()


def test_setting_fields_match_the_balance_choices():
    """The dialog's pickers offer exactly what `BalanceSettings` accepts."""
    allowed = {"mode": lb.MODES, "percent": lb.PERCENTS, "scope": lb.SCOPES,
               "questions": lb.QUESTIONS, "insight": lb.INSIGHTS,
               "author_values": lb.AUTHOR_VALUES}
    fields = lb.setting_fields()
    assert {f["key"]: tuple(f["choices"]) for f in fields} == allowed
    assert all(f["label"] and f["help"] and set(f["choice_help"]) == set(f["choices"]) for f in fields)


def test_the_web_shows_words_for_the_loot_choices_not_snake_case():
    """The pickers, the card and the dialog show "Apply and notify", never
    "apply_and_notify": config.json and the CLI keep the value."""
    from app.shared.settings_registry import _BY_KEY, choice_labels

    for f in lb.setting_fields():
        for value in f["choices"]:
            label = f["choice_labels"].get(value, value)
            assert "_" not in label and label[0] == label[0].upper(), (f["key"], value)
            assert f"'{value}'" not in f["help"] or "_" not in value, (f["key"], value)
    assert choice_labels(_BY_KEY["loot_insight"])["apply_and_notify"] == "Apply and notify"
    # The CLI keeps the value the user types.
    assert "'apply_and_notify'" in _BY_KEY["loot_insight"].description
    assert choice_labels(_BY_KEY["loot_budget_percent"])["25"] == "25 %"
    d = lb.BalanceSettings().to_dict()
    assert d["insight"] == "preview" and d["labels"]["mode"] == "Shared budget"
    assert d["labels"]["author_values"] == "Keep and warn"

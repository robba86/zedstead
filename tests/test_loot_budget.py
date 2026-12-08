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

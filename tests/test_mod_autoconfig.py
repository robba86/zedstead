"""Auto configure: types entries for a mod that ships no XML (app/ops/mod_autoconfig.py).

Every config, PBO and Workshop text here is invented in the shape of the real
thing. No file comes from a mod.
"""

from __future__ import annotations

import pytest

from app.modmgr import modlist
from app.modmgr.mod_conflict import extract_mod_class_info
from app.ops import mod_autoconfig
from app.shared import rap
from app.xml import xml_manual
from tests.test_terrain_map import pbo_bytes
from tests.test_world_names import rap_bytes

MOD = "@Invented Guns"

STOCK_TYPES = """<?xml version="1.0" encoding="UTF-8" standalone="yes" ?>
<types>
\t<type name="VanillaRifle">
\t\t<nominal>7</nominal>
\t\t<lifetime>28800</lifetime>
\t\t<restock>0</restock>
\t\t<min>3</min>
\t\t<quantmin>-1</quantmin>
\t\t<quantmax>-1</quantmax>
\t\t<cost>100</cost>
\t\t<flags count_in_cargo="0" count_in_hoarder="0" count_in_map="1" count_in_player="0" crafted="0" deloot="0"/>
\t\t<category name="weapons"/>
\t\t<usage name="Military"/>
\t\t<value name="Tier3"/>
\t</type>
\t<type name="AlreadyThere">
\t\t<nominal>1</nominal>
\t</type>
</types>
"""

CONFIG = {
    "CfgVehicles": {
        "Inventory_Base": {},
        "InventedBox": {"__parent__": "Inventory_Base", "scope": 2},
        "InventedAbstract": {"__parent__": "Inventory_Base", "scope": 0},
        "InventedLooseThing": {"__parent__": "SomethingUnknown"},
        "AlreadyThere": {"__parent__": "Inventory_Base", "scope": 2},
    },
    "CfgWeapons": {
        "InventedRifle_Base": {"__parent__": "VanillaRifle", "scope": 0},
        "InventedRifle": {"__parent__": "InventedRifle_Base", "scope": 2},
        "InventedRifle_Black": {"__parent__": "InventedRifle"},
    },
}


def _install_mod(server_dir, config=CONFIG, *, text: bytes | None = None):
    addons = server_dir / MOD / "addons"
    addons.mkdir(parents=True, exist_ok=True)
    entry = {"config.cpp": text} if text is not None else {"config.bin": rap_bytes(config)}
    (addons / "guns.pbo").write_bytes(pbo_bytes(entry))


@pytest.fixture()
def mission(sample_config, tmp_mission_dir):
    (tmp_mission_dir / "db" / "types.xml").write_text(STOCK_TYPES)
    (tmp_mission_dir / "cfgeconomycore.xml").write_text(
        '<?xml version="1.0"?><economycore><classes/><defaults/></economycore>'
    )
    _install_mod(sample_config.server_dir_path)
    modlist.add(sample_config, MOD, "1234567890")
    return tmp_mission_dir


def _no_workshop(_mod_id):
    return None


# Every option off: the plain copy and the plain defaults.
PLAIN = mod_autoconfig.AutoConfigOptions(split_nominal=False, guess_category=False, starter_nominal=False)


# --- reading classes ------------------------------------------------------------


def test_rap_reads_parent_and_scope():
    data = rap_bytes({"CfgVehicles": {"A": {"__parent__": "Base", "scope": 2}, "B": {}}})
    body = rap.find_class(data, ["CfgVehicles", "A"])
    assert rap.class_parent(data, body) == "Base"
    assert rap.class_scope(data, body) == 2
    other = rap.find_class(data, ["CfgVehicles", "B"])
    assert rap.class_parent(data, other) == "" and rap.class_scope(data, other) is None


def test_class_info_from_a_binary_config(sample_config):
    _install_mod(sample_config.server_dir_path)
    info = {c.name: c for c in extract_mod_class_info(sample_config.server_dir_path, MOD)}
    assert info["InventedRifle"].parent == "InventedRifle_Base"
    assert info["InventedRifle"].section == "CfgWeapons"
    assert info["InventedAbstract"].scope == 0
    assert info["InventedLooseThing"].scope is None


def test_class_info_from_a_text_config(sample_config):
    text = b"""
    class CfgPatches { class Guns { requiredAddons[] = {}; }; };
    class CfgVehicles {
        class Inventory_Base;
        class InventedBox : Inventory_Base {
            scope = 2;
            class Inner { scope = 0; };
        };
        class InventedNoScope : Inventory_Base { class Inner { scope = 2; }; };
    };
    """
    _install_mod(sample_config.server_dir_path, text=text)
    info = {c.name: c for c in extract_mod_class_info(sample_config.server_dir_path, MOD)}
    assert set(info) == {"InventedBox", "InventedNoScope"}  # the forward declaration has no body
    assert info["InventedBox"].parent == "Inventory_Base" and info["InventedBox"].scope == 2
    # A nested class's scope is not the class's own.
    assert info["InventedNoScope"].scope is None


# --- building from the PBO ------------------------------------------------------


def test_pbo_build_copies_the_parent_and_skips_bases(sample_config, mission):
    preview = mod_autoconfig.build(sample_config, MOD, fetch_description=_no_workshop, options=PLAIN)
    assert preview.source == "pbo"
    parents = {row["name"]: row["parent"] for row in preview.from_parent}
    # Both walk up to the vanilla rifle; the colour variant inherits scope 2.
    assert parents == {"InventedRifle": "VanillaRifle", "InventedRifle_Black": "VanillaRifle"}
    assert preview.from_defaults == ["InventedBox"]
    skipped = {row["name"]: row["reason"] for row in preview.skipped}
    assert "base class" in skipped["InventedAbstract"]
    assert "base class" in skipped["InventedRifle_Base"]
    assert "no scope" in skipped["InventedLooseThing"]
    assert "already" in skipped["AlreadyThere"]
    assert "Inventory_Base" in skipped  # scope unknown, no known parent

    assert '<type name="InventedRifle">' in preview.xml
    rifle = preview.xml.split('<type name="InventedRifle">')[1].split("</type>")[0]
    assert "<nominal>7</nominal>" in rifle and '<value name="Tier3"' in rifle
    # The orphan has nominal 0; the copied rifle has 7 and is not listed.
    assert preview.zero_nominal == ["InventedBox"]
    box = preview.xml.split('<type name="InventedBox">')[1].split("</type>")[0]
    assert "<nominal>0</nominal>" in box and "<category" not in box


def test_a_mod_with_no_classes_is_refused(sample_config, mission):
    with pytest.raises(mod_autoconfig.AutoConfigError, match="no item classes"):
        mod_autoconfig.build(sample_config, "@NotInstalled", fetch_description=_no_workshop)


# --- the Workshop description ---------------------------------------------------

DESCRIPTION = """Invented guns for testing.

[b]Types:[/b]
[code]
<type name="InventedRifle">
  <nominal>2</nominal>
  <lifetime>100</lifetime>
  <category name="weapons"/>
</type>
<type name="VanillaRifle"><nominal>99</nominal></type>
<type name="InventedBox"><nominal>broken
[/code]
"""


def test_workshop_blocks_win_and_outside_classes_are_dropped(sample_config, mission):
    asked = []

    def fetch(mod_id):
        asked.append(mod_id)
        return DESCRIPTION

    preview = mod_autoconfig.build(sample_config, MOD, fetch_description=fetch)
    assert asked == ["1234567890"]
    assert preview.from_workshop == ["InventedRifle"]
    assert preview.source == "workshop+pbo"
    rifle = preview.xml.split('<type name="InventedRifle">')[1].split("</type>")[0]
    assert "<nominal>2</nominal>" in rifle
    # A block for a vanilla class never reaches the mission.
    assert "VanillaRifle" not in preview.xml
    assert any(r["name"] == "VanillaRifle" and "not a class of this mod" in r["reason"] for r in preview.skipped)
    # The broken block is ignored, and the PBO fills in the box.
    assert "InventedBox" in preview.from_defaults


def test_bbcode_and_entities_are_removed_before_parsing():
    text = '[code]&lt;type name="X1"&gt;&lt;nominal&gt;3&lt;/nominal&gt;&lt;/type&gt;[/code]'
    blocks = mod_autoconfig.workshop_type_blocks(text)
    assert [b.get("name") for b in blocks] == ["X1"]


def test_no_answer_from_steam_falls_back_to_the_pbo(sample_config, mission):
    preview = mod_autoconfig.build(sample_config, MOD, fetch_description=_no_workshop)
    assert preview.from_workshop == []
    assert "did not answer" in preview.workshop_note


def test_file_id_is_a_safe_slug():
    assert mod_autoconfig.file_id_for("@M134 Minigun") == "auto-m134-minigun"
    assert xml_manual.is_safe_file_id(mod_autoconfig.file_id_for("@--Weird!!Name--"))


# --- applying -------------------------------------------------------------------


def test_apply_stores_a_manual_file_and_registers_it(sample_config, mission):
    preview = mod_autoconfig.build(sample_config, MOD, fetch_description=_no_workshop)
    result = mod_autoconfig.apply(sample_config, preview)
    assert result["applied"] is True
    link = xml_manual.get_file(preview.file_id, manual_dir=sample_config.paths.custom_xml_dir)
    assert link["mod"] == MOD and link["kind"] == "types"
    assert "InventedRifle" in (mission / "custom" / f"user-{preview.file_id}.xml").read_text()
    assert f'name="user-{preview.file_id}.xml"' in (mission / "cfgeconomycore.xml").read_text()

    with pytest.raises(mod_autoconfig.AutoConfigError, match="already has the manual file"):
        mod_autoconfig.apply(sample_config, preview)


# --- web ------------------------------------------------------------------------

from fastapi.testclient import TestClient  # noqa: E402

from tests.test_web_mods import _login, _poll_job, app_and_config  # noqa: E402,F401


def test_web_preview_and_job(app_and_config, sample_config, mission, monkeypatch):  # noqa: F811
    monkeypatch.setattr("app.modmgr.workshop_api.get_public_description", _no_workshop)
    with TestClient(app_and_config) as client:
        _login(client)
        resp = client.post(f"/api/mods/{MOD}/xml/auto-config/preview")
        assert resp.status_code == 200
        body = resp.json()
        assert body["source"] == "pbo" and body["count"] == 3 and "InventedRifle" in body["xml"]
        # The dialog's override controls come from the settings registry.
        assert [f["key"] for f in body["balance_fields"]] == ["mode", "percent", "scope", "questions", "insight", "author_values"]
        assert body["instance_settings"]["percent"] == 25 and body["stored_override"] == {}

        resp = client.post(f"/api/mods/{MOD}/xml/auto-config")
        assert resp.status_code == 200
        job = _poll_job(client, resp.json()["job_id"])
        assert job["status"] == "success", job

        # A second run is refused in the job, with the reason in its error.
        job = _poll_job(client, client.post(f"/api/mods/{MOD}/xml/auto-config").json()["job_id"])
        assert job["status"] == "failed"
    assert (mission / "custom" / "user-auto-invented-guns.xml").is_file()


def test_web_refuses_an_unknown_mod(app_and_config, mission):  # noqa: F811
    with TestClient(app_and_config) as client:
        _login(client)
        assert client.post("/api/mods/@Nope/xml/auto-config/preview").status_code == 404
        assert client.post("/api/mods/@Nope/xml/auto-config").status_code == 404


def test_xml_status_names_the_auto_configure_file(app_and_config, sample_config, mission, monkeypatch):  # noqa: F811
    """The row menu opens the Types form of this file (Edit auto config)."""
    preview = mod_autoconfig.build(sample_config, MOD, fetch_description=_no_workshop)
    mod_autoconfig.apply(sample_config, preview)
    with TestClient(app_and_config) as client:
        _login(client)
        row = client.get("/api/mods/xml-status").json()["mods"][MOD]
    assert row["manual"] == 1 and row["auto_file"] == "auto-invented-guns"


# --- the three options ----------------------------------------------------------


def _type_block(xml, name):
    return xml.split(f'<type name="{name}">')[1].split("</type>")[0]


def test_split_nominal_shares_the_parent_values(sample_config, mission):
    """Two variants of a rifle with nominal 7 and min 3 get 4 and 2 each, not 7 and 3."""
    preview = mod_autoconfig.build(sample_config, MOD, fetch_description=_no_workshop)
    assert preview.split == [
        {"parent": "VanillaRifle", "names": ["InventedRifle", "InventedRifle_Black"], "nominal": 4, "min": 2}
    ]
    for name in ("InventedRifle", "InventedRifle_Black"):
        block = _type_block(preview.xml, name)
        assert "<nominal>4</nominal>" in block and "<min>2</min>" in block


def test_split_keeps_a_spawning_item_at_nominal_one():
    from xml.etree import ElementTree as ET

    group = [ET.fromstring("<type name='A'><nominal>1</nominal><min>1</min></type>") for _ in range(5)]
    assert mod_autoconfig._split(group) == {"nominal": 1, "min": 1}
    zero = [ET.fromstring("<type name='B'><nominal>0</nominal><min>0</min></type>") for _ in range(2)]
    assert mod_autoconfig._split(zero) == {"nominal": 0, "min": 0}


def test_guess_category_and_starter_nominal_on_a_default_entry(sample_config, mission):
    """InventedBox has no known parent: CfgVehicles and the keyword "box" are
    no weapon, so it gets the item starter and no category; a class in
    CfgMagazines with no known parent is a magazine."""
    config = dict(CONFIG)
    config["CfgMagazines"] = {"Magazine_Base": {}, "InventedDrum": {"__parent__": "Magazine_Base", "scope": 2}}
    config["CfgVehicles"] = dict(CONFIG["CfgVehicles"], InventedTunaCan={"__parent__": "Inventory_Base", "scope": 2})
    _install_mod(sample_config.server_dir_path, config)
    preview = mod_autoconfig.build(sample_config, MOD, fetch_description=_no_workshop)
    guessed = {row["name"]: row for row in preview.guessed}
    assert guessed["InventedDrum"] == {"name": "InventedDrum", "category": "weapons", "nominal": 4, "min": 2}
    assert guessed["InventedTunaCan"] == {"name": "InventedTunaCan", "category": "food", "nominal": 3, "min": 1}
    assert guessed["InventedBox"] == {"name": "InventedBox", "nominal": 3, "min": 1}  # Inventory_Base is loot
    assert '<category name="food"' in _type_block(preview.xml, "InventedTunaCan")
    assert preview.zero_nominal == []


def test_options_off_leave_nominal_zero(sample_config, mission):
    preview = mod_autoconfig.build(sample_config, MOD, fetch_description=_no_workshop, options=PLAIN)
    assert preview.guessed == [] and preview.split == []
    assert preview.zero_nominal == ["InventedBox"]


def test_options_from_a_request_body():
    opts = mod_autoconfig.AutoConfigOptions.from_dict({"split_nominal": False, "other": 1})
    assert opts == mod_autoconfig.AutoConfigOptions(split_nominal=False)
    assert mod_autoconfig.AutoConfigOptions.from_dict(None) == mod_autoconfig.AutoConfigOptions()


def test_web_preview_takes_the_switches(app_and_config, sample_config, mission, monkeypatch):  # noqa: F811
    monkeypatch.setattr("app.modmgr.workshop_api.get_public_description", _no_workshop)
    with TestClient(app_and_config) as client:
        _login(client)
        on = client.post(f"/api/mods/{MOD}/xml/auto-config/preview").json()
        off = client.post(
            f"/api/mods/{MOD}/xml/auto-config/preview",
            json={"split_nominal": False, "guess_category": False, "starter_nominal": False},
        ).json()
    assert on["options"] == {"split_nominal": True, "guess_category": True, "starter_nominal": True}
    assert on["split"] and on["zero_nominal"] == []
    assert off["split"] == [] and off["zero_nominal"] == ["InventedBox"]


def test_category_guess_matches_whole_words_only():
    from app.ops.economy_analyzer import category_from_classname, class_words

    assert class_words("M134Minigun_Mag") == {"m", "134", "minigun", "mag"}
    assert category_from_classname("InventedTunaCan", whole_words=True) == "food"
    # Short keywords inside a longer word ("case", "fal", "map") are no match.
    for name in ("Showcase", "Waterfall", "Mapletree_Sign"):
        assert category_from_classname(name, whole_words=True) == "", name
    assert category_from_classname("Showcase") == "containers"  # the analyzer's own substring match is unchanged


def test_starter_nominal_skips_cars_buildings_and_unknown_bases(sample_config, mission):
    """CfgVehicles holds cars and buildings too: only a chain that leaves the
    mod at a loot base gets the starter, the rest keep nominal 0 and say why."""
    config = dict(CONFIG)
    config["CfgVehicles"] = dict(
        CONFIG["CfgVehicles"],
        InventedCar={"__parent__": "CarScript", "scope": 2},
        InventedShed_Base={"__parent__": "House", "scope": 0},
        InventedShed={"__parent__": "InventedShed_Base", "scope": 2},
    )
    _install_mod(sample_config.server_dir_path, config)
    preview = mod_autoconfig.build(sample_config, MOD, fetch_description=_no_workshop)
    guessed = {row["name"]: row for row in preview.guessed}
    assert guessed["InventedCar"] == {"name": "InventedCar", "not_loot": "CarScript"}  # no category, no nominal
    assert guessed["InventedShed"]["not_loot"] == "House"
    assert guessed["InventedBox"]["nominal"] == 3  # Inventory_Base is a loot base
    assert {"InventedCar", "InventedShed"} <= set(preview.zero_nominal)


def test_xml_status_flags_a_mod_with_no_item_classes(app_and_config, sample_config, mission):  # noqa: F811
    """@CF ships no XML and defines no item class. Its Auto configure button
    only learned that on the click, as a red error toast. xml-status now says
    so first, and the page disables the button with that sentence."""
    (sample_config.server_dir_path / "@CF" / "addons").mkdir(parents=True)
    ((sample_config.server_dir_path / "@CF" / "addons") / "cf.pbo").write_bytes(
        pbo_bytes({"config.bin": rap_bytes({"CfgPatches": {"CF": {}}})})
    )
    modlist.add(sample_config, "@CF", "1559212036")
    with TestClient(app_and_config) as client:
        _login(client)
        rows = client.get("/api/mods/xml-status").json()["mods"]
    assert rows["@CF"]["no_items"] is True
    assert "no_items" not in rows.get(MOD, {})


# ── Items that can never spawn (`missing_types`) ─────────────────────────

ITEM_NAMES = ["InventedBox", "InventedRifle", "InventedRifle_Black"]


def test_missing_types_names_the_loot_items_no_types_file_covers(sample_config, mission):
    # InventedAbstract (scope 0), InventedRifle_Base (a base by scope and name),
    # InventedLooseThing (no scope, unknown parent) and AlreadyThere are left out.
    assert mod_autoconfig.missing_types(sample_config) == {MOD: ITEM_NAMES}


def test_a_registered_custom_file_covers_items_and_an_unregistered_one_does_not(sample_config, mission):
    custom = mission / "custom"
    custom.mkdir()
    entries = "".join(f'<type name="{n}"><nominal>0</nominal></type>' for n in ITEM_NAMES)
    (custom / "loose.xml").write_text(f"<types>{entries}</types>")
    assert mod_autoconfig.missing_types(sample_config) == {MOD: ITEM_NAMES}

    (custom / "mine.xml").write_text(f"<types>{entries}</types>")
    (mission / "cfgeconomycore.xml").write_text(
        '<?xml version="1.0"?><economycore><classes/><defaults/>'
        '<ce folder="custom"><file name="mine.xml" type="types"/></ce></economycore>'
    )
    # nominal 0 is the admin's word that an item is not loot: covered
    assert mod_autoconfig.missing_types(sample_config) == {}


def test_bases_map_objects_and_debug_helpers_are_never_counted_or_written(sample_config, mission):
    config = {
        "CfgVehicles": {
            "Inventory_Base": {},
            "InventedThing_ColorBase": {"__parent__": "Inventory_Base", "scope": 2},
            "Land_Invented_Shed": {"__parent__": "Inventory_Base", "scope": 2},
            "Invented_Debug_Cube": {"__parent__": "Inventory_Base", "scope": 2},
            "InventedCup": {"__parent__": "Inventory_Base", "scope": 2},
        },
    }
    _install_mod(sample_config.server_dir_path, config)

    assert mod_autoconfig.missing_types(sample_config) == {MOD: ["InventedCup"]}
    preview = mod_autoconfig.build(sample_config, MOD, fetch_description=_no_workshop)
    assert preview.from_defaults == ["InventedCup"]


def test_an_item_copying_an_entry_with_nominal_zero_is_not_counted(sample_config, mission):
    (mission / "db" / "types.xml").write_text(STOCK_TYPES.replace("<nominal>7</nominal>", "<nominal>0</nominal>"))
    assert mod_autoconfig.missing_types(sample_config) == {MOD: ["InventedBox"]}


def test_the_merge_log_names_the_mod_and_the_fix(sample_config, mission):
    lines: list[str] = []
    mod_autoconfig.log_missing_types(sample_config, lines.append)

    assert len(lines) == 1
    assert lines[0].startswith(f"{MOD}: 3 items with no types entry never spawn")
    assert "zsm mods xml-autoconfig '@Invented Guns'" in lines[0]


def test_the_doctor_row_informs_until_the_items_have_entries(sample_config, mission):
    from app.commands import doctor

    # Info, never a warning: a trader-only item has no entry on purpose, and a
    # failed check would raise a panel notice for it.
    label, ok, detail = doctor._check_mod_loot(sample_config)
    assert (label, ok) == ("Mod loot", True)
    assert detail.startswith("Info:") and f"{MOD} (3)" in detail

    preview = mod_autoconfig.build(sample_config, MOD, fetch_description=_no_workshop)
    mod_autoconfig.apply(sample_config, preview)
    assert not doctor._check_mod_loot(sample_config)[2].startswith("Info:")


def test_xml_status_counts_items_that_never_spawn(app_and_config, sample_config, mission):  # noqa: F811
    """The Mods page offers Auto configure for a mod whose items have no types
    entry, even when the mod ships XML: `missing` says how many."""
    with TestClient(app_and_config) as client:
        _login(client)
        rows = client.get("/api/mods/xml-status").json()["mods"]
    assert rows[MOD]["missing"] == len(ITEM_NAMES)


# --- the loot budget (plans/96) --------------------------------------------------

LOOT_PROTO = """<prototype>
  <group name="Land_Barracks" lootmax="4">
    <usage name="Military"/>
    <container name="lootFloor">
      <category name="weapons"/>
      <point pos="1 0 1"/><point pos="2 0 1"/><point pos="3 0 1"/><point pos="4 0 1"/>
    </container>
  </group>
</prototype>
"""


@pytest.fixture()
def loot_mission(mission):
    """Two barracks: Military / weapons holds 8, so a 25 % budget is 2."""
    (mission / "mapgroupproto.xml").write_text(LOOT_PROTO)
    (mission / "mapgrouppos.xml").write_text(
        '<map><group name="Land_Barracks" pos="10 0 10"/><group name="Land_Barracks" pos="900 0 900"/></map>'
    )
    from app.maps import building_map, loot_map

    loot_map._cache.clear()
    building_map._cache.clear()
    return mission


def _rifles(xml: str) -> dict:
    import xml.etree.ElementTree as ET

    root = ET.fromstring(xml.split("?>", 1)[1])
    return {el.get("name"): int(el.findtext("nominal")) for el in root.iter("type") if "Rifle" in el.get("name")}


def test_the_preview_carries_the_balance_and_writes_nothing(sample_config, loot_mission):
    preview = mod_autoconfig.build(sample_config, MOD, fetch_description=_no_workshop)
    bal = preview.to_dict()["balance"]
    assert bal["settings"]["mode"] == "shared_budget" and bal["settings"]["percent"] == 25
    row = next(r for r in bal["rows"] if r["label"] == "Military / weapons")
    assert row["capacity"] == 8 and row["vanilla"] == 7 and row["before"] == 8
    assert _rifles(preview.base_xml) == {"InventedRifle": 4, "InventedRifle_Black": 4}
    assert _rifles(preview.xml) == {"InventedRifle": 1, "InventedRifle_Black": 1}
    assert {c["name"] for c in bal["changes"]} >= {"InventedRifle", "InventedRifle_Black"}
    assert xml_manual.load_files(manual_dir=sample_config.paths.custom_xml_dir) == []


def test_report_only_keeps_the_entries_and_lists_the_suggestion(sample_config, loot_mission):
    sample_config.loot_balance_scope = "report_only"
    preview = mod_autoconfig.build(sample_config, MOD, fetch_description=_no_workshop)
    assert _rifles(preview.xml) == {"InventedRifle": 4, "InventedRifle_Black": 4}
    assert preview.balance["changes"] and preview.balance["writes"] is False


def test_apply_records_the_written_hash_and_the_base(sample_config, loot_mission):
    from app.ops import loot_budget

    preview = mod_autoconfig.build(sample_config, MOD, fetch_description=_no_workshop)
    result = mod_autoconfig.apply(sample_config, preview)
    assert result["balanced"] >= 2
    manual = sample_config.paths.custom_xml_dir
    link = xml_manual.get_file(preview.file_id, manual_dir=manual)
    assert link["written_sha256"] == loot_budget.content_hash(preview.xml)
    base = loot_budget.load_base(manual_dir=manual)[preview.file_id]["entries"]
    assert base["InventedRifle"] == [4, 2]
    assert loot_budget.last_undo(manual_dir=manual)["files"] == {preview.file_id: None}


def test_undo_deletes_the_new_auto_file(sample_config, loot_mission):
    from app.ops import loot_budget

    preview = mod_autoconfig.build(sample_config, MOD, fetch_description=_no_workshop)
    mod_autoconfig.apply(sample_config, preview)
    assert loot_budget.undo_last(sample_config) == [preview.file_id]
    assert xml_manual.get_file(preview.file_id, manual_dir=sample_config.paths.custom_xml_dir) is None
    assert not (loot_mission / "custom" / f"user-{preview.file_id}.xml").exists()
    with pytest.raises(ValueError):
        loot_budget.undo_last(sample_config)


def test_no_undo_is_offered_once_the_auto_file_is_deleted(sample_config, loot_mission):
    """R89: after the admin deletes the auto file, Undo would change nothing."""
    from app.ops import loot_budget

    preview = mod_autoconfig.build(sample_config, MOD, fetch_description=_no_workshop)
    mod_autoconfig.apply(sample_config, preview)
    manual = sample_config.paths.custom_xml_dir
    assert loot_budget.last_undo(manual_dir=manual) is not None
    xml_manual.delete_file(preview.file_id, manual_dir=manual,
                           server_dir=sample_config.server_dir_path, mission=loot_mission.name)
    assert loot_budget.last_undo(manual_dir=manual) is None


def test_raise_vanilla_writes_its_own_file_and_keeps_the_mod(sample_config, loot_mission):
    from app.ops import loot_budget

    sample_config.loot_balance_scope = "raise_vanilla"
    preview = mod_autoconfig.build(sample_config, MOD, fetch_description=_no_workshop)
    assert _rifles(preview.xml) == {"InventedRifle": 4, "InventedRifle_Black": 4}
    mod_autoconfig.apply(sample_config, preview)
    raised = (loot_mission / "custom" / f"user-{loot_budget.VANILLA_FILE_ID}.xml").read_text()
    assert 'name="VanillaRifle"' in raised
    assert "<nominal>7</nominal>" in (loot_mission / "db" / "types.xml").read_text()


def test_one_question_guesses_rare_for_weapons_and_takes_an_answer(sample_config, loot_mission):
    sample_config.loot_questions = "one_question"
    preview = mod_autoconfig.build(sample_config, MOD, fetch_description=_no_workshop)
    assert preview.rarity == preview.rarity_guess == "rare"
    answered = mod_autoconfig.build(sample_config, MOD, fetch_description=_no_workshop,
                                    answers={"rarity": "common"})
    assert answered.rarity == "common" and answered.rarity_guess == "rare"


def test_guess_rarity():
    assert mod_autoconfig.guess_rarity(["weapon", "item"], ["weapons", "clothes"]) == "rare"
    assert mod_autoconfig.guess_rarity(["magazine", "magazine", "item"], []) == "uncommon"
    assert mod_autoconfig.guess_rarity(["item", "item", "item"], ["food", "explosives", "food"]) == "common"
    assert mod_autoconfig.guess_rarity(["item", "item"], ["food", "explosives"]) == "rare"  # a tie
    assert mod_autoconfig.guess_rarity(["item"], ["explosives"]) == "rare"


def test_a_stored_override_changes_this_mod_only(sample_config, loot_mission):
    from app.ops import loot_budget

    loot_budget.set_override(MOD, {"mode": "vanilla_density"}, manual_dir=sample_config.paths.custom_xml_dir)
    preview = mod_autoconfig.build(sample_config, MOD, fetch_description=_no_workshop)
    assert preview.balance["settings"]["mode"] == "vanilla_density"
    assert _rifles(preview.xml) == {"InventedRifle": 4, "InventedRifle_Black": 4}


def test_a_map_without_loot_files_skips_the_balance_and_says_why(sample_config, mission):
    preview = mod_autoconfig.build(sample_config, MOD, fetch_description=_no_workshop)
    assert preview.balance["problem"] == "no_mapgroupproto"
    assert preview.xml == preview.base_xml


def test_after_a_mod_change_the_rebalance_is_offered_or_applied(sample_config, loot_mission):
    from app.ops import loot_budget

    preview = mod_autoconfig.build(sample_config, MOD, fetch_description=_no_workshop)
    mod_autoconfig.apply(sample_config, preview)
    manual = sample_config.paths.custom_xml_dir
    # The barracks double: the budget grows, but a rebalance never scales up
    # past the base, and the file is already at its scaled values.
    lines: list[str] = []
    assert loot_budget.after_mod_change(sample_config, log=lines.append) is None
    # A third of the room goes: an offer, nothing written.
    (loot_mission / "mapgrouppos.xml").write_text('<map><group name="Land_Barracks" pos="10 0 10"/></map>')
    written = xml_manual.file_content_path(preview.file_id, manual_dir=manual).read_text()
    out = loot_budget.after_mod_change(sample_config, log=lines.append)
    assert out is None or "offer" in out
    assert xml_manual.file_content_path(preview.file_id, manual_dir=manual).read_text() == written


def test_web_loot_balance_status_apply_and_undo(app_and_config, sample_config, loot_mission, monkeypatch):  # noqa: F811
    from app.ops import loot_budget

    monkeypatch.setattr("app.modmgr.workshop_api.get_public_description", _no_workshop)
    with TestClient(app_and_config) as client:
        _login(client)
        assert client.get("/api/mods/loot-balance").json()["offer"] is None
        job = _poll_job(client, client.post(f"/api/mods/{MOD}/xml/auto-config").json()["job_id"])
        assert job["status"] == "success", job
        assert client.get("/api/mods/loot-balance").json()["undo"]["summary"] == f"Auto configure {MOD}"
        # The admin's edit: the offer lists it and leaves it alone.
        f = xml_manual.file_content_path("auto-invented-guns", manual_dir=sample_config.paths.custom_xml_dir)
        f.write_text(f.read_text().replace("<nominal>1</nominal>", "<nominal>9</nominal>"))
        status = client.get("/api/mods/loot-balance").json()
        offer = status["offer"]
        assert offer["edited"] == ["auto-invented-guns"]
        assert status["over"] == loot_budget.doctor_summary(sample_config)["over"]
        assert loot_budget.load_base(manual_dir=sample_config.paths.custom_xml_dir)
        resp = client.post("/api/mods/loot-balance/apply", json={"ticked": ["auto-invented-guns"]})
        assert resp.status_code == 200 and resp.json()["written"] == ["auto-invented-guns"]
        assert "<nominal>9</nominal>" not in f.read_text()
        assert client.post("/api/mods/loot-balance/undo").json()["files"] == ["auto-invented-guns"]
        assert "<nominal>9</nominal>" in f.read_text()
        assert client.post("/api/mods/loot-balance/undo").status_code == 400


def test_cli_prints_the_balance_and_rebalances(sample_config, loot_mission, monkeypatch):
    from click.testing import CliRunner

    from app.commands import mods as mods_cmd

    monkeypatch.setattr("app.modmgr.workshop_api.get_public_description", _no_workshop)
    monkeypatch.setattr(mods_cmd.DayzConfig, "load", classmethod(lambda cls, *a, **k: sample_config))
    runner = CliRunner()
    out = runner.invoke(mods_cmd.mods_group, ["xml-autoconfig", MOD, "--dry-run", "--budget", "40"])
    assert out.exit_code == 0, out.output
    assert "Loot balance: shared_budget, 40 %" in out.output and "Military / weapons: 8 points" in out.output
    assert "rows overlap" in out.output
    assert xml_manual.load_files(manual_dir=sample_config.paths.custom_xml_dir) == []

    assert runner.invoke(mods_cmd.mods_group, ["xml-autoconfig", MOD]).exit_code == 0
    out = runner.invoke(mods_cmd.mods_group, ["xml-rebalance", "--dry-run"])
    assert out.exit_code == 0 and "Nothing to rescale." in out.output
    out = runner.invoke(mods_cmd.mods_group, ["xml-rebalance", "--undo"])
    assert out.exit_code == 0 and "auto-invented-guns" in out.output


# ── Saved answers (plans/96 decision 19 follow-up, 2026-12-11) ───────────


def test_with_answers_keeps_only_given_answers():
    from app.ops import loot_budget

    assert loot_budget.with_answers({"percent": "40"}, {"rarity": "rare", "weights": {}}) == {
        "percent": "40", "rarity": "rare",
    }
    assert loot_budget.with_answers(None, None) == {}


def test_web_save_override_keeps_the_answers_and_reads_them_back(app_and_config, sample_config, loot_mission, monkeypatch):  # noqa: F811
    from app.ops import loot_budget

    monkeypatch.setattr("app.modmgr.workshop_api.get_public_description", _no_workshop)
    sample_config.loot_questions = "one_question"
    manual = sample_config.paths.custom_xml_dir
    with TestClient(app_and_config) as client:
        _login(client)
        resp = client.post(f"/api/mods/{MOD}/xml/auto-config/preview", json={
            "override": {"percent": "40"}, "answers": {"rarity": "uncommon", "weights": {"weapons": 0.5}},
            "save_override": True,
        })
        assert resp.status_code == 200, resp.text
        assert loot_budget.override_for(MOD, manual_dir=manual) == {
            "percent": "40", "rarity": "uncommon", "weights": {"weapons": 0.5},
        }
        # The next preview starts from the saved answer.
        again = client.post(f"/api/mods/{MOD}/xml/auto-config/preview", json={}).json()
        assert again["rarity"] == "uncommon" and again["stored_override"]["rarity"] == "uncommon"


def test_cli_save_override_keeps_the_rarity_and_an_earlier_answer(sample_config, loot_mission, monkeypatch):
    from click.testing import CliRunner

    from app.commands import mods as mods_cmd
    from app.ops import loot_budget

    monkeypatch.setattr("app.modmgr.workshop_api.get_public_description", _no_workshop)
    monkeypatch.setattr(mods_cmd.DayzConfig, "load", classmethod(lambda cls, *a, **k: sample_config))
    manual = sample_config.paths.custom_xml_dir
    loot_budget.set_override(MOD, {"weights": {"weapons": 0.5}}, manual_dir=manual)
    out = CliRunner().invoke(mods_cmd.mods_group, [
        "xml-autoconfig", MOD, "--dry-run", "--budget", "40", "--rarity", "rare", "--save-override",
    ])
    assert out.exit_code == 0, out.output
    assert loot_budget.override_for(MOD, manual_dir=manual) == {
        "percent": "40", "rarity": "rare", "weights": {"weapons": 0.5},
    }
    # Under the automatic questions setting the saved rarity stays but is not used.
    assert mod_autoconfig.build(sample_config, MOD, fetch_description=_no_workshop).rarity == ""


# ── Reset to Settings (2026-12-11) ───────────────────────────────────────


def test_clear_override_removes_the_whole_entry_by_name_or_workshop_id(tmp_path):
    from app.ops import loot_budget

    loot_budget.set_override("@Fox", {"percent": "40", "rarity": "rare"}, manual_dir=tmp_path)
    loot_budget.set_override("123456", {"mode": "per_mod"}, manual_dir=tmp_path)
    assert loot_budget.clear_override("@Fox", manual_dir=tmp_path) is True
    assert loot_budget.clear_override("@Wolf", "123456", manual_dir=tmp_path) is True
    assert loot_budget.load_overrides(manual_dir=tmp_path) == {}
    assert loot_budget.clear_override("@Fox", manual_dir=tmp_path) is False
    (tmp_path / loot_budget.OVERRIDES_FILE).write_text("{ broken")
    with pytest.raises(loot_budget.OverridesError):
        loot_budget.clear_override("@Fox", manual_dir=tmp_path)
    assert (tmp_path / loot_budget.OVERRIDES_FILE).read_text() == "{ broken"


def test_web_reset_to_settings_removes_the_override(app_and_config, sample_config, loot_mission, monkeypatch):  # noqa: F811
    from app.ops import loot_budget

    monkeypatch.setattr("app.modmgr.workshop_api.get_public_description", _no_workshop)
    manual = sample_config.paths.custom_xml_dir
    loot_budget.set_override(MOD, {"mode": "vanilla_density", "rarity": "rare"}, manual_dir=manual)
    with TestClient(app_and_config) as client:
        _login(client)
        resp = client.delete(f"/api/mods/{MOD}/xml/auto-config/override")
        assert resp.status_code == 200 and resp.json() == {"removed": True}
        assert loot_budget.override_for(MOD, manual_dir=manual) == {}
        # The dialog's next preview is built from Settings.
        preview = client.post(f"/api/mods/{MOD}/xml/auto-config/preview", json={}).json()
        assert preview["stored_override"] == {} and preview["balance"]["settings"]["mode"] == "shared_budget"
        assert client.delete("/api/mods/@NotListed/xml/auto-config/override").status_code in (400, 404)


def test_cli_clear_override(sample_config, loot_mission, monkeypatch):
    from click.testing import CliRunner

    from app.commands import mods as mods_cmd
    from app.ops import loot_budget

    monkeypatch.setattr(mods_cmd.DayzConfig, "load", classmethod(lambda cls, *a, **k: sample_config))
    manual = sample_config.paths.custom_xml_dir
    loot_budget.set_override(MOD, {"percent": "40", "rarity": "rare"}, manual_dir=manual)
    runner = CliRunner()
    both = runner.invoke(mods_cmd.mods_group, ["xml-autoconfig", MOD, "--clear-override", "--save-override"])
    assert both.exit_code != 0 and loot_budget.override_for(MOD, manual_dir=manual)
    out = runner.invoke(mods_cmd.mods_group, ["xml-autoconfig", MOD, "--clear-override"])
    assert out.exit_code == 0, out.output
    assert "uses Settings again" in out.output and loot_budget.override_for(MOD, manual_dir=manual) == {}
    assert xml_manual.load_files(manual_dir=manual) == []  # no entries written
    again = runner.invoke(mods_cmd.mods_group, ["xml-autoconfig", MOD, "--clear-override"])
    assert again.exit_code == 0 and "has no saved override" in again.output

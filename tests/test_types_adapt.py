"""A mod's types fitted to a map without usage flags (app/xml/types_adapt.py).

Every file here is invented in the shape of a mission's limits and a mod's
types, never copied from Bohemia, Namalsk or a mod.
"""

from __future__ import annotations

from pathlib import Path

from app.xml import types_adapt
from app.xml.xml_economy import merge_economy_core
from tests.conftest import manual_dir

ECONOMYCORE = """<?xml version="1.0" encoding="UTF-8" standalone="yes" ?>
<economycore>
\t<classes>
\t\t<rootclass name="Inventory_Base" />
\t</classes>
\t<ce folder="db">
\t\t<file name="types.xml" type="types" />
\t</ce>
</economycore>
"""

# A Namalsk-shaped map: tags and tiers, no usage flag.
TAG_LIMITS = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<lists>
\t<categories><category name="containers" /></categories>
\t<tags><tag name="military" /><tag name="civilian" /><tag name="industrial" /></tags>
\t<usageflags></usageflags>
\t<valueflags><value name="Tier1"/><value name="Tier2"/></valueflags>
</lists>
"""
TAG_LIMITS_USER = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<user_lists>
\t<usageflags />
\t<valueflags><user name="Tier12"><value name="Tier1" /><value name="Tier2" /></user></valueflags>
</user_lists>
"""
# A Chernarus-shaped map: usage flags.
USAGE_LIMITS = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<lists>
\t<categories><category name="containers" /></categories>
\t<tags><tag name="shelves" /></tags>
\t<usageflags><usage name="Military" /><usage name="Town" /></usageflags>
\t<valueflags><value name="Tier1"/></valueflags>
</lists>
"""

MOD_TYPES = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<types>
\t<!-- a mod's own comment -->
\t<type name="InventedPouch">
\t\t<nominal>4</nominal>
\t\t<category name="containers"/>
\t\t<tag name="shelves"/>
\t\t<usage name="Military"/>
\t\t<value name="Tier1"/>
\t\t<value name="Tier9"/>
\t</type>
\t<type name="InventedSack">
\t\t<nominal>2</nominal>
\t\t<usage name="Town"/>
\t\t<usage name="Village"/>
\t\t<value user="Tier12"/>
\t</type>
\t<type name="InventedPlain">
\t\t<nominal>1</nominal>
\t\t<usage />
\t</type>
</types>
"""


def _mission(server_dir: Path, name: str, limits: str, user: str | None = None) -> Path:
    mission = server_dir / "mpmissions" / name
    (mission / "db").mkdir(parents=True)
    (mission / "db" / "types.xml").write_text("<types></types>\n")
    (mission / "cfgeconomycore.xml").write_text(ECONOMYCORE)
    (mission / "cfglimitsdefinition.xml").write_text(limits)
    if user is not None:
        (mission / "cfglimitsdefinitionuser.xml").write_text(user)
    return mission


def _mod(server_dir: Path) -> Path:
    mod = server_dir / "@InventedMod"
    mod.mkdir()
    path = mod / "types.xml"
    path.write_text(MOD_TYPES)
    return path


def _entries(path: Path) -> dict[str, list[tuple[str, str]]]:
    from app.xml.xml_utils import load_xml

    out = {}
    for entry in load_xml(path).getroot().iter("type"):
        out[entry.get("name")] = sorted(
            (child.tag, child.get("name") or child.get("user") or "")
            for child in entry if child.tag in ("tag", "usage", "value")
        )
    return out


def test_a_map_without_usage_flags_gets_the_copy_fitted(tmp_server_dir):
    mission = _mission(tmp_server_dir, "hardcore.invented", TAG_LIMITS, TAG_LIMITS_USER)
    source = _mod(tmp_server_dir)
    lines: list[str] = []

    merge_economy_core(tmp_server_dir, mission.name, manual_dir=manual_dir(), log=lines.append)

    copy = mission / "custom" / "inventedmod-types.xml"
    assert _entries(copy) == {
        # usage Military became the map's tag, shelves and Tier9 are not the map's
        "InventedPouch": [("tag", "military"), ("value", "Tier1")],
        # Town and Village both mean civilian; a user group the map has stays
        "InventedSack": [("tag", "civilian"), ("value", "Tier12")],
        "InventedPlain": [("usage", "")],
    }
    assert "a mod's own comment" in copy.read_text()
    assert source.read_text() == MOD_TYPES  # the mod's file is never touched
    assert any("Fitted 2 entries" in line for line in lines)


def test_a_map_with_usage_flags_gets_the_copy_as_shipped(tmp_server_dir):
    mission = _mission(tmp_server_dir, "dayzOffline.invented", USAGE_LIMITS)
    _mod(tmp_server_dir)
    lines: list[str] = []

    merge_economy_core(tmp_server_dir, mission.name, manual_dir=manual_dir(), log=lines.append)

    assert (mission / "custom" / "inventedmod-types.xml").read_text() == MOD_TYPES
    assert not any("Fitted" in line for line in lines)


def test_a_manual_types_file_is_fitted_too_and_its_store_copy_kept(tmp_server_dir):
    from app.xml import xml_manual

    mission = _mission(tmp_server_dir, "hardcore.invented", TAG_LIMITS, TAG_LIMITS_USER)
    xml_manual.create_file("invented", "types", MOD_TYPES, manual_dir=manual_dir())

    merge_economy_core(tmp_server_dir, mission.name, manual_dir=manual_dir())

    assert _entries(mission / "custom" / "user-invented.xml")["InventedPouch"] == [
        ("tag", "military"), ("value", "Tier1"),
    ]
    stored = xml_manual.file_content_path("invented", manual_dir=manual_dir())
    assert 'usage name="Military"' in stored.read_text()


def test_no_limits_file_means_nothing_known_and_nothing_rewritten(tmp_path):
    assert types_adapt.map_flags(tmp_path) is None
    copy = tmp_path / "types.xml"
    copy.write_text(MOD_TYPES)
    assert types_adapt.fit_types_copy(copy, None) == []
    assert copy.read_text() == MOD_TYPES


def test_an_unreadable_limits_file_means_nothing_known(tmp_path):
    (tmp_path / "cfglimitsdefinition.xml").write_text("<lists><tags>")
    assert types_adapt.map_flags(tmp_path) is None

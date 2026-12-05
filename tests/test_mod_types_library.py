"""Zedstead's types for a mod that ships none (`mod_autoconfig.ensure_library_files`)."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.modmgr import modlist
from app.ops import mod_autoconfig
from app.xml import xml_manual
from app.xml.xml_utils import load_xml

INVENTED_ID = "1234567890"
LIBRARY_TYPES = """<?xml version="1.0" encoding="UTF-8" standalone="yes" ?>
<types>
\t<type name="InventedBag">
\t\t<nominal>2</nominal>
\t\t<usage name="Military"/>
\t</type>
</types>
"""


@pytest.fixture()
def library(tmp_path, monkeypatch) -> Path:
    folder = tmp_path / "mod_types"
    folder.mkdir()
    (folder / f"{INVENTED_ID}.xml").write_text(LIBRARY_TYPES)
    monkeypatch.setattr(mod_autoconfig, "LIBRARY_DIR", folder)
    return folder


def _store(config) -> Path:
    return config.paths.custom_xml_dir


def test_an_installed_mod_gets_its_file_once(sample_config, library):
    modlist.add(sample_config, "@InventedBags", INVENTED_ID)

    assert mod_autoconfig.ensure_library_files(sample_config) == ["auto-inventedbags"]
    link = xml_manual.get_file("auto-inventedbags", manual_dir=_store(sample_config))
    assert link["mod"] == "@InventedBags" and link["kind"] == "types"
    assert mod_autoconfig.ensure_library_files(sample_config) == []


def test_a_deleted_file_stays_deleted(sample_config, library):
    modlist.add(sample_config, "@InventedBags", INVENTED_ID)
    mod_autoconfig.ensure_library_files(sample_config)
    xml_manual.delete_file("auto-inventedbags", manual_dir=_store(sample_config))

    assert mod_autoconfig.ensure_library_files(sample_config) == []
    assert xml_manual.get_file("auto-inventedbags", manual_dir=_store(sample_config)) is None


def test_the_admins_own_manual_file_wins(sample_config, library):
    modlist.add(sample_config, "@InventedBags", INVENTED_ID)
    xml_manual.create_file("mine", "types", LIBRARY_TYPES, manual_dir=_store(sample_config), mod=INVENTED_ID)

    assert mod_autoconfig.ensure_library_files(sample_config) == []


def test_a_mod_without_a_library_file_gets_nothing(sample_config, library):
    modlist.add(sample_config, "@Other", "999")
    assert mod_autoconfig.ensure_library_files(sample_config) == []
    assert not (_store(sample_config) / "library-applied.json").exists()


def test_an_unreadable_record_creates_nothing(sample_config, library):
    modlist.add(sample_config, "@InventedBags", INVENTED_ID)
    store = _store(sample_config)
    store.mkdir(parents=True, exist_ok=True)
    (store / "library-applied.json").write_text("{not json")

    assert mod_autoconfig.ensure_library_files(sample_config) == []


@pytest.mark.parametrize("path", sorted(mod_autoconfig.LIBRARY_DIR.glob("*.xml")), ids=lambda p: p.name)
def test_every_shipped_library_file_is_a_types_file_for_one_workshop_id(path):
    assert path.stem.isdigit()
    root = load_xml(path).getroot()
    assert root.tag == "types"
    names = [entry.get("name") for entry in root.iter("type")]
    assert names and len(names) == len(set(names))
    # Bohemia's style, so a map with usage flags takes it as written
    assert all(entry.find("usage") is not None for entry in root.iter("type"))

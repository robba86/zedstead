"""Zedstead's types for a mod that ships none (`mod_autoconfig.ensure_library_files`).

Since plans/96 the file is offered, and added at once only with loot_insight
apply_and_notify and a person present (decision 12)."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.modmgr import mod_sources, modlist
from app.ops import mod_autoconfig
from app.xml import xml_manual
from app.xml.xml_utils import load_xml
from tests.test_web_mods import app_and_config  # noqa: F401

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
    monkeypatch.setattr(mod_sources, "LIBRARY_DIR", folder)
    return folder


@pytest.fixture()
def notify(sample_config):
    """loot_insight apply_and_notify: the library file is added at once."""
    sample_config.loot_insight = "apply_and_notify"
    return sample_config


def _store(config) -> Path:
    return config.paths.custom_xml_dir


def test_an_installed_mod_gets_its_file_once(sample_config, library, notify):
    modlist.add(sample_config, "@InventedBags", INVENTED_ID)

    assert mod_autoconfig.ensure_library_files(sample_config) == ["auto-inventedbags"]
    link = xml_manual.get_file("auto-inventedbags", manual_dir=_store(sample_config))
    assert link["mod"] == "@InventedBags" and link["kind"] == "types"
    assert mod_autoconfig.ensure_library_files(sample_config) == []


def test_a_deleted_file_stays_deleted(sample_config, library, notify):
    modlist.add(sample_config, "@InventedBags", INVENTED_ID)
    mod_autoconfig.ensure_library_files(sample_config)
    xml_manual.delete_file("auto-inventedbags", manual_dir=_store(sample_config))

    assert mod_autoconfig.ensure_library_files(sample_config) == []
    assert xml_manual.get_file("auto-inventedbags", manual_dir=_store(sample_config)) is None


def test_the_admins_own_manual_file_wins(sample_config, library, notify):
    modlist.add(sample_config, "@InventedBags", INVENTED_ID)
    xml_manual.create_file("mine", "types", LIBRARY_TYPES, manual_dir=_store(sample_config), mod=INVENTED_ID)

    assert mod_autoconfig.ensure_library_files(sample_config) == []


def test_a_mod_without_a_library_file_gets_nothing(sample_config, library):
    modlist.add(sample_config, "@Other", "999")
    assert mod_autoconfig.ensure_library_files(sample_config) == []
    assert not (_store(sample_config) / "library-applied.json").exists()


def test_an_unreadable_record_creates_nothing(sample_config, library, notify):
    modlist.add(sample_config, "@InventedBags", INVENTED_ID)
    store = _store(sample_config)
    store.mkdir(parents=True, exist_ok=True)
    (store / "library-applied.json").write_text("{not json")

    assert mod_autoconfig.ensure_library_files(sample_config) == []


@pytest.mark.parametrize("path", sorted(mod_sources.LIBRARY_DIR.glob("*.xml")), ids=lambda p: p.name)
def test_every_shipped_library_file_is_a_types_file_for_one_workshop_id(path):
    assert path.stem.isdigit()
    root = load_xml(path).getroot()
    assert root.tag == "types"
    names = [entry.get("name") for entry in root.iter("type")]
    assert names and len(names) == len(set(names))
    # Bohemia's style, so a map with usage flags takes it as written
    assert all(entry.find("usage") is not None for entry in root.iter("type"))


# --- the offer (plans/96 decision 12) -------------------------------------------


def test_with_preview_the_file_is_only_offered(sample_config, library):
    modlist.add(sample_config, "@InventedBags", INVENTED_ID)
    lines: list[str] = []
    assert mod_autoconfig.ensure_library_files(sample_config, log=lines.append) == []
    assert xml_manual.get_file("auto-inventedbags", manual_dir=_store(sample_config)) is None
    assert "Nothing was added" in lines[0] and f"--add {INVENTED_ID}" in lines[0]
    assert mod_autoconfig.library_offers(sample_config) == [
        {"mod": "@InventedBags", "workshop_id": INVENTED_ID, "file_id": "auto-inventedbags"}]


def test_an_unattended_run_adds_nothing_even_with_apply_and_notify(sample_config, library, notify):
    modlist.add(sample_config, "@InventedBags", INVENTED_ID)
    assert mod_autoconfig.ensure_library_files(sample_config, unattended=True) == []
    assert xml_manual.get_file("auto-inventedbags", manual_dir=_store(sample_config)) is None


def test_an_accepted_offer_is_added_once(sample_config, library):
    modlist.add(sample_config, "@InventedBags", INVENTED_ID)
    assert mod_autoconfig.add_library_file(sample_config, INVENTED_ID) == "auto-inventedbags"
    assert mod_autoconfig.library_offers(sample_config) == []
    with pytest.raises(mod_autoconfig.AutoConfigError):
        mod_autoconfig.add_library_file(sample_config, INVENTED_ID)


def test_a_declined_offer_stays_declined(sample_config, library, notify):
    modlist.add(sample_config, "@InventedBags", INVENTED_ID)
    mod_autoconfig.decline_library_file(sample_config, INVENTED_ID)
    assert mod_autoconfig.library_offers(sample_config) == []
    assert mod_autoconfig.ensure_library_files(sample_config) == []
    assert xml_manual.get_file("auto-inventedbags", manual_dir=_store(sample_config)) is None


def test_the_offer_preview_shows_the_xml_and_says_why_it_has_no_rows(sample_config, library, tmp_mission_dir):
    modlist.add(sample_config, "@InventedBags", INVENTED_ID)
    preview = mod_autoconfig.library_preview(sample_config, INVENTED_ID)
    assert "InventedBag" in preview["xml"] and preview["problem"] == "no_mapgroupproto"


def test_web_offer_accept_and_decline(app_and_config, sample_config, library, tmp_mission_dir):  # noqa: F811
    from fastapi.testclient import TestClient

    from tests.test_web_mods import _login

    modlist.add(sample_config, "@InventedBags", INVENTED_ID)
    with TestClient(app_and_config) as client:
        _login(client)
        body = client.get("/api/mods/loot-balance").json()
        assert [o["workshop_id"] for o in body["library"]] == [INVENTED_ID]
        assert client.post("/api/mods/loot-balance/library", json={"workshop_id": "1", "accept": True}).status_code == 400
        resp = client.post("/api/mods/loot-balance/library", json={"workshop_id": INVENTED_ID, "accept": True})
        assert resp.status_code == 200 and resp.json()["file_id"] == "auto-inventedbags"
        assert client.get("/api/mods/loot-balance").json()["library"] == []
        assert client.post("/api/mods/loot-balance/undo").json()["files"] == ["auto-inventedbags"]


def test_cli_lists_and_declines(sample_config, library, monkeypatch):
    from click.testing import CliRunner

    from app.commands import mods as mods_cmd

    monkeypatch.setattr(mods_cmd.DayzConfig, "load", classmethod(lambda cls, *a, **k: sample_config))
    modlist.add(sample_config, "@InventedBags", INVENTED_ID)
    runner = CliRunner()
    out = runner.invoke(mods_cmd.mods_group, ["xml-library"])
    assert out.exit_code == 0 and "@InventedBags (1234567890)" in out.output
    assert runner.invoke(mods_cmd.mods_group, ["xml-library", "--decline", INVENTED_ID]).exit_code == 0
    assert "No offer" in runner.invoke(mods_cmd.mods_group, ["xml-library"]).output

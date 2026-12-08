"""The one source registry of a mod's files (plans/96 step 5): app/modmgr/mod_sources.py."""

from __future__ import annotations

import inspect

from app.modmgr import mod_sources
from app.modmgr.recommended_mods import TOXICZONE, TRADERPLUS
from app.traderplus import upstream_defaults


def test_every_known_mod_has_one_entry():
    sources = mod_sources.sources()
    assert sources[TRADERPLUS].kind == mod_sources.REPO and sources[TRADERPLUS].repo.name == "TheDmitri/TraderPlusV1"
    assert sources[TOXICZONE].restore == (
        "Xmls & Trader & Tools/types.xml", "Xmls & Trader & Tools/Trader.txt")
    bundled = [s for s in sources.values() if s.kind == mod_sources.BUNDLED]
    assert bundled and all(mod_sources.library_file(s.workshop_id) for s in bundled)


def test_the_transport_reads_the_registry():
    assert upstream_defaults.TRADERPLUS is mod_sources.TRADERPLUS_REPO
    assert upstream_defaults.UPSTREAM_URL == "https://github.com/TheDmitri/TraderPlusV1"
    assert upstream_defaults.CONFIG_FOLDER == mod_sources.TRADERPLUS_CONFIG_FOLDER
    files = upstream_defaults._mod_files()
    assert set(files) == {TOXICZONE} and files[TOXICZONE].repo is mod_sources.TOXICZONE_REPO


def test_no_url_comes_from_input():
    # Every URL is built from the fixed repository names in the module.
    for src in mod_sources.sources().values():
        if src.repo is not None:
            assert src.repo.raw_base.startswith("https://raw.githubusercontent.com/TheDmitri/")
            assert src.repo.tree_url.startswith("https://api.github.com/repos/TheDmitri/")
    assert "description" not in inspect.getsource(mod_sources).split('"""', 2)[2]


def test_a_library_file_needs_a_numeric_id():
    assert mod_sources.library_file("../etc") is None
    assert mod_sources.source_for("not-there") is None

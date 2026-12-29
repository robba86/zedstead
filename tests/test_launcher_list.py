"""The mod list import (a DayZ Launcher export or name, id lines): the parser, `zsm mods import` and
`POST /api/mods/launcher-list` (app/modmgr/launcher_list.py)."""

from __future__ import annotations

import pytest
from click.testing import CliRunner
from fastapi.testclient import TestClient

from app.modmgr import launcher_list, modlist
from tests.conftest import write_test_mods

PASSWORD = "testpass123"


def _row(name: str, href: str | None, source: str = "steam") -> str:
    link = f'<a href="{href}" data-type="Link">{href}</a>' if href else ""
    return (
        '<tr data-type="ModContainer">'
        f'<td data-type="DisplayName">{name}</td>'
        f'<td><span class="from-{source}">{source}</span></td>'
        f"<td>{link}</td></tr>"
    )


def _list(*rows: str) -> str:
    """An invented list in the shape the Launcher exports."""
    return (
        '<?xml version="1.0" encoding="utf-8"?><html><head>'
        '<meta name="dayz:Type" content="list" /><title>DayZ Mods</title></head>'
        '<body><div class="mod-list"><table>' + "".join(rows) + "</table></div></body></html>"
    )


WS = "http://steamcommunity.com/sharedfiles/filedetails/?id="

SAMPLE = _list(
    _row("Alpha Kit", WS + "1000000001"),
    _row("Beta  &amp; Co", WS + "1000000002"),
    _row("My Local Thing", None, source="local"),
    _row("Alpha Kit again", WS + "1000000001"),
    _row("bad;name", "https://steamcommunity.com/sharedfiles/filedetails/?foo=1&id=1000000003"),
)


def test_parse_reads_names_and_ids_in_order():
    parsed = launcher_list.parse(SAMPLE)
    assert [m.workshop_id for m in parsed.mods] == ["1000000001", "1000000002", "1000000003"]
    assert [m.name for m in parsed.mods] == ["@Alpha Kit", "@Beta & Co", None]
    assert parsed.skipped == ["My Local Thing"]
    assert parsed.id_names() == {"1000000001": "@Alpha Kit", "1000000002": "@Beta & Co"}


def test_parse_refuses_a_file_with_no_mods():
    with pytest.raises(launcher_list.LauncherListError):
        launcher_list.parse("<html><body><table></table></body></html>")


def test_parse_ignores_an_id_that_is_not_ascii_digits():
    parsed = launcher_list.parse(_list(_row("Odd", WS + "１２３")))
    assert parsed.mods == [] and parsed.skipped == ["Odd"]


def test_decode_takes_a_bom_and_refuses_binary():
    assert launcher_list.decode("﻿<html>".encode()) == "<html>"
    with pytest.raises(launcher_list.LauncherListError):
        launcher_list.decode(b"\xff\xfe\x00bad")


def test_parse_reads_name_and_id_lines():
    text = (
        "name,id\n"
        "Alpha Kit, 1000000001\n"
        "\n"
        "# a comment\n"
        '"Beta, the sequel"; 1000000002\n'
        "Gamma\thttps://steamcommunity.com/sharedfiles/filedetails/?id=1000000003\n"
        "1000000004\n"
        "Broken, not-a-number\n"
        "Alpha again, 1000000001\n"
    )
    parsed = launcher_list.parse(text)
    assert [(m.workshop_id, m.name) for m in parsed.mods] == [
        ("1000000001", "@Alpha Kit"),
        ("1000000002", "@Beta, the sequel"),
        ("1000000003", "@Gamma"),
        ("1000000004", None),
    ]
    assert parsed.skipped == ["Broken"]


def test_a_header_after_comment_lines_is_left_out():
    parsed = launcher_list.parse("# my server\n\n# second comment\nname,workshop_id\nAlpha, 1000000001\n")
    assert [m.workshop_id for m in parsed.mods] == ["1000000001"]
    assert parsed.skipped == []


def test_only_the_first_content_line_can_be_a_header():
    parsed = launcher_list.parse("Alpha, 1000000001\nname,workshop_id\n")
    assert parsed.skipped == ["name"]


def test_an_html_page_without_launcher_rows_is_not_read_as_text():
    with pytest.raises(launcher_list.LauncherListError):
        launcher_list.parse("<html><body>Alpha, 1000000001</body></html>")


# ── zsm mods import ──────────────────────────────────────────────────


def _run_import(sample_config, tmp_path, monkeypatch, *args):
    from app.commands import mods as mods_cmd

    path = tmp_path / "list.html"
    path.write_text(SAMPLE, encoding="utf-8")
    monkeypatch.setattr(mods_cmd.DayzConfig, "load", classmethod(lambda cls, *a, **k: sample_config))
    return CliRunner().invoke(mods_cmd.mods_group, ["import", str(path), *args])


def test_cli_import_adds_the_new_mods_only(sample_config, tmp_path, monkeypatch):
    write_test_mods(sample_config, ["@Alpha Kit"])
    modlist.remember_id(sample_config, "@Alpha Kit", "1000000001")

    result = _run_import(sample_config, tmp_path, monkeypatch)

    assert result.exit_code == 0, result.output
    assert modlist.installed(sample_config) == ["@Alpha Kit", "@Beta & Co", "@1000000003"]
    assert modlist.workshop_ids(sample_config)["@Beta & Co"] == "1000000002"
    assert "Skipped My Local Thing" in result.output
    assert "2 of 3 mod(s) added" in result.output


def test_cli_import_install_downloads_and_copies(sample_config, tmp_path, monkeypatch):
    from app.commands import mods as mods_cmd

    calls = []
    monkeypatch.setattr(mods_cmd, "_download_mods", lambda config: calls.append("download"))
    monkeypatch.setattr(mods_cmd, "_copy_mods_to_server", lambda config: calls.append("copy"))

    result = _run_import(sample_config, tmp_path, monkeypatch, "--install")

    assert result.exit_code == 0, result.output
    assert calls == ["download", "copy"]


# ── POST /api/mods/launcher-list ─────────────────────────────────────


@pytest.fixture()
def client(sample_config):
    from app.web import server
    from app.web.auth import hash_password

    sample_config.web_password_hash = hash_password(PASSWORD)
    tclient = TestClient(server.create_app(sample_config))
    tclient.post("/api/auth/login", json={"password": PASSWORD})
    return tclient


def test_web_reads_the_list_and_marks_installed(client, sample_config):
    write_test_mods(sample_config, ["@Alpha Kit"])
    modlist.remember_id(sample_config, "@Alpha Kit", "1000000001")

    resp = client.post("/api/mods/launcher-list", content=SAMPLE.encode())

    assert resp.status_code == 200
    body = resp.json()
    assert [(m["id"], m["name"], m["installed"]) for m in body["mods"]] == [
        ("1000000001", "@Alpha Kit", True),
        ("1000000002", "@Beta & Co", False),
        ("1000000003", None, False),
    ]
    assert body["skipped"] == ["My Local Thing"]
    assert modlist.installed(sample_config) == ["@Alpha Kit"]  # reading changes nothing


def test_web_refuses_a_file_that_is_not_a_list(client):
    resp = client.post("/api/mods/launcher-list", content=b"<html>nothing</html>")
    assert resp.status_code == 400
    assert "Export to file" in resp.json()["detail"]


def test_web_reads_a_text_list(client):
    resp = client.post("/api/mods/launcher-list", content=b"Alpha Kit, 1000000001\n")
    assert resp.status_code == 200
    assert [(m["id"], m["name"]) for m in resp.json()["mods"]] == [("1000000001", "@Alpha Kit")]


def test_web_refuses_a_list_past_the_cap(client, monkeypatch):
    monkeypatch.setattr(launcher_list, "MAX_LIST_BYTES", 100)
    resp = client.post("/api/mods/launcher-list", content=SAMPLE.encode())
    assert resp.status_code == 413

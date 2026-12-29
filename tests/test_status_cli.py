"""Tests for `zsm status` — live .RPT tail."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

from click.testing import CliRunner

from app.commands.status import status_cmd
from app.shared.config import DayzConfig


def test_status_missing_profiles_dir_exits(tmp_path: Path):
    cfg = DayzConfig(server_dir=str(tmp_path), profiles_path="profiles")
    runner = CliRunner()
    with patch("app.commands.status.DayzConfig.load", return_value=cfg):
        result = runner.invoke(status_cmd, [])
    assert result.exit_code == 1
    assert "Profiles directory not found" in result.output


def test_status_tail_writes_existing_lines_then_exits_on_ctrl_c(tmp_path: Path):
    profiles = tmp_path / "profiles"
    profiles.mkdir()
    rpt = profiles / "session.RPT"
    rpt.write_text("first line\nsecond line\n", encoding="utf-8")

    cfg = DayzConfig(server_dir=str(tmp_path), profiles_path="profiles")
    runner = CliRunner()

    # Make the tail loop raise KeyboardInterrupt the first time it sleeps.
    with patch("app.commands.status.DayzConfig.load", return_value=cfg), \
         patch("app.commands.status.time.sleep", side_effect=KeyboardInterrupt):
        result = runner.invoke(status_cmd, [])

    assert result.exit_code == 0, result.output
    assert "first line" in result.output
    assert "second line" in result.output


def test_status_waits_for_rpt_when_none_present(tmp_path: Path):
    """No .RPT yet — should print the waiting message and exit cleanly on Ctrl+C."""
    profiles = tmp_path / "profiles"
    profiles.mkdir()

    cfg = DayzConfig(server_dir=str(tmp_path), profiles_path="profiles")
    runner = CliRunner()

    with patch("app.commands.status.DayzConfig.load", return_value=cfg), \
         patch("app.commands.status.time.sleep", side_effect=KeyboardInterrupt):
        result = runner.invoke(status_cmd, [])

    assert result.exit_code == 0, result.output
    assert "Waiting for the server" in result.output


def _run_on_long_log(tmp_path: Path, args: list[str]):
    """Run the command on a 100-line log and stop at the first wait."""
    profiles = tmp_path / "profiles"
    profiles.mkdir()
    rpt = profiles / "session.RPT"
    rpt.write_text("".join(f"row-{i:03}\n" for i in range(100)), encoding="utf-8")
    cfg = DayzConfig(server_dir=str(tmp_path), profiles_path="profiles")
    with patch("app.commands.status.DayzConfig.load", return_value=cfg), \
         patch("app.commands.status.time.sleep", side_effect=KeyboardInterrupt):
        result = CliRunner().invoke(status_cmd, args)
    assert result.exit_code == 0, result.output
    return result.output, rpt


def test_status_shows_only_the_end_of_a_long_log_and_the_file(tmp_path: Path):
    output, rpt = _run_on_long_log(tmp_path, [])
    assert "row-059" not in output
    assert output.count("row-") == 40
    assert "last 40 of 100 lines" in output
    assert str(rpt) in output
    assert output.index("row-099") < output.index("Full log:")


def test_status_lines_sets_the_number_of_lines(tmp_path: Path):
    output, _ = _run_on_long_log(tmp_path, ["-n", "3"])
    assert output.count("row-") == 3


def test_status_zero_lines_shows_only_the_file(tmp_path: Path):
    output, rpt = _run_on_long_log(tmp_path, ["--lines", "0"])
    assert "row-" not in output
    assert str(rpt) in output


def test_status_all_shows_the_whole_log(tmp_path: Path):
    output, _ = _run_on_long_log(tmp_path, ["--all"])
    assert output.count("row-") == 100
    assert "Showed the last" not in output

"""zsm status — live tail of the active DayZ server's .RPT log.

Cross-platform Python tail loop: opens the newest `.RPT` under
`<server_dir>/<profiles_path>/`, prints its last lines and a link to the whole
file, then prints each new line as the server writes it. It re-opens the file
when the server rotates the log (start of a new session creates a new `.RPT`).
Ctrl+C ends the tail cleanly.
"""

from __future__ import annotations

import time
from collections import deque
from pathlib import Path

import click
from rich.console import Console
from rich.style import Style
from rich.text import Text

from app.modmgr.mod_conflict import newest_rpt
from app.shared.config import DayzConfig
from app.shared.cli_ui import print_error, print_warning

console = Console()

_DEFAULT_LINES = 40  # existing lines shown before the live tail starts
_POLL_INTERVAL = 0.5  # seconds between read attempts when at EOF
_ROTATE_CHECK_EVERY = 6  # poll cycles between rotation checks (~3 s)


def _profiles_dir(config: DayzConfig) -> Path:
    """The folder the server writes its logs to."""
    return config.server_dir_path / config.profiles_path


def _wait_for_rpt(profiles_dir: Path) -> Path | None:
    """Block until a .RPT exists or Ctrl+C. Returns the path or None on Ctrl+C."""
    console.print("[dim]Waiting for the server to start writing a .RPT log…[/dim]")
    while True:
        rpt = newest_rpt(profiles_dir)
        if rpt is not None:
            return rpt
        try:
            time.sleep(_POLL_INTERVAL * 4)
        except KeyboardInterrupt:
            return None


def _print_existing(fh, path: Path, max_lines: int | None) -> None:
    """Print the last `max_lines` lines already in the log (None = every line),
    then the path of the whole file. The path comes last, where it stays in
    view, and is a clickable link in a terminal that supports one."""
    total = 0
    kept: deque[str] = deque(maxlen=max_lines)
    for line in fh:
        total += 1
        if max_lines is None:
            console.out(line.rstrip("\n"))
        else:
            kept.append(line)
    for line in kept:
        console.out(line.rstrip("\n"))

    if max_lines is not None and total > max_lines:
        console.print(f"[dim]Showed the last {max_lines} of {total} lines. Use --all to show every line.[/dim]")
    link = Text(str(path), style=Style(link=path.resolve().as_uri()))
    console.print(Text("Full log: ").append_text(link), soft_wrap=True)
    console.print("[dim]Waiting for new lines. Press Ctrl+C to stop.[/dim]")


def _tail_file(path: Path, profiles_dir: Path, max_lines: int | None) -> Path | None:
    """Print the end of `path`, then tail it until it rotates (a newer .RPT
    appears). Returns the new path to switch to, or None on Ctrl+C /
    unrecoverable error."""
    try:
        fh = path.open("r", encoding="utf-8", errors="replace")
    except OSError as e:
        print_error(f"Could not open {path}: {e}")
        return None

    cycles = 0
    try:
        with fh:
            _print_existing(fh, path, max_lines)
            while True:
                line = fh.readline()
                if line:
                    console.out(line.rstrip("\n"))
                    continue
                time.sleep(_POLL_INTERVAL)
                cycles += 1
                if cycles >= _ROTATE_CHECK_EVERY:
                    cycles = 0
                    newer = newest_rpt(profiles_dir)
                    if newer is not None and newer != path:
                        console.print(f"[dim]Log rotated → {newer.name}[/dim]")
                        return newer
    except KeyboardInterrupt:
        return None


@click.command(name="status")
@click.option("-n", "--lines", type=click.IntRange(min=0), default=_DEFAULT_LINES, show_default=True,
              help="How many existing log lines to show first.")
@click.option("--all", "show_all", is_flag=True, help="Show the whole log first.")
@click.pass_context
def status_cmd(ctx, lines, show_all):
    """Live tail of the server's newest .RPT log. Ctrl+C to exit."""
    try:
        config = DayzConfig.load()
    except FileNotFoundError as e:
        print_error(str(e))
        ctx.exit(1)

    profiles_dir = _profiles_dir(config)
    if not profiles_dir.is_dir():
        print_warning(f"Profiles directory not found: {profiles_dir}")
        ctx.exit(1)

    current = newest_rpt(profiles_dir) or _wait_for_rpt(profiles_dir)
    if current is None:
        return

    while current is not None:
        current = _tail_file(current, profiles_dir, None if show_all else lines)

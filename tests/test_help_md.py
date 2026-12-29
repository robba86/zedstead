"""Guards the Help page against the code it describes.

The Help is on zedstead.com. Its getting-started list and its tour of the
panel's pages are part of `web-ui.md`, and its troubleshooting is
`troubleshooting.md`. These tests read both from that checkout
(`tests/conftest.py::site_doc`) and skip without it.

The site shows a `[label](zsm:<slug>)` link as text, so there is no slug
contract to check here.
"""

from __future__ import annotations

import re

import pytest

from tests.conftest import site_doc


@pytest.fixture(scope="module")
def help_text() -> str:
    return "\n".join(site_doc(name).read_text(encoding="utf-8") for name in ("web-ui.md", "troubleshooting.md"))


def test_the_help_is_present_and_substantial(help_text: str):
    for heading in ("## Getting started", "## The pages", "# Troubleshooting"):
        assert heading in help_text, f"the help lost its {heading!r} section"


def test_the_cli_reference_documents_the_real_commands():
    """A command that has been renamed should not linger in the CLI reference.

    Help links to cli.md for the reference, so this reads that page."""
    from app.__main__ import main

    text = site_doc("cli.md").read_text(encoding="utf-8")
    documented = set(re.findall(r"^zsm ([a-z][a-z-]*)", text, re.MULTILINE))
    assert len(documented) > 10, "the parser found no commands: did the page's format change?"
    registered = set(main.commands)
    unknown = sorted(documented - registered)
    assert not unknown, f"cli.md documents commands that don't exist: {unknown}"

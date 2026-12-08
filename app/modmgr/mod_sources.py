"""Known sources of a mod's files, one entry per Workshop ID (plans/96 step 5).

Some mods ship items but no types.xml, or stopped shipping files Zedstead
reads. For those, Zedstead knows where the files are:

- ``bundled``: Zedstead's own types file, ``app/data/mod_types/<id>.xml``,
  written in Bohemia's Chernarus style (never the author's file: their terms
  may forbid a copy). `mod_autoconfig.ensure_library_files` offers it.
- ``repo``: the author's public GitHub repository, fetched at the admin's
  request (`app/traderplus/upstream_defaults.py`): TraderPlus's default JSON
  configs and its types, ToxicZone's ``types.xml`` and ``Trader.txt``.

Expansion's mission templates are not one mod's files and stay in
`app/ops/expansion_ops.py`.

Every URL is fixed here, in code (root CLAUDE.md, Cross-cutting rules). A URL
never comes from a Workshop description or any other input.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

BUNDLED = "bundled"
REPO = "repo"

#: Zedstead's own types files, one per Workshop ID.
LIBRARY_DIR = Path(__file__).resolve().parent.parent / "data" / "mod_types"


@dataclass(frozen=True)
class Repo:
    """One public GitHub repository and the branch Zedstead reads."""

    name: str  # "owner/repo"
    branch: str = "main"

    @property
    def url(self) -> str:
        """The repository page, shown to the admin as where the files came from."""
        return f"https://github.com/{self.name}"

    @property
    def tree_url(self) -> str:
        """GitHub's list of every file on the branch."""
        return f"https://api.github.com/repos/{self.name}/git/trees/{self.branch}?recursive=1"

    @property
    def raw_base(self) -> str:
        """The prefix of a file's raw download URL."""
        return f"https://raw.githubusercontent.com/{self.name}/{self.branch}/"

    def raw_url(self, path: str) -> str:
        """The raw download URL of *path* in the repository."""
        return self.raw_base + quote(path)


TRADERPLUS_REPO = Repo("TheDmitri/TraderPlusV1")
TOXICZONE_REPO = Repo("TheDmitri/ToxicZone")

#: The TraderPlus repo's copy of the mod's former ``ServerProfile/TraderPlus/TraderPlusConfig``.
TRADERPLUS_CONFIG_FOLDER = "serverProfileFiles/TraderPlus/TraderPlusConfig"


@dataclass(frozen=True)
class Source:
    """Where Zedstead gets one mod's files.

    ``files`` lists what the source provides, of any kind (types, JSON
    configs, a Trader.txt): repository paths for ``repo``, file names in
    `LIBRARY_DIR` for ``bundled``. ``restore`` are the repository paths put
    back into the server's copy of the mod when it stops shipping them
    (`upstream_defaults.restore_missing_mod_files`).
    """

    workshop_id: str
    name: str
    kind: str
    repo: Repo | None = None
    files: tuple[str, ...] = ()
    restore: tuple[str, ...] = ()


def _repo_sources() -> dict[str, Source]:
    """The sources fetched from an author's repository: TraderPlus and ToxicZone."""
    from app.modmgr.recommended_mods import TOXICZONE, TRADERPLUS

    return {
        TRADERPLUS: Source(
            TRADERPLUS, "TraderPlus", REPO, TRADERPLUS_REPO,
            files=(f"{TRADERPLUS_CONFIG_FOLDER}/*.json", "TraderPlus_types.xml"),
        ),
        TOXICZONE: Source(
            TOXICZONE, "ToxicZone", REPO, TOXICZONE_REPO,
            files=("Xmls & Trader & Tools/types.xml", "Xmls & Trader & Tools/Trader.txt"),
            restore=(
                "Xmls & Trader & Tools/types.xml",  # the XML merge links it
                "Xmls & Trader & Tools/Trader.txt",  # zone_trader reads its prices
            ),
        ),
    }


def _bundled_sources() -> dict[str, Source]:
    """One source per library file Zedstead ships, keyed by the Workshop ID in its name."""
    try:
        paths = sorted(LIBRARY_DIR.glob("*.xml"))
    except OSError:
        return {}
    return {
        p.stem: Source(p.stem, f"Workshop {p.stem}", BUNDLED, files=(p.name,))
        for p in paths if p.stem.isdigit()
    }


def sources() -> dict[str, Source]:
    """``{workshop id: Source}``: every mod Zedstead has files for."""
    return {**_bundled_sources(), **_repo_sources()}


def source_for(workshop_id: str) -> Source | None:
    """The source of *workshop_id*, or None."""
    return sources().get(str(workshop_id).strip())


def library_file(workshop_id: str) -> Path | None:
    """Zedstead's bundled types file for *workshop_id*, or None."""
    if not str(workshop_id).isdigit():
        return None
    path = LIBRARY_DIR / f"{workshop_id}.xml"
    return path if path.is_file() else None

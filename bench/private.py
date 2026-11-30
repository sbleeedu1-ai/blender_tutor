"""Where the 50-case check set lives: outside the repository, which is public (2026-11-30, moved to a public
repository for unlimited Actions minutes). The check cases, their scenes and the scripts that made them must not
be in the repository or its history, so the bench reads them from a private folder with the same layout:

    <private>/check/C01.json ...
    <private>/scenes/chk_C01_.../*.blend
    <private>/scene_scripts/chk_C01_....py

Found at $BT_PRIVATE, else the sibling folder ../blender-tutor-private (Mac: /Volumes/mac_ssd/proj/), else the
project's shared folder /mnt/project-files/private/bench (cloud). GitHub CI has none: the check set is not run
there, and the freeze test leaves its one combined hash alone.
"""

from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SET = "check"  # the set that lives outside
PREFIX = "chk_"  # its scenes and scene scripts
KEY = "private/check-set"  # its one line in bench/FROZEN (bench/freeze.py PRIVATE_KEY): no file name is listed


def folder() -> Path | None:
    env = os.environ.get("BT_PRIVATE")
    for p in ([Path(env)] if env else []) + [ROOT.parent / "blender-tutor-private", Path("/mnt/project-files/private/bench")]:
        if (p / SET).is_dir():
            return p
    return None


def content(kind: str, name: str = "") -> Path | None:
    """Folder that holds `kind` ('check', 'scenes', 'scene_scripts') for this set or scene name, None if private
    and not here."""
    if kind == SET or name.startswith(PREFIX):
        base = folder()
        return base / kind if base else None
    return ROOT / "content" / "bench" / kind

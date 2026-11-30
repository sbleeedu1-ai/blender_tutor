"""Where the overlay goes when another app comes to the front. Pure rules, tested without a screen.

Taken from the old app (rag_blender_tutor/blender_tutor/window_rules.py, ADR-0001, Mac-checked 2026-11-13), trimmed to one
Blender: the overlay floats on top while Blender (or the overlay itself) is in front, drops just behind another app that
comes in front, hides while Blender is minimized, and stays as it is while the Dock or taskbar is pressed (no flicker).
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class Place(StrEnum):
    TOP = "맨 위"      # Blender or the overlay is in front
    BEHIND = "뒤로"    # another app is in front: just behind it (over Blender, under that app)
    HIDDEN = "숨김"    # Blender minimized or its window unknown
    KEEP = "그대로"    # the Dock / taskbar is in front (pressing it must not make the overlay blink)


@dataclass(frozen=True)
class Screen:
    front_pid: int | None       # None: the system could not tell (Linux): treat as Blender
    front_is_taskbar: bool
    blender_pid: int
    blender_visible: bool       # Blender's window is on screen (not minimized)


def place(screen: Screen, own_pid: int) -> Place:
    # minimized first: hiding Blender from the Dock leaves the Dock (or the overlay) in front
    if not screen.blender_visible:
        return Place.HIDDEN
    if screen.front_pid in (None, own_pid, screen.blender_pid):
        return Place.TOP
    # no front window (0, focus moving) also stays: sending it "behind 0" raises it on Windows (old app, 10-22)
    if screen.front_is_taskbar or not screen.front_pid:
        return Place.KEEP
    return Place.BEHIND


def needs_move(where: Place, front: int, last: tuple[Place, int] | None) -> bool:
    """Move again? last = (place, front window) of the last move. BEHIND moves again when the front window changes
    (else the overlay stays over a new front app, old app 10-22)."""
    if where == Place.KEEP or last is None:
        return where != Place.KEEP
    last_place, last_front = last
    return where != last_place or (where == Place.BEHIND and front != last_front)

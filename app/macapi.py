"""Mac window work for the overlay, taken from the old app (rag_blender_tutor/blender_tutor/macapi.py, HISTORY [312]):
no decisions here (those are app/window_rules.py). Needs pyobjc (Mac only, pyproject); every call is a no-op elsewhere.

Why each exists (old app, measured on the Mac 2026-11-13):
- put_on_top / lost_top: macOS drops a window's floating level when its app loses focus. The overlay hands the keyboard
  back to Blender after every press, so it would sink under Blender without this.
- put_behind: another app in front: sit just above Blender's window, so that app covers the overlay and Blender doesn't.
- watch_activation: the front app changed, move now (not on the next poll).
- hide_from_dock: no Dock icon or Cmd+Tab entry for the helper.
"""

from __future__ import annotations

import ctypes
import sys
import time

try:
    import AppKit
    import objc
    import Quartz
except ImportError:  # not a Mac, or pyobjc missing: the overlay falls back to Qt's own stay-on-top
    AppKit = objc = Quartz = None

READY = AppKit is not None and sys.platform == "darwin"
TASKBAR_APPS = {"com.apple.dock"}


def native_window(win_id: int) -> int:
    """Qt winId (an NSView) -> window server number; 0 when not made yet."""
    if not READY:
        return 0
    window = objc.objc_object(c_void_p=win_id).window()
    return int(window.windowNumber()) if window is not None else 0


def foreground() -> tuple[int, int, bool] | None:
    """(front window number, front pid, is the Dock)."""
    if not READY:
        return None
    app = AppKit.NSWorkspace.sharedWorkspace().frontmostApplication()
    if app is None:
        return 0, 0, False
    pid = int(app.processIdentifier())
    shown = Quartz.CGWindowListCopyWindowInfo(
        Quartz.kCGWindowListOptionOnScreenOnly | Quartz.kCGWindowListExcludeDesktopElements, Quartz.kCGNullWindowID) or []
    window = next((int(i[Quartz.kCGWindowNumber]) for i in shown
                   if i.get(Quartz.kCGWindowOwnerPID) == pid and i.get(Quartz.kCGWindowLayer) == 0), 0)
    return window, pid, (app.bundleIdentifier() or "") in TASKBAR_APPS


def _info(window: int) -> dict | None:
    found = Quartz.CGWindowListCopyWindowInfo(Quartz.kCGWindowListOptionIncludingWindow, window) or []
    return next((item for item in found if item.get(Quartz.kCGWindowNumber) == window), None)


def _own(window: int):
    return AppKit.NSApp.windowWithWindowNumber_(window) if READY and window else None


def put_on_top(window: int) -> None:
    """Over every window (focus untouched), over full-screen Blender too, without following to other desktops."""
    own = _own(window)
    if own is None:
        return
    own.setCollectionBehavior_(AppKit.NSWindowCollectionBehaviorMoveToActiveSpace
                               | AppKit.NSWindowCollectionBehaviorFullScreenAuxiliary)
    own.setLevel_(AppKit.NSFloatingWindowLevel)
    own.orderFrontRegardless()
    Quartz.CATransaction.flush()
    deadline = time.monotonic() + 0.05  # wait (<= 50 ms) until the window server has it on the floating layer
    info = _info(window)
    while info is not None and info[Quartz.kCGWindowLayer] != AppKit.NSFloatingWindowLevel and time.monotonic() < deadline:
        info = _info(window)


def put_behind(window: int, blender: int) -> None:
    """Normal level, just above Blender's window: the front app (always above Blender) then covers the overlay."""
    own = _own(window)
    if own is None or not blender:
        return
    own.setLevel_(AppKit.NSNormalWindowLevel)
    own.orderWindow_relativeTo_(AppKit.NSWindowAbove, blender)
    Quartz.CATransaction.flush()


def lost_top(window: int) -> bool:
    own = _own(window)
    return own is not None and own.level() < AppKit.NSFloatingWindowLevel


def watch_activation(callback):
    """Call callback(pid of the new front app) on the main queue as soon as it changes. Keep the returned value alive."""
    if not READY:
        return None
    center = AppKit.NSWorkspace.sharedWorkspace().notificationCenter()
    return center.addObserverForName_object_queue_usingBlock_(
        AppKit.NSWorkspaceDidActivateApplicationNotification, None, AppKit.NSOperationQueue.mainQueue(),
        lambda note: callback(_note_pid(note)))


def _note_pid(note) -> int:
    app = (note.userInfo() or {}).get(AppKit.NSWorkspaceApplicationKey)
    return int(app.processIdentifier()) if app is not None else 0


def hide_from_dock() -> None:
    if READY:
        AppKit.NSApp.setActivationPolicy_(AppKit.NSApplicationActivationPolicyAccessory)


NON_ACTIVATING = 1 << 7  # NSWindowStyleMaskNonactivatingPanel: a click on the panel does not make the helper the front app
# NSWindowCollectionBehavior Transient | IgnoresCycle | FullScreenAuxiliary: Mission Control and Expose hide the
# surfaces instead of laying them out as loose windows beside Blender (Mac recording 11-30), Cmd-` skips them,
# and they may sit over a full-screen Blender.
OVERLAY_BEHAVIOR = (1 << 3) | (1 << 6) | (1 << 8)
# the groups AppKit wants at most one of (Managed/Transient/Stationary, cycle, full screen): cleared first so Qt's own
# bits cannot make an invalid mix, which AppKit rejects with an exception
BEHAVIOR_GROUPS = sum(1 << b for b in (2, 3, 4, 5, 6, 7, 8, 9))


def no_activate(window: int) -> None:
    """Clicks on this overlay surface leave Blender the front app, so G or Tab right after still reach Blender
    (Mac check 11-30: after [<] the front app stayed python). Qt.Tool windows are NSPanels, which honour this mask."""
    own = _own(window)
    if own is not None and isinstance(own, AppKit.NSPanel):
        own.setStyleMask_(own.styleMask() | NON_ACTIVATING)


def stay_with_blender(window: int) -> None:
    """Mission Control and Expose leave this surface out instead of laying it out as a loose window (Mac recording 11-30)."""
    own = _own(window)
    if own is not None and hasattr(own, "setCollectionBehavior_"):
        own.setCollectionBehavior_((own.collectionBehavior() & ~BEHAVIOR_GROUPS) | OVERLAY_BEHAVIOR)


def set_click_through(window: int, on: bool) -> None:
    """Pass clicks straight through to Blender underneath (e.g. while an open Blender menu highlight sits behind)."""
    own = _own(window)
    if own is not None and hasattr(own, "setIgnoresMouseEvents_"):
        own.setIgnoresMouseEvents_(bool(on))


def give_focus(pid: int) -> bool:
    """Make Blender the front app again. macOS 14+ only lets the active app hand activation over (yield, then
    activateFromApplication); older systems take activateWithOptions. Last resort: step aside (deactivate)."""
    if not READY or not pid:
        return False
    target = AppKit.NSRunningApplication.runningApplicationWithProcessIdentifier_(pid)
    if target is None:
        return False
    me = AppKit.NSRunningApplication.currentApplication()
    if hasattr(AppKit.NSApp, "yieldActivationToApplication_"):
        AppKit.NSApp.yieldActivationToApplication_(target)
    if hasattr(target, "activateFromApplication_options_"):
        done = bool(target.activateFromApplication_options_(me, 0))
    else:
        done = bool(target.activateWithOptions_(AppKit.NSApplicationActivateIgnoringOtherApps))
    if AppKit.NSApp.isActive():
        AppKit.NSApp.deactivate()
    return done


_tis = {"ready": None, "carbon": None, "cf": None, "key": None}


def current_input_source_id() -> str:
    """macOS active keyboard input source ID (e.g. 'com.apple.inputmethod.Korean.2SetKorean' or 'com.apple.keylayout.ABC').
    Uses public Carbon TIS API (no Accessibility permission). Empty string outside macOS or on error."""
    if sys.platform != "darwin":
        return ""
    try:
        if _tis["ready"] is None:
            carbon = ctypes.CDLL("/System/Library/Frameworks/Carbon.framework/Carbon")
            cf = ctypes.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
            carbon.TISCopyCurrentKeyboardInputSource.restype = ctypes.c_void_p
            carbon.TISGetInputSourceProperty.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
            carbon.TISGetInputSourceProperty.restype = ctypes.c_void_p
            cf.CFStringGetCString.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_long, ctypes.c_uint32]
            cf.CFStringGetCString.restype = ctypes.c_bool
            cf.CFRelease.argtypes = [ctypes.c_void_p]
            key = ctypes.c_void_p.in_dll(carbon, "kTISPropertyInputSourceID")
            _tis.update(ready=True, carbon=carbon, cf=cf, key=key)
        if not _tis["ready"]:
            return ""
        src = _tis["carbon"].TISCopyCurrentKeyboardInputSource()
        if not src:
            return ""
        try:
            val = _tis["carbon"].TISGetInputSourceProperty(src, _tis["key"])
            if not val:
                return ""
            buf = ctypes.create_string_buffer(256)
            ok = _tis["cf"].CFStringGetCString(val, buf, 256, 0x08000100)  # kCFStringEncodingUTF8
            return buf.value.decode("utf-8", errors="ignore") if ok else ""
        finally:
            _tis["cf"].CFRelease(src)
    except (OSError, AttributeError, ValueError):
        _tis["ready"] = False
        return ""


def is_korean_input_source() -> bool:
    """True when the current macOS keyboard input source is Korean (e.g. 2-Set Korean, Gureum)."""
    sid = current_input_source_id().lower()
    return any(tok in sid for tok in ("korean", "hangul", "gureum"))

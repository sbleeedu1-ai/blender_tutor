"""Where Blender's window is on screen, whether it is in front, and giving it the keyboard back.

The overlay draws over Blender, so it needs Blender's window rectangle in Qt's screen coordinates (points,
top-left origin). The add-on sends rectangles in Blender window pixels (bottom-left origin) plus the window size
in pixels; the operating system gives the window's frame:

- Mac: CGWindowListCopyWindowInfo (bounds need no permission) and NSRunningApplication to activate Blender.
- Windows: EnumWindows / GetClientRect / ClientToScreen and SetForegroundWindow.
- elsewhere (Linux CI): Blender's own window.x / window.y, one pixel per point.

Only ctypes, no extra packages. Every call returns None when it cannot tell, and the overlay then hides
(a frame drawn in the wrong place is worse than none).
"""

from __future__ import annotations

import ctypes
import ctypes.util
import sys
from dataclasses import dataclass


@dataclass(frozen=True)
class Frame:
    """Blender's drawing area on screen, in Qt points (top-left origin), and pixels per point."""
    x: float
    y: float
    w: float
    h: float
    ratio: float

    def point(self, px: float, py: float) -> tuple[float, float]:
        """Blender window pixel (bottom-left origin) -> screen point."""
        return self.x + px / self.ratio, self.y + self.h - py / self.ratio

    def rect(self, box) -> tuple[float, float, float, float]:
        """[x, y, w, h] in Blender window pixels -> (left, top, width, height) in screen points."""
        x, y, w, h = box
        left, top = self.point(x, y + h)
        return left, top, w / self.ratio, h / self.ratio


def frame_from(content: tuple[float, float, float, float] | None, window_px: tuple[float, float]) -> Frame | None:
    """content: Blender's client area (x, y, w, h) in points with top-left origin; window_px: its size in pixels."""
    if not content or content[2] <= 0 or content[3] <= 0 or window_px[0] <= 0:
        return None
    x, y, w, h = content
    return Frame(x, y, w, h, window_px[0] / w)


# --- Mac -----------------------------------------------------------------------------------------

def _mac():
    lib = {}
    lib["objc"] = ctypes.cdll.LoadLibrary(ctypes.util.find_library("objc"))
    lib["cf"] = ctypes.cdll.LoadLibrary("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
    lib["cg"] = ctypes.cdll.LoadLibrary("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics")
    ctypes.cdll.LoadLibrary("/System/Library/Frameworks/AppKit.framework/AppKit")
    objc = lib["objc"]
    objc.objc_getClass.restype = ctypes.c_void_p
    objc.objc_getClass.argtypes = [ctypes.c_char_p]
    objc.sel_registerName.restype = ctypes.c_void_p
    objc.sel_registerName.argtypes = [ctypes.c_char_p]
    return lib


_lib: dict | None = None


def _lib_mac():
    global _lib
    if _lib is None:
        _lib = _mac()
    return _lib


def _send(receiver, selector: str, *args, restype=ctypes.c_void_p, argtypes=()):
    lib = _lib_mac()
    fn = ctypes.cast(lib["objc"].objc_msgSend, ctypes.CFUNCTYPE(restype, ctypes.c_void_p, ctypes.c_void_p, *argtypes))
    return fn(receiver, lib["objc"].sel_registerName(selector.encode()), *args)


def _cfstr(text: str):
    cf = _lib_mac()["cf"]
    cf.CFStringCreateWithCString.restype = ctypes.c_void_p
    cf.CFStringCreateWithCString.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_uint32]
    return cf.CFStringCreateWithCString(None, text.encode(), 0x08000100)  # UTF-8


def _mac_windows() -> list[dict]:
    """Every on-screen window: {"pid", "layer", "x", "y", "w", "h"} in points, top-left origin."""
    lib = _lib_mac()
    cf, cg = lib["cf"], lib["cg"]
    cg.CGWindowListCopyWindowInfo.restype = ctypes.c_void_p
    cg.CGWindowListCopyWindowInfo.argtypes = [ctypes.c_uint32, ctypes.c_uint32]
    cf.CFArrayGetCount.restype = ctypes.c_long
    cf.CFArrayGetCount.argtypes = [ctypes.c_void_p]
    cf.CFArrayGetValueAtIndex.restype = ctypes.c_void_p
    cf.CFArrayGetValueAtIndex.argtypes = [ctypes.c_void_p, ctypes.c_long]
    cf.CFDictionaryGetValue.restype = ctypes.c_void_p
    cf.CFDictionaryGetValue.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    cf.CFNumberGetValue.restype = ctypes.c_bool
    cf.CFNumberGetValue.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p]
    cf.CFRelease.argtypes = [ctypes.c_void_p]

    class CGRect(ctypes.Structure):
        _fields_ = [("x", ctypes.c_double), ("y", ctypes.c_double), ("w", ctypes.c_double), ("h", ctypes.c_double)]

    cg.CGRectMakeWithDictionaryRepresentation.restype = ctypes.c_bool
    cg.CGRectMakeWithDictionaryRepresentation.argtypes = [ctypes.c_void_p, ctypes.POINTER(CGRect)]
    keys = {k: _cfstr(k) for k in ("kCGWindowOwnerPID", "kCGWindowLayer", "kCGWindowBounds", "kCGWindowNumber")}
    info = cg.CGWindowListCopyWindowInfo(1 | 16, 0)  # on screen only, excluding desktop elements
    out = []
    try:
        for i in range(cf.CFArrayGetCount(info)):
            item = cf.CFArrayGetValueAtIndex(info, i)
            pid, layer, num = ctypes.c_int(), ctypes.c_int(), ctypes.c_int()
            cf.CFNumberGetValue(cf.CFDictionaryGetValue(item, keys["kCGWindowNumber"]), 3, ctypes.byref(num))
            cf.CFNumberGetValue(cf.CFDictionaryGetValue(item, keys["kCGWindowOwnerPID"]), 3, ctypes.byref(pid))
            cf.CFNumberGetValue(cf.CFDictionaryGetValue(item, keys["kCGWindowLayer"]), 3, ctypes.byref(layer))
            rect = CGRect()
            cg.CGRectMakeWithDictionaryRepresentation(cf.CFDictionaryGetValue(item, keys["kCGWindowBounds"]), ctypes.byref(rect))
            out.append({"pid": pid.value, "layer": layer.value, "num": num.value, "x": rect.x, "y": rect.y, "w": rect.w, "h": rect.h})
    finally:
        cf.CFRelease(info)
        for key in keys.values():
            cf.CFRelease(key)
    return out


def _mac_main(windows: list[dict], pid: int) -> dict | None:
    mine = [w for w in windows if w["pid"] == pid and w["layer"] == 0 and w["w"] > 100]
    return max(mine, key=lambda w: w["w"] * w["h"]) if mine else None


def mac_content(windows: list[dict], pid: int, window_px: tuple[float, float], dpr=None) -> tuple | None:
    """Blender's largest normal window, minus the title bar: Blender's pixel height / width ratio gives the
    content height, and the content sits at the bottom of the frame. With dpr (the screen's pixels per point), a window
    whose width does not fit Blender's pixel width at that ratio is passed over (11-30 Mac: with Chrome open the dialog
    shrank to a third and jittered, as if another, narrower window had been taken for Blender's)."""
    if dpr:
        fits = [w for w in windows if w["w"] > 0 and _fits(window_px[0] / w["w"], dpr)]
        win = _mac_main(fits, pid) or _mac_main(windows, pid)
    else:
        win = _mac_main(windows, pid)
    if win is None:
        return None
    ratio = window_px[0] / win["w"]
    content_h = min(win["h"], window_px[1] / ratio)
    return win["x"], win["y"] + win["h"] - content_h, win["w"], content_h


def _mac_front_pid() -> int | None:
    workspace = _send(_lib_mac()["objc"].objc_getClass(b"NSWorkspace"), "sharedWorkspace")
    app = _send(workspace, "frontmostApplication")
    return int(_send(app, "processIdentifier", restype=ctypes.c_int)) if app else None


def _mac_activate(pid: int) -> None:
    cls = _lib_mac()["objc"].objc_getClass(b"NSRunningApplication")
    app = _send(cls, "runningApplicationWithProcessIdentifier:", pid, argtypes=(ctypes.c_int,))
    if app:
        _send(app, "activateWithOptions:", 2, restype=ctypes.c_bool, argtypes=(ctypes.c_ulong,))  # IgnoringOtherApps


# --- Windows -------------------------------------------------------------------------------------

def _win_main_window(pid: int):
    user32 = ctypes.windll.user32
    found = []
    proc = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

    def each(hwnd, _):
        owner = ctypes.c_ulong()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value == pid and user32.IsWindowVisible(hwnd) and not user32.GetWindow(hwnd, 4):  # GW_OWNER
            found.append(hwnd)
        return True

    user32.EnumWindows(proc(each), 0)
    return found[0] if found else None


def _win_content(pid: int, dpr: float) -> tuple | None:
    user32 = ctypes.windll.user32
    hwnd = _win_main_window(pid)
    if not hwnd or user32.IsIconic(hwnd):
        return None

    class RECT(ctypes.Structure):
        _fields_ = [("l", ctypes.c_long), ("t", ctypes.c_long), ("r", ctypes.c_long), ("b", ctypes.c_long)]

    class POINT(ctypes.Structure):
        _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]

    rect, origin = RECT(), POINT()
    user32.GetClientRect(hwnd, ctypes.byref(rect))
    user32.ClientToScreen(hwnd, ctypes.byref(origin))
    return origin.x / dpr, origin.y / dpr, rect.r / dpr, rect.b / dpr


def _win_front_pid() -> int | None:
    user32 = ctypes.windll.user32
    owner = ctypes.c_ulong()
    user32.GetWindowThreadProcessId(user32.GetForegroundWindow(), ctypes.byref(owner))
    return owner.value or None


# --- public --------------------------------------------------------------------------------------

def blender_window_number(pid: int, platform: str = sys.platform) -> int:
    """Mac: Blender's main window number in the window server (the overlay orders itself just above it); 0 elsewhere."""
    if platform != "darwin":
        return 0
    try:
        win = _mac_main(_mac_windows(), pid)
    except (OSError, AttributeError, ValueError):
        return 0
    return win.get("num", 0) if win else 0


def _fits(ratio: float, dpr) -> bool:
    """dpr: one pixel ratio, or every screen's (Blender may sit on a Retina screen or an external one)."""
    return any(abs(ratio - d) <= 0.15 * d for d in (dpr if isinstance(dpr, tuple) else (dpr,)))


_last_mac: dict[int, Frame] = {}  # pid -> last frame whose pixel ratio matched the screen


def mac_frame(windows: list[dict], pid: int, size: tuple[float, float], dpr) -> Frame | None:
    """A frame whose pixel ratio is off from the screen's is a wrong or stale lookup: keep the last good one instead
    (no shrinking or jumping between draws). With no good one yet, take what there is."""
    frame = frame_from(mac_content(windows, pid, size, dpr), size)
    if frame is None:  # no Blender window on screen (minimized, another Space): hide as before
        return None
    if _fits(frame.ratio, dpr):
        _last_mac[pid] = frame
        return frame
    return _last_mac.get(pid, frame)


def blender_frame(window: dict, dpr: float = 1.0, platform: str = sys.platform, screens: tuple = ()) -> Frame | None:
    """window: the add-on's {"x", "y", "w", "h", "pid"} (pixels). screens: every screen's pixel ratio (Mac)."""
    size = (window["w"], window["h"])
    try:
        if platform == "darwin":
            return mac_frame(_mac_windows(), window["pid"], size, screens or dpr)
        if platform == "win32":
            return frame_from(_win_content(window["pid"], dpr), size)
    except (OSError, AttributeError, ValueError):
        return None
    # X11: Blender's window.x/y is the top-left corner in pixels (checked under Xvfb), Qt points = pixels / dpr
    return frame_from((window["x"] / dpr, window["y"] / dpr, window["w"] / dpr, window["h"] / dpr), size)


def front_pid(platform: str = sys.platform) -> int | None:
    """The process whose window has the keyboard, or None when it cannot tell (then the overlay assumes Blender)."""
    try:
        if platform == "darwin":
            return _mac_front_pid()
        if platform == "win32":
            return _win_front_pid()
    except (OSError, AttributeError):
        return None
    return None


def alive(pid: int, platform: str = sys.platform) -> bool:
    """Is that process still running? (The app quits when the Blender it drew over is gone.)
    Windows: OpenProcess + GetExitCodeProcess, because os.kill(pid, 0) there would end the process."""
    if pid <= 0:
        return False
    if platform == "win32":
        kernel = ctypes.windll.kernel32
        handle = kernel.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return False
        code = ctypes.c_ulong()
        try:
            return bool(kernel.GetExitCodeProcess(handle, ctypes.byref(code))) and code.value == 259  # STILL_ACTIVE
        finally:
            kernel.CloseHandle(handle)
    import os
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    if platform == "darwin":
        try:
            cls = _lib_mac()["objc"].objc_getClass(b"NSRunningApplication")
            app = _send(cls, "runningApplicationWithProcessIdentifier:", pid, argtypes=(ctypes.c_int,))
            if app and bool(_send(app, "isTerminated", restype=ctypes.c_bool)):
                return False
        except (OSError, AttributeError, ValueError):
            pass
    return True


def activate(pid: int, platform: str = sys.platform) -> None:
    """Give the keyboard back to Blender after a press on the overlay (the overlay's buttons never keep it)."""
    try:
        if platform == "darwin":
            from app import macapi  # pyobjc: activation hand-over that macOS 14+ accepts; ctypes path without it
            if not macapi.give_focus(pid):
                _mac_activate(pid)
        elif platform == "win32":
            hwnd = _win_main_window(pid)
            if hwnd:
                ctypes.windll.user32.SetForegroundWindow(hwnd)
    except (OSError, AttributeError):
        pass

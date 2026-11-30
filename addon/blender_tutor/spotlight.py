"""화면 위 안내: find where a given button / menu / panel field is on screen and draw a frame around it.

Blender's Python API cannot say where a button is: Region gives only the region's rectangle and UILayout
gives no positions (docs.blender.org/api/5.2/bpy.types.Region.html, bpy.types.UILayout.html). So we make
Blender show us, using only public API:

1. Mark. While a target is set, the Python ``draw()`` of every Panel / Menu / Header class runs with a thin
   proxy layout. When a draw adds the target item (``prop(data, "location")``, ``operator("object.join")``,
   ``menu("VIEW3D_MT_add")``) the proxy puts that one item in a sub-layout of its own and, for one frame,
   sets the sub-layout ``active = False`` so Blender draws only that item dimmed.
   (A layout's ``active`` is applied to its items when the layout resolves, so it needs its own sub-layout;
   ``alert`` is applied per item but number fields and header menus do not draw it. Source: Blender 5.2.5
   interface_layout.cc Layout::resolve, interface_widgets.cc widget_state_numslider / widget_state_pulldown.)
2. Locate. A POST_PIXEL draw callback on each watched region reads the region's pixels in three frames:
   normal, with the sub-layout, with the sub-layout dimmed. Pixels that change between the last two are the
   target; their bounding box (padded to one widget height) is its rectangle. If the sub-layout itself moved
   anything (it can, next to property-split decorators), the sub-layout stays while the frame is shown, so the
   frame always sits on what is drawn.
3. Draw. The same callback draws a frame over that rectangle (later: a character pointing at it).

Inside an open menu there is no draw callback, so an operator item there is drawn as the menu's highlighted
item instead (``layout.active_default``; widget_state_menu_item draws it like the selected item).

Only Python-drawn UI can be marked: headers, menus, most panels, the tool shelf. C-drawn UI (modifier panels,
the Properties editor tabs, the redo panel) cannot; status() reports hits == 0 for those.

    spotlight.show({"prop": "location", "rna": "Object"})       # a field (rna: the data's RNA type, optional)
    spotlight.show({"operator": "object.shade_smooth"})        # a button or menu item
    spotlight.show({"menu": "VIEW3D_MT_add"})                  # a menu button (also popovers)
    spotlight.show({"menu": ["VIEW3D_MT_add", "VIEW3D_MT_mesh_add"]})  # any of these (the header draws one per mode)
    spotlight.show({"panel": "OBJECT_PT_transform"})           # a whole panel
    spotlight.found() -> {(area index, area type, region type): (x, y, w, h)}   window pixels, bottom-left origin
    spotlight.hide()
"""

import time
import types

import bpy
import gpu
import numpy as np
from gpu_extras.batch import batch_for_shader

try:
    from . import hud_style
except ImportError:  # tests/test_spotlight.py loads this file on its own, outside the package
    import importlib.util as _util
    from pathlib import Path as _Path
    _spec = _util.spec_from_file_location("hud_style", _Path(__file__).with_name("hud_style.py"))
    hud_style = _util.module_from_spec(_spec)
    _spec.loader.exec_module(hud_style)

# Spaces and the regions we watch. Each needs its own draw callback (Space.draw_handler_add).
SPACES = (
    (bpy.types.SpaceView3D, ("WINDOW", "HEADER", "TOOL_HEADER", "UI", "TOOLS")),
    (bpy.types.SpaceProperties, ("WINDOW", "HEADER", "NAVIGATION_BAR")),
    (bpy.types.SpaceOutliner, ("WINDOW", "HEADER")),
    (bpy.types.SpaceNodeEditor, ("WINDOW", "HEADER", "UI", "TOOLS")),
    (bpy.types.SpaceImageEditor, ("WINDOW", "HEADER", "UI", "TOOLS")),
)
PHASES = ("base", "off", "on", "shown")  # one redraw each; see the module docstring
STEP_SECONDS = 0.15
DIFF = 24  # a channel must change by more than this (0-255) to count; antialiasing noise stays below
FRAME_COLOR = hud_style.BRAND  # 누를 곳 네모: 디자인 가이드 주황(11-30 점검: 노랑이 따로 놀았음)
FRAME_PAD = 3
FRAME_WIDTH = 3.0
PROP_METHODS = {"prop", "prop_menu_enum", "prop_enum", "prop_search", "prop_with_popover", "prop_with_menu",
                "props_enum", "prop_tabs_enum"}
OPERATOR_METHODS = {"operator", "operator_menu_enum", "operator_menu_hold"}
MENU_METHODS = {"menu", "popover"}

MENU_OPEN_SECONDS = 6.0  # fallback timeout while a Blender popup menu stays open (cleared earlier on modal events)
MENU_SETTLE_SECONDS = 0.25  # ignore events right after menu open while Blender finishes opening the popup

_state = {
    "target": None,    # dict, see show()
    "phase": "idle",   # idle, then PHASES in order
    "pixels": {},      # (phase, region key) -> pixels
    "found": {},       # region key -> (x, y, w, h) region-local, bottom-left origin
    "keep_sub": False,  # the sub-layout moved something, so keep it while shown
    "hits": 0,         # items marked in the dimmed frame
    "menu_at": 0.0,    # last monotonic time any Blender Menu drew
    "menu_rows": 0,
    "menu_name": "",
    "menu_wrong": False,     # True when an unrelated popup menu drew instead of the target path
    "menu_depth": 0,         # 0 for top header dropdown, 1+ for nested submenus along menu_path
    "menu_expected": "",     # expected menu label (e.g. "Object" or "Transform")
    "menu_next_label": "",   # item label to press next inside the open menu (e.g. "Transform" or "Scale")
    "menu_chain": {},        # submenu class name -> depth (learned dynamically when parent menu draws)
    "menu_siblings": {},     # non-target submenu class name inside a right parent menu -> expected sibling label
    "menu_hit": None,        # {"at", "row", "rows", "menu", "depth", "wrong", "expected", "next_label"}
}
_handlers = []
DRAW = {"frame": True}  # False while the helper app draws the frame over Blender (outside.py); finding still runs here
_wrapped = {}  # class -> original draw


# --- 1. mark ---------------------------------------------------------------------------------

def _exact_label_match(actual: str | None, expected: str | None) -> bool:
    """Exact label match (case-insensitive, stripped). Never allows substring matches like 'Scale' in 'Scale Texture Space'."""
    if not actual or not expected:
        return False
    return actual.strip().lower() == expected.strip().lower()


def _explicit_text(args, kwargs) -> str:
    text = kwargs.get("text")
    if isinstance(text, str) and text:
        return text
    if len(args) > 1 and isinstance(args[1], str) and args[1]:
        return args[1]
    return ""


def _menu_bl_label(cls_name: str | None) -> str:
    if not cls_name:
        return ""
    cls = getattr(bpy.types, cls_name, None)
    return str(getattr(cls, "bl_label", "") or "")


def _operator_bl_label(op_id: str | None) -> str:
    if not op_id or "." not in op_id:
        return ""
    mod, name = op_id.split(".", 1)
    cls = getattr(bpy.types, f"{mod.upper()}_OT_{name}", None)
    return str(getattr(cls, "bl_label", "") or "")


def _is_menu_step_target(method, args, kwargs, menu_ctx) -> bool:
    """Inside an open popup menu, match ONLY the single exact item for the current depth of menu_path.
    Highlights parent submenu rows (e.g. Transform) as well as leaf items (e.g. Scale), and records
    matched submenu classes into _state['menu_chain'] so nested submenus light up step by step."""
    target = _state["target"]
    if not target or menu_ctx is None or menu_ctx["hit_row"] is not None:
        return False
    path = target.get("menu_path") or []
    if not path and "menu" not in target:
        # Operator-only target without a header menu (e.g. spotlight.show({"operator": "object.shade_smooth"}))
        return method in OPERATOR_METHODS and (args[0] if args else kwargs.get("operator")) == target.get("operator")
    depth = menu_ctx.get("depth")
    if depth is None:
        return False
    step_idx = depth + 1
    # Intermediate submenu step (e.g. Object > [Transform] > Scale)
    if path and step_idx < len(path) - 1:
        if method not in MENU_METHODS:
            return False
        want_label = path[step_idx]
        sub_cls = args[0] if args else kwargs.get("menu", kwargs.get("panel"))
        explicit = _explicit_text(args, kwargs)
        label = explicit or _menu_bl_label(sub_cls)
        if _exact_label_match(label, want_label):
            if isinstance(sub_cls, str) and sub_cls:
                _state["menu_chain"][sub_cls] = depth + 1
            return True
        return False
    # Leaf step (or legacy operator-only target without menu_path)
    want_label = path[step_idx] if (path and step_idx == len(path) - 1) else None
    if path and step_idx >= len(path):
        return False
    want_op = target.get("operator")
    if method in OPERATOR_METHODS:
        op_id = args[0] if args else kwargs.get("operator")
        explicit = _explicit_text(args, kwargs)
        if want_label:
            if explicit:
                return _exact_label_match(explicit, want_label)
            bl_label = _operator_bl_label(op_id)
            if _exact_label_match(bl_label, want_label):
                return True
            if want_op and op_id == want_op:
                # Reject longer labels that only partially contain want_label (e.g. "Scale Texture Space")
                if bl_label and want_label.lower() in bl_label.lower() and not _exact_label_match(bl_label, want_label):
                    return False
                return True
            return False
        return bool(want_op and op_id == want_op)
    if want_label and method in (MENU_METHODS | PROP_METHODS):
        explicit = _explicit_text(args, kwargs)
        label = explicit or (_menu_bl_label(args[0] if args else kwargs.get("menu")) if method in MENU_METHODS else "")
        return _exact_label_match(label, want_label)
    return False


def _is_target(method, args, kwargs):
    target = _state["target"]
    if not target:
        return False
    if method in PROP_METHODS and "prop" in target:
        data = args[0] if args else kwargs.get("data")
        name = args[1] if len(args) > 1 else kwargs.get("property")
        if data is None or name != target["prop"]:
            return False
        rna = target.get("rna")
        return rna is None or isinstance(data, getattr(bpy.types, rna, ()))
    if method in OPERATOR_METHODS and "operator" in target:
        return (args[0] if args else kwargs.get("operator")) == target["operator"]
    if method in MENU_METHODS and "menu" in target:
        name = args[0] if args else kwargs.get("menu", kwargs.get("panel"))
        return name == target["menu"] if isinstance(target["menu"], str) else name in target["menu"]
    return False


def _use_sub():
    phase = _state["phase"]
    return phase in ("off", "on") or (phase == "shown" and _state["keep_sub"])


class _Layout:
    """Forwards everything to a real UILayout, wraps the sub-layouts it returns, and marks the target item."""

    __slots__ = ("_real", "_in_menu", "_menu_ctx")

    def __init__(self, real, in_menu, menu_ctx=None):
        object.__setattr__(self, "_real", real)
        object.__setattr__(self, "_in_menu", in_menu)
        object.__setattr__(self, "_menu_ctx", menu_ctx)

    def __getattr__(self, name):
        attr = getattr(self._real, name)
        if not callable(attr):
            return attr

        def call(*args, **kwargs):
            ctx = self._menu_ctx
            row_idx = None
            if self._in_menu and ctx is not None and name in (OPERATOR_METHODS | MENU_METHODS | PROP_METHODS | {"label"}):
                row_idx = ctx["rows"]
                ctx["rows"] += 1
            if self._in_menu and ctx is not None:
                if name in (OPERATOR_METHODS | MENU_METHODS | PROP_METHODS) and _is_menu_step_target(name, args, kwargs, ctx):
                    real = self._real
                    before = real.active_default
                    real.active_default = True
                    call_args, call_kwargs = args, kwargs
                    if name == "menu":
                        # Blender 5.2 ignores active_default/alert on layout.menu() submenu rows; mark visibly with icon + arrow
                        sub_cls = args[0] if args else kwargs.get("menu")
                        path = (_state["target"] or {}).get("menu_path") or []
                        step_idx = (ctx.get("depth") or 0) + 1
                        want = path[step_idx] if step_idx < len(path) else ""
                        label = _explicit_text(args, kwargs) or _menu_bl_label(sub_cls) or want
                        if label and not label.startswith("▶"):
                            call_kwargs = dict(kwargs)
                            call_args = args[:1] if len(args) > 1 else args
                            call_kwargs["text"] = f"▶ {label}"
                            if not call_kwargs.get("icon_value") and call_kwargs.get("icon") in (None, "NONE"):
                                call_kwargs["icon"] = "FORWARD"
                    result = attr(*call_args, **call_kwargs)
                    real.active_default = before
                    _state["hits"] += _state["phase"] == "on"
                    if row_idx is not None:
                        ctx["hit_row"] = row_idx
                    return _wrap(result, True, ctx)
                if name in MENU_METHODS and ctx.get("depth") is not None:
                    sub_cls = args[0] if args else kwargs.get("menu", kwargs.get("panel"))
                    path = (_state["target"] or {}).get("menu_path") or []
                    step_idx = ctx["depth"] + 1
                    if isinstance(sub_cls, str) and sub_cls and step_idx < len(path):
                        _state["menu_siblings"][sub_cls] = path[step_idx]
                return _wrap(attr(*args, **kwargs), True, ctx)
            if not _is_target(name, args, kwargs):
                return _wrap(attr(*args, **kwargs), self._in_menu, ctx)
            real = self._real
            if self._in_menu and name in OPERATOR_METHODS:  # applied per item, no sub-layout needed
                before = real.active_default
                real.active_default = True
                result = attr(*args, **kwargs)
                real.active_default = before
                _state["hits"] += _state["phase"] == "on"
                return _wrap(result, True, ctx)
            if not _use_sub():
                return _wrap(attr(*args, **kwargs), self._in_menu, ctx)
            sub = real.column(align=True) if real.direction == "VERTICAL" else real.row(align=True)
            if _state["phase"] == "on":
                sub.active = False
                _state["hits"] += 1
            return _wrap(getattr(sub, name)(*args, **kwargs), self._in_menu, ctx)
        return call

    def __setattr__(self, name, value):
        setattr(self._real, name, value)


def _wrap(result, in_menu, menu_ctx=None):
    if isinstance(result, bpy.types.UILayout):
        return _Layout(result, in_menu, menu_ctx)
    if isinstance(result, tuple):  # layout.panel() -> (header, body)
        return tuple(_wrap(r, in_menu, menu_ctx) for r in result)
    return result


class _Owner:
    """Stands in for the Panel / Menu / Header instance so that ``self.layout`` is the proxy."""

    def __init__(self, real, layout):
        object.__setattr__(self, "_real", real)
        object.__setattr__(self, "layout", layout)

    def __getattr__(self, name):
        for klass in type(self._real).__mro__:
            raw = klass.__dict__.get(name)
            if raw is not None:
                if isinstance(raw, types.FunctionType):
                    return raw.__get__(self)  # helper methods also see the proxy layout
                break
        return getattr(self._real, name)

    def __setattr__(self, name, value):
        setattr(self._real, name, value)


def _is_target_menu_class(cls_name: str, target: dict | None) -> bool:
    """Is cls_name the targeted dropdown menu class itself (not a header bar like VIEW3D_MT_editor_menus)?"""
    if not target or "menu" not in target:
        return False
    m = target["menu"]
    return cls_name == m if isinstance(m, str) else cls_name in m


def _menu_depth(cls, target: dict | None) -> int | None:
    """Depth of cls along the targeted menu path (0 = top header menu, 1+ = submenu), or None if unrelated.
    Checks dynamically learned menu_chain BEFORE top-level menu classes so a class listed in both (e.g.
    VIEW3D_MT_mesh_add under Add > Mesh > Cylinder) resolves to depth=1 when opened as a submenu. Also matches
    direct shortcut submenus (e.g. Ctrl+A -> Apply, M -> Merge) by exact bl_label against menu_path."""
    if not target:
        return None
    cls_name = cls.__name__
    if cls_name in _state["menu_chain"]:
        return _state["menu_chain"][cls_name]
    path = target.get("menu_path") or []
    bl_label = str(getattr(cls, "bl_label", "") or "")
    if _is_target_menu_class(cls_name, target):
        # e.g. Edit Mode opens VIEW3D_MT_mesh_add directly for "Add > Mesh > Cylinder": jump to the "Mesh" depth
        if len(path) >= 3 and bl_label:
            for idx in range(1, len(path) - 1):
                if _exact_label_match(bl_label, path[idx]):
                    return idx
        return 0
    # Direct shortcut to a submenu (e.g. Ctrl+A opens Apply, M opens Merge) without passing through the top menu
    if len(path) >= 3 and bl_label:
        for idx in range(1, len(path) - 1):
            if _exact_label_match(bl_label, path[idx]):
                return idx
    return None


def _is_pie_menu(cls_name: str) -> bool:
    return cls_name.endswith("_pie") or "_MT_pie" in cls_name


def _make_draw(cls, original, in_menu):
    def draw(self, context):
        target = _state["target"]
        if target and target.get("panel") == cls.__name__ and _state["phase"] == "on":
            self.layout.active = False
            _state["hits"] += 1
        # Header dropdown menus in Blender 5.2 draw with region.type == 'HEADER'; only *_editor_menus are the static header bar.
        is_popup_menu = in_menu and not cls.__name__.endswith("_editor_menus")
        depth = _menu_depth(cls, target) if is_popup_menu else None
        menu_ctx = {"rows": 0, "hit_row": None, "menu": cls.__name__, "depth": depth} if is_popup_menu else None
        out = original(_Owner(self, _Layout(self.layout, in_menu, menu_ctx)), context)
        if menu_ctx and menu_ctx["rows"] > 0:
            now = time.monotonic()
            path = (target or {}).get("menu_path") or []
            expected = path[0] if path else ""
            has_menu_target = bool(target and "menu" in target and path)
            wrong = has_menu_target and depth is None and not _is_pie_menu(cls.__name__)
            if wrong and cls.__name__ in _state["menu_siblings"]:
                expected = _state["menu_siblings"][cls.__name__]
            next_label = path[depth + 1] if (depth is not None and depth + 1 < len(path)) else ""
            _state["menu_at"] = now
            _state["menu_rows"] = menu_ctx["rows"]
            _state["menu_name"] = menu_ctx["menu"]
            _state["menu_wrong"] = wrong
            _state["menu_depth"] = depth or 0
            _state["menu_expected"] = expected
            _state["menu_next_label"] = next_label
            if menu_ctx["hit_row"] is not None:
                _state["menu_hit"] = {
                    "at": now, "row": menu_ctx["hit_row"], "rows": menu_ctx["rows"],
                    "menu": menu_ctx["menu"], "depth": depth or 0, "wrong": False,
                    "expected": expected, "next_label": next_label,
                }
            elif wrong:
                _state["menu_hit"] = None
        return out
    draw.__wrapped__ = original
    return draw


def _ui_classes():
    for base in (bpy.types.Panel, bpy.types.Menu, bpy.types.Header):
        stack = list(base.__subclasses__())
        while stack:
            cls = stack.pop()
            stack.extend(cls.__subclasses__())
            if "draw" in cls.__dict__:
                yield cls, base is bpy.types.Menu


def _wrap_classes():
    for cls, in_menu in _ui_classes():
        if cls not in _wrapped:
            _wrapped[cls] = cls.__dict__["draw"]
            cls.draw = _make_draw(cls, _wrapped[cls], in_menu)


def _unwrap_classes():
    for cls, original in _wrapped.items():
        cls.draw = original
    _wrapped.clear()


# --- 2. locate -------------------------------------------------------------------------------

def _read_region():
    """Pixels of the region being drawn, as an (h, w, 4) uint8 array."""
    x, y, w, h = gpu.state.viewport_get()
    buf = gpu.state.active_framebuffer_get().read_color(x, y, w, h, 4, 0, "UBYTE")
    return np.asarray(buf, dtype=np.uint8).reshape(h, w, 4)


def _changed(a, b):
    """Mask of pixels that differ between two same-size captures."""
    return (np.abs(a[..., :3].astype(np.int16) - b[..., :3].astype(np.int16)) > DIFF).any(axis=2)


def _bbox(mask):
    ys, xs = np.nonzero(mask)
    if len(xs) == 0:
        return None
    return int(xs.min()), int(ys.min()), int(xs.max() - xs.min() + 1), int(ys.max() - ys.min() + 1)


def _widget_height():
    """Height of one button row in pixels: Blender's U.widget_unit (20 at scale 1), set in
    WM_window_dpi_set_userdef as round(18 * scale_factor) + 2 * pixelsize."""
    system = bpy.context.preferences.system
    return round(18 * system.ui_scale) + 2 * round(system.pixel_size)


def _pad_to_widget(box, region_w, region_h):
    """Dimming changes the drawn text and icons, not always a button's background: grow the box by a quarter
    widget on each side and to at least one widget high, so the frame goes around the button."""
    x, y, w, h = box
    unit = _widget_height()
    pad = unit // 4
    x, y, w, h = x - pad, y - pad, w + 2 * pad, h + 2 * pad
    if h < unit:
        y, h = y - (unit - h) // 2, unit
    x, y = max(x, 0), max(y, 0)
    return x, y, min(w, region_w - x), min(h, region_h - y)


def _locate():
    """After the dimmed frame: compare the captures of every region."""
    pixels = _state["pixels"]
    for (phase, key), marked in list(pixels.items()):
        if phase != "on":
            continue
        plain, base = pixels.get(("off", key)), pixels.get(("base", key))
        if plain is None or plain.shape != marked.shape:
            continue
        box = _bbox(_changed(plain, marked))
        if box is None:
            continue
        if "panel" not in _state["target"]:  # a dimmed panel changes its whole background already
            box = _pad_to_widget(box, marked.shape[1], marked.shape[0])
        _state["found"][key] = box
        if base is not None and (base.shape != plain.shape or _changed(base, plain).any()):
            _state["keep_sub"] = True
    pixels.clear()


# --- 3. draw ---------------------------------------------------------------------------------

def _frame(x, y, w, h):
    shader = gpu.shader.from_builtin("POLYLINE_UNIFORM_COLOR")
    vw, vh = gpu.state.viewport_get()[2:]
    edge = FRAME_WIDTH / 2  # keep the whole line inside the region (a header is barely taller than a button)
    x0, y0 = max(x - FRAME_PAD, edge), max(y - FRAME_PAD, edge)
    x1, y1 = min(x + w + FRAME_PAD, vw - edge), min(y + h + FRAME_PAD, vh - edge)
    batch = batch_for_shader(shader, "LINE_STRIP", {"pos": [(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)]})
    gpu.state.blend_set("ALPHA")
    shader.uniform_float("viewportSize", (vw, vh))
    shader.uniform_float("lineWidth", FRAME_WIDTH)
    shader.uniform_float("color", FRAME_COLOR)
    batch.draw(shader)
    gpu.state.blend_set("NONE")


def _callback():
    region = bpy.context.region
    if region is None:
        return
    key = region.as_pointer()
    phase = _state["phase"]
    if phase in ("base", "off", "on"):
        _state["pixels"][(phase, key)] = _read_region()
    elif phase == "shown" and DRAW["frame"] and key in _state["found"] and not menu_status():
        _frame(*_state["found"][key])


def _add_handlers():
    if not _handlers:
        for space, regions in SPACES:
            for region_type in regions:
                _handlers.append((space, space.draw_handler_add(_callback, (), region_type, "POST_PIXEL")))


def _remove_handlers():
    for space, handle in _handlers:
        space.draw_handler_remove(handle, "WINDOW")  # the region type is not used to remove
    _handlers.clear()


def _redraw_all():
    for window in bpy.context.window_manager.windows:
        for area in window.screen.areas:
            for region in area.regions:
                region.tag_redraw()


def _step():
    """Timer: move to the next phase; each phase gets its own redraw."""
    phase = _state["phase"]
    if phase not in PHASES[:-1]:
        return None
    if phase == "on":
        _locate()
    _state["phase"] = PHASES[PHASES.index(phase) + 1]
    _redraw_all()
    return STEP_SECONDS if _state["phase"] != "shown" else None


# --- public ----------------------------------------------------------------------------------

def clear_menu() -> None:
    """Clear open-popup tracking immediately (e.g. when a modal watcher sees events resume after menu close)."""
    _state.update(menu_at=0.0, menu_rows=0, menu_name="", menu_wrong=False, menu_depth=0,
                  menu_expected="", menu_next_label="", menu_hit=None)


def note_viewport_event(now: float | None = None) -> bool:
    """Called when a window modal operator receives an input event. While any Blender popup menu is open, Blender's
    C popup handler consumes mouse/key events first; the first event reaching the modal operator means the menu closed."""
    now = time.monotonic() if now is None else now
    if _state.get("menu_at") and now - _state["menu_at"] >= MENU_SETTLE_SECONDS:
        clear_menu()
        return True
    return False


def show(target: dict) -> None:
    """Start pointing at target: one of prop (+ rna), operator, menu, panel. Found after about 0.5 s."""
    _state.update(target=dict(target), phase="base", pixels={}, found={}, keep_sub=False, hits=0,
                  menu_at=0.0, menu_rows=0, menu_name="", menu_wrong=False, menu_depth=0,
                  menu_expected="", menu_next_label="", menu_chain={}, menu_siblings={}, menu_hit=None)
    _wrap_classes()
    _add_handlers()
    _redraw_all()
    if not bpy.app.timers.is_registered(_step):
        bpy.app.timers.register(_step, first_interval=STEP_SECONDS)


def hide() -> None:
    _state.update(target=None, phase="idle", pixels={}, found={}, keep_sub=False,
                  menu_at=0.0, menu_rows=0, menu_name="", menu_wrong=False, menu_depth=0,
                  menu_expected="", menu_next_label="", menu_chain={}, menu_siblings={}, menu_hit=None)
    _unwrap_classes()
    _remove_handlers()
    _redraw_all()


def menu_status(now: float | None = None) -> dict | None:
    """When a Blender popup menu drew recently, report {"open", "wrong", "row", "rows", "menu", "depth", "expected",
    "next_label"}; else None."""
    now = time.monotonic() if now is None else now
    hit = _state.get("menu_hit")
    if hit and now - hit["at"] < MENU_OPEN_SECONDS:
        # Prefer the most recent menu if another menu drew later (e.g. switched from Transform back to Object or wrong menu)
        if _state.get("menu_at", 0.0) <= hit["at"] + 1e-6:
            return {
                "open": True, "wrong": bool(hit.get("wrong", False)),
                "row": hit["row"], "rows": hit["rows"], "menu": hit["menu"],
                "depth": int(hit.get("depth", 0)),
                "expected": hit.get("expected", ""),
                "next_label": hit.get("next_label", ""),
            }
    if _state.get("menu_at") and now - _state["menu_at"] < MENU_OPEN_SECONDS:
        return {
            "open": True, "wrong": bool(_state.get("menu_wrong", False)),
            "row": None, "rows": _state.get("menu_rows", 0), "menu": _state.get("menu_name", ""),
            "depth": int(_state.get("menu_depth", 0)),
            "expected": _state.get("menu_expected", ""),
            "next_label": _state.get("menu_next_label", ""),
        }
    return None


def found() -> dict:
    """Where the target is: {(area index, area type, region type): (x, y, w, h)} in window pixels,
    bottom-left origin. Empty while locating, or when the target is not on screen / not Python-drawn."""
    out = {}
    for window in bpy.context.window_manager.windows:
        for index, area in enumerate(window.screen.areas):
            for region in area.regions:
                box = _state["found"].get(region.as_pointer())
                if box:
                    out[(index, area.type, region.type)] = (region.x + box[0], region.y + box[1], box[2], box[3])
    return out


def status() -> dict:
    return {"phase": _state["phase"], "hits": _state["hits"], "keep_sub": _state["keep_sub"],
            "target": _state["target"]}

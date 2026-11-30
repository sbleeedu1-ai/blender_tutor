"""Runs inside a real Blender window (Xvfb) and plays a list of UI actions like a person would.

Started by bench/run.py:
    blender --factory-startup --enable-event-simulate <scene.blend> --python driver.py -- <job.json>

Keys and menus are simulated as real window events, so a wrong shortcut or a menu label that is
not on screen fails the same way it would for the user. Only things that need a mouse aim
(picking a mesh element, typing into one field in a panel) go through RNA, and even then the
label the answer used must match the label Blender shows for that property.

Writes <out>/result.json and screenshots, then quits.
"""

import functools
import inspect
import json
import math
import re
import subprocess
import sys
import time
import traceback
import types
from pathlib import Path

import bpy

JOB = json.loads(Path(sys.argv[sys.argv.index("--") + 1]).read_text(encoding="utf-8"))
OUT = Path(JOB["out"])
OUT.mkdir(parents=True, exist_ok=True)
# The scene runs from a copy outside OUT (bench/run.py), but for a person it sits beside the files it comes with:
# reopening it by name (File > Open "untitled.blend" after opening a library file) finds this copy.
START_BLEND = Path(bpy.data.filepath) if bpy.data.filepath else None
OUT_CROPS = []
KEY_GAP = JOB.get("key_gap", 0.3)  # seconds between key presses, as a person: popups ignore keys just after opening
TICKS = 4  # frames to let Blender handle the events of one step (Blender's own UI tests use 3-4)

# --- keys ---------------------------------------------------------------------------------

EVENT_TYPES = {e.identifier for e in bpy.types.Event.bl_rna.properties["type"].enum_items}
MODIFIERS = {"CTRL": "LEFT_CTRL", "SHIFT": "LEFT_SHIFT", "ALT": "LEFT_ALT", "CMD": "OSKEY", "OSKEY": "OSKEY"}
KEY_ALIASES = {
    "ESC": "ESC", "ENTER": "RET", "RETURN": "RET", "SPACE": "SPACE", "TAB": "TAB", "DEL": "DEL", "DELETE": "DEL",
    "BACKSPACE": "BACK_SPACE", "HOME": "HOME", "END": "END", "UP": "UP_ARROW", "DOWN": "DOWN_ARROW",
    "LEFT": "LEFT_ARROW", "RIGHT": "RIGHT_ARROW", "PAGEUP": "PAGE_UP", "PAGEDOWN": "PAGE_DOWN",
    "0": "ZERO", "1": "ONE", "2": "TWO", "3": "THREE", "4": "FOUR", "5": "FIVE", "6": "SIX", "7": "SEVEN",
    "8": "EIGHT", "9": "NINE", "-": "MINUS", "=": "EQUAL", ".": "PERIOD", ",": "COMMA", "/": "SLASH",
    "`": "ACCENT_GRAVE", "~": "ACCENT_GRAVE", "[": "LEFT_BRACKET", "]": "RIGHT_BRACKET", ";": "SEMI_COLON",
    "'": "QUOTE", "\\": "BACK_SLASH",
    "NUM0": "NUMPAD_0", "NUM1": "NUMPAD_1", "NUM2": "NUMPAD_2", "NUM3": "NUMPAD_3", "NUM4": "NUMPAD_4",
    "NUM5": "NUMPAD_5", "NUM6": "NUMPAD_6", "NUM7": "NUMPAD_7", "NUM8": "NUMPAD_8", "NUM9": "NUMPAD_9",
    "NUM.": "NUMPAD_PERIOD", "NUM/": "NUMPAD_SLASH", "NUM*": "NUMPAD_ASTERIX", "NUM-": "NUMPAD_MINUS",
    "NUM+": "NUMPAD_PLUS", "NUMENTER": "NUMPAD_ENTER",
}
TEXT_KEYS = {  # character -> (event type, shift) for typing numbers and plain text
    **{c: (KEY_ALIASES[c], False) for c in "0123456789-=.,/;'[]\\`"},
    **{c: (c.upper(), False) for c in "abcdefghijklmnopqrstuvwxyz"},
    **{c: (c, True) for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ"},
    " ": ("SPACE", False), "_": ("MINUS", True), "+": ("EQUAL", True), "*": ("EIGHT", True),
    "(": ("NINE", True), ")": ("ZERO", True), ":": ("SEMI_COLON", True), "!": ("ONE", True),
}


class Input:
    """Window events, the same way Blender's UI tests make them (tests/python/ui_simulate)."""

    def __init__(self, window):
        self.x, self.y = window.width // 2, window.height // 2
        self.last_key = 0.0

    @property
    def window(self):
        # Looked up on every event: File > Open replaces the window, and the old one crashes Blender (11-29 F26).
        return window()

    def gap(self):
        """Generator: wait until KEY_GAP has passed since the last key press."""
        while time.time() - self.last_key < KEY_GAP:
            yield

    def move(self, x, y):
        self.x, self.y = int(x), int(y)
        self.window.event_simulate(type="MOUSEMOVE", value="NOTHING", x=self.x, y=self.y)

    def _send(self, event_type, value, held, unicode=None):
        self.window.event_simulate(
            type=event_type, value=value, unicode=unicode,
            shift="LEFT_SHIFT" in held, ctrl="LEFT_CTRL" in held, alt="LEFT_ALT" in held, oskey="OSKEY" in held,
            x=self.x, y=self.y,
        )

    def combo(self, mods, key, unicode=None):
        self.last_key = time.time()
        held = set()
        for m in mods:
            held.add(m)
            self._send(m, "PRESS", held)
        self._send(key, "PRESS", held, unicode=unicode)
        self._send(key, "RELEASE", held)
        for m in reversed(mods):
            held.discard(m)  # Blender keeps a modifier held when its own release event still carries it
            self._send(m, "RELEASE", held)

    def text_unicode(self, text):
        for ch in text:
            self._send("F24", "PRESS", set(), unicode=ch)
            self._send("F24", "RELEASE", set())


# Settings the UI keeps out of undo: the screen and its editors (shading, overlays), window, workspace, Preferences.
_NO_UNDO_IDS = (bpy.types.Screen, bpy.types.WindowManager, bpy.types.WorkSpace)


def push_panel_edit(target, name):
    """A panel edit of scene data is an undo step, as in the UI. Without it the next F9/redo or Ctrl+Z also takes
    the edit back. Edits the UI does not record (target above) get no step, or Ctrl+Z would undo nothing."""
    owner = getattr(target, "id_data", None)
    if owner is None or isinstance(owner, _NO_UNDO_IDS):
        return
    bpy.ops.ed.undo_push(message=name)


def parse_keys(spec):
    """'Ctrl+Shift+A' -> (['LEFT_CTRL','LEFT_SHIFT'], 'A', unicode). Raises ValueError for unknown keys."""
    s = spec.strip().replace(" + ", "+")
    tail = []
    for name in ("NUMPAD+", "NUM+"):  # "Num+" / "Ctrl+Num+": the key itself ends in "+"
        if s.upper().endswith(name) and (len(s) == len(name) or s[-len(name) - 1] == "+"):
            s, tail = s[:-len(name)].rstrip("+"), ["NUM+"]
            break
    parts = [p.strip() for p in s.split("+")] + tail if s else tail
    if s.endswith("++") and not tail:
        parts = parts[:-2] + ["+"]
    *mods, key = [p for p in parts if p != ""] or [spec]
    mod_types = []
    for m in mods:
        if m.upper() not in MODIFIERS:
            raise ValueError(f"unknown modifier {m!r} in {spec!r}")
        mod_types.append(MODIFIERS[m.upper()])
    up = key.upper().replace(" ", "")
    if up.startswith("NUMPAD"):
        up = "NUM" + up[len("NUMPAD"):]
    event = KEY_ALIASES.get(up) or (up if up in EVENT_TYPES else None)
    if event is None:
        raise ValueError(f"unknown key {key!r} in {spec!r}")
    unicode = None
    if not ({"LEFT_CTRL", "LEFT_ALT", "OSKEY"} & set(mod_types)) and len(key) == 1 and key.isprintable():
        unicode = key.upper() if "LEFT_SHIFT" in mod_types else key.lower()
    return mod_types, event, unicode


# --- places on screen ---------------------------------------------------------------------

def window():
    return bpy.data.window_managers[0].windows[0]


def area_of(kind):
    for area in window().screen.areas:
        if area.type == kind:
            return area
    return None


def area_center(area):
    region = next((r for r in area.regions if r.type == "WINDOW"), None) or area
    return region.x + region.width // 2, region.y + region.height // 2


def context_for(kind="VIEW_3D"):
    area = area_of(kind)
    if area is None:
        return {}
    region = next(r for r in area.regions if r.type == "WINDOW")
    return {"window": window(), "area": area, "region": region, "screen": window().screen}


# --- labels -------------------------------------------------------------------------------

def shown_names(prop):
    """Names a person can see for an RNA property: English and the current UI translation."""
    names = {prop.name}
    ctx = getattr(prop, "translation_context", "*") or "*"
    names.add(bpy.app.translations.pgettext_iface(prop.name, ctx))
    return {n.strip().lower() for n in names if n}


def op_item_names(op):
    """Texts a menu item that ran `op` can show: (operator names, names of its chosen enum values)."""
    tr = bpy.app.translations.pgettext_iface
    names = {op.name, tr(op.name)}
    items = set()
    if not hasattr(op.properties, "bl_rna"):  # object.transform_apply has its own option named "properties"
        return names, items
    for p in op.properties.bl_rna.properties:
        if p.type == "ENUM" and not p.is_enum_flag and p.identifier != "rna_type":
            item = p.enum_items.get(getattr(op.properties, p.identifier, ""), None)
            if item:
                items |= {item.name, tr(item.name)}
                # items such as Ctrl+P "Object (Keep Transform)" put a ticked option in parentheses
                for b in op.properties.bl_rna.properties:
                    if b.type == "BOOLEAN" and getattr(op.properties, b.identifier, False):
                        items |= {f"{item.name} ({b.name})", f"{tr(item.name)} ({tr(b.name)})"}
    names = {n for n in names if n}
    return names, items


def close_label(label, name):
    """The label is the item text, or part of the operator name (Shift+A "Cube" runs "Add Cube")."""
    a = re.sub(r"[^\w]+", "", label.lower())
    b = re.sub(r"[^\w]+", "", name.lower())
    return bool(a) and a in b


LABELS = json.loads((Path(__file__).resolve().parents[2] / "content" / "ui_labels.json").read_text(encoding="utf-8"))


def label_matches(label, prop, owner=None):
    want = label.strip().lower()
    names = shown_names(prop)
    if owner is not None:
        key = f"{owner.bl_rna.identifier}.{prop.identifier}"
        names |= {a.lower() for a in LABELS.get(key, [])}
        if isinstance(owner, bpy.types.NodeSocket) and prop.identifier == "default_value":
            names |= {owner.name.lower(), bpy.app.translations.pgettext_iface(owner.name).lower()}
    return want in names


def label_problem(label, prop, owner):
    """None if the label fits; a message if it is clearly another field. Panels often show text that is not
    the RNA name (Bevel 'Amount' is width), so an unknown label is only a warning unless it is the name of
    a different property of the same thing."""
    if label_matches(label, prop, owner):
        return None
    want = label.strip().lower()
    for other in owner.bl_rna.properties:
        if other.identifier != prop.identifier and label_matches(want, other, owner):
            return f"label {label!r} is the field {other.identifier}, not {prop.identifier}"
    return ""


# --- what happened ------------------------------------------------------------------------

def operator_log():
    return [op.bl_idname for op in bpy.context.window_manager.operators]


def xray_on():
    """Box / circle / lasso select reach hidden elements: X-Ray in Solid, or Wireframe's own X-Ray."""
    area = area_of("VIEW_3D")
    if area is None:
        return False
    sh = area.spaces[0].shading
    return bool((sh.type == "SOLID" and sh.show_xray) or (sh.type == "WIREFRAME" and sh.show_xray_wireframe))


OP_LOG = []  # every operator that registered during the steps, with the X-Ray state when it did
_op_seen = None  # pointers of the operators known at the last tick; None = not recording


def note_ops():
    """Called on every timer tick, so the X-Ray state is the one at the moment the operator finished."""
    global _op_seen
    if _op_seen is None:
        return
    ops = list(bpy.context.window_manager.operators)
    now = {o.as_pointer() for o in ops}
    for o in ops:
        if o.as_pointer() not in _op_seen:
            OP_LOG.append({"op": o.bl_idname, "xray": xray_on()})
    _op_seen = now


def screenshot(name):
    path = OUT / f"{name}.png"
    subprocess.run(["import", "-window", "root", str(path)], check=False, timeout=20)
    return path.name


# --- reading the screen -------------------------------------------------------------------

def crop_screen(x, y, w, h, name):
    full = OUT / f"{name}_full.png"
    crop = OUT / f"{name}.png"
    subprocess.run(["import", "-window", "root", str(full)], check=True, timeout=20)
    part = crop.with_suffix(".part.png")  # the runner watches for the finished name
    # -strip and no date chunks: the same picture gives the same bytes, so the reading cache (keyed by its hash)
    # finds it again; with the time inside, every run made new keys (11-30: same pixels, different hash)
    subprocess.run(["convert", str(full), "-crop", f"{w}x{h}+{max(x, 0)}+{max(y, 0)}", "+repage", "-resize", "200%",
                    "-strip", "-define", "png:exclude-chunks=date,time", str(part)], check=True, timeout=20)
    part.rename(crop)
    full.unlink(missing_ok=True)
    return crop.name


def ask_runner(crop_name):
    """Ask the runner (outside Blender, it has the vision model) to read a picture; wait for its answer file."""
    answer = OUT / (Path(crop_name).stem + ".json")
    t0 = time.time()
    while not answer.exists():
        if time.time() - t0 > 120:
            raise StepError(f"no reading of {crop_name} from the runner")
        yield
    return json.loads(answer.read_text(encoding="utf-8"))


def split_path(text):
    import re
    text = re.sub(r"\([^)]*\)", "", text or "")  # shortcut hints like (Ctrl A)
    parts = re.split(r"\s*(?:>|▸|»|›|->)\s*", text)
    return [re.sub(r"[^\w&]+", " ", p).strip().lower() for p in parts if p.strip()]


def same_path(shown, want):
    """Same words in the same order. The screen is read by a vision model, so a letter that differs is the
    answer's mistake ("Rotations"), which a person would not find either."""
    return [p.replace(" ", "") for p in shown] == [p.replace(" ", "") for p in want]


# --- which menu is open, and what is in it ------------------------------------------------

LAST_KEY = None  # (mods, event type, area kind, mode) of the last key chord: it tells which menu `pick` sees
PENDING_DIALOG = None  # label of the menu/search item whose run left nothing yet (its options dialog may be open)
CONFIRMED_DIALOG = None  # label of the item whose options dialog the last menu/search step confirmed with OK
MODE_KEYMAPS = {
    "OBJECT": "Object Mode", "EDIT_MESH": "Mesh", "EDIT_CURVE": "Curve", "EDIT_SURFACE": "Curve",
    "EDIT_TEXT": "Font", "EDIT_ARMATURE": "Armature", "EDIT_METABALL": "Metaball", "EDIT_LATTICE": "Lattice",
    "EDIT_CURVES": "Curves", "EDIT_POINTCLOUD": "Point Cloud", "POSE": "Pose", "SCULPT": "Sculpt",
    "PAINT_WEIGHT": "Weight Paint", "PAINT_VERTEX": "Vertex Paint", "PAINT_TEXTURE": "Image Paint",
    "PARTICLE": "Particle", "SCULPT_CURVES": "Sculpt Curves",
}
PIE_KEYS = ["NUMPAD_4", "NUMPAD_6", "NUMPAD_2", "NUMPAD_8", "NUMPAD_7", "NUMPAD_9", "NUMPAD_1", "NUMPAD_3"]
# a pie fills its slots in this order: W, E, S, N, NW, NE, SW, SE; numpad keys pick a direction


def keymaps_for(area_kind, mode):
    """Keymaps in the order Blender asks them for a key over this area (mode keymaps before the editor's)."""
    kms = bpy.context.window_manager.keyconfigs.active.keymaps
    names = []
    if area_kind == "VIEW_3D":
        names += [MODE_KEYMAPS.get(mode), "Object Non-modal"]
    if area_kind == "IMAGE_EDITOR" and mode == "EDIT_MESH":
        names.append("UV Editor")
    names += [km.name for km in kms if km.space_type == area_kind and "Generic" not in km.name]
    names += [km.name for km in kms if km.space_type == area_kind and "Generic" in km.name]
    names += ["Frames", "Window", "Screen"]
    return [kms[n] for n in names if n and n in kms]


def opened_by(chord):
    """The keymap item a key chord ran, as ('pie' | 'menu', menu class name) or ('op', operator idname, item)."""
    if chord is None:
        return None
    mods, key, area_kind, mode = chord
    want = {"shift": "LEFT_SHIFT" in mods, "ctrl": "LEFT_CTRL" in mods, "alt": "LEFT_ALT" in mods,
            "oskey": "OSKEY" in mods}
    for km in keymaps_for(area_kind, mode):
        for kmi in km.keymap_items:
            if not kmi.active or kmi.type != key or kmi.value not in ("PRESS", "CLICK") or kmi.key_modifier != "NONE":
                continue
            if not kmi.any and any(getattr(kmi, m) not in (-1, int(v)) for m, v in want.items()):
                continue
            if kmi.idname == "wm.call_menu_pie":
                return ("pie", kmi.properties.name)
            if kmi.idname == "wm.call_menu":
                return ("menu", kmi.properties.name)
            return ("op", kmi.idname, kmi)
    return None


def _norm(text):
    return re.sub(r"[^\w]+", "", (text or "").lower())


def _texts(*names):
    tr = bpy.app.translations.pgettext_iface
    # operator names are translated in the "Operator" context (Clear Mask -> 마스크를 지우기)
    return {_norm(n) for name in names if name for n in (name, tr(name), tr(name, "Operator"))} - {""}


class _Props:
    """What a menu's draw() sets on an operator button (props.type = 'X'); kept to compare with what ran."""

    def __init__(self):
        object.__setattr__(self, "values", {})

    def __setattr__(self, name, value):
        self.values[name] = value

    def __getattr__(self, name):
        return _Props()


class _Layout:
    """Stands in for UILayout while a menu's draw() runs, so the bench learns the menu's items in order
    (labels as shown and the operator each runs) without reading the screen."""

    GROUPS = {"row", "column", "box", "split", "grid_flow", "column_flow", "menu_pie"}

    def __init__(self, depth=0):
        self.items = []  # {"names": normalized labels, "op": idname | None, "props": {}, "sub": _Layout, "kind"}
        self.depth = depth

    def _add(self, kind, names=(), op=None, sub=None, props=None):
        self.items.append({"kind": kind, "names": names, "op": op, "sub": sub, "props": props or {}})

    def __getattr__(self, name):  # layout settings (operator_context, enabled...) and templates: no item
        if name.startswith("__"):
            raise AttributeError(name)
        if name in self.GROUPS:
            def group(*args, **kw):
                sub = _Layout(self.depth)
                self._add("group", sub=sub)
                return sub
            return group
        return lambda *args, **kw: _Layout(self.depth)

    def operator(self, operator, text=None, *args, **kw):
        props = _Props()
        self._add("op", _texts(text) if text else _texts(*_op_rna_names(operator)), op=operator, props=props.values)
        return props

    def operator_enum(self, operator, property, **kw):
        for item in _op_rna(operator).properties[property].enum_items:
            self._add("op", _texts(item.name), op=operator, props={property: item.identifier})

    def operator_menu_enum(self, operator, property, text=None, **kw):
        prop = _op_rna(operator).properties[property]
        sub = _Layout(self.depth + 1)
        for item in prop.enum_items:
            sub._add("op", _texts(item.name), op=operator, props={property: item.identifier})
        self._add("menu", _texts(text or prop.name), sub=sub)
        return _Props()

    def prop(self, data, property, text=None, expand=False, **kw):
        prop = data.bl_rna.properties[property]
        if prop.type == "ENUM" and expand and not prop.is_enum_flag:
            for item in prop.enum_items:
                self._add("prop", _texts(item.name))
        else:
            self._add("prop", _texts(text or prop.name))

    def prop_enum(self, data, property, value, text=None, **kw):
        item = data.bl_rna.properties[property].enum_items.get(value)
        self._add("prop", _texts(text or (item.name if item else value)))

    def props_enum(self, data, property):
        for item in data.bl_rna.properties[property].enum_items:
            self._add("prop", _texts(item.name))

    def prop_menu_enum(self, data, property, text=None, **kw):
        prop = data.bl_rna.properties[property]
        sub = _Layout(self.depth + 1)
        for item in prop.enum_items:
            sub._add("prop", _texts(item.name))
        self._add("menu", _texts(text or prop.name), sub=sub)

    def menu(self, menu, text=None, **kw):
        cls = getattr(bpy.types, menu, None)
        sub = draw_menu(menu, self.depth + 1) if self.depth < 3 else None
        self._add("menu", _texts(text or getattr(cls, "bl_label", menu)), sub=sub)

    def menu_contents(self, menu):
        sub = draw_menu(menu, self.depth + 1)
        if sub:
            self.items += sub.items

    def label(self, text="", **kw):
        self._add("label", _texts(text))

    def separator(self, *args, **kw):
        self._add("separator")

    separator_spacer = separator


@functools.cache
def _unregistered_ops():
    """Shown name -> idname of operators that leave no record when they run (no REGISTER option)."""
    out = {}
    for mod in dir(bpy.ops):
        for name in dir(getattr(bpy.ops, mod)):
            rna = getattr(getattr(bpy.ops, mod), name).get_rna_type()
            if "REGISTER" not in getattr(getattr(bpy.ops, mod), name).bl_options:
                for t in _texts(rna.name):
                    out.setdefault(t, f"{mod}.{name}")
    return out


def unregistered_op_named(text):
    return _unregistered_ops().get(_norm(text))


def _op_rna(idname):
    mod, name = idname.split(".")
    return getattr(getattr(bpy.ops, mod), name).get_rna_type()


def _op_rna_names(idname):
    rna = _op_rna(idname)
    return (rna.name, bpy.app.translations.pgettext_iface(rna.name, rna.translation_context))


class _MenuSelf:
    """`self` for a menu class's draw(): its layout is the recorder, other attributes come from the class."""

    def __init__(self, cls, layout):
        self._cls, self.layout = cls, layout

    def __getattr__(self, name):
        value = getattr(self._cls, name)
        return types.MethodType(value, self) if inspect.isfunction(value) else value


def draw_menu(name, depth=0, area_kind="VIEW_3D"):
    """Items of a Python menu class, by running its draw() on the recorder. None if it cannot be read
    (a menu drawn in C, or a draw() that needs a real layout)."""
    cls = getattr(bpy.types, name, None)
    draw = getattr(cls, "draw", None)
    if not inspect.isfunction(draw):
        return None
    layout = _Layout(depth)
    try:  # the recorder is not a real layout: a draw() it cannot follow just leaves the menu unknown
        with bpy.context.temp_override(**context_for(area_kind)):
            draw(_MenuSelf(cls, layout), bpy.context)
    except Exception as exc:
        print(f"bench: cannot read menu {name}: {type(exc).__name__}: {exc}")
        return None
    return layout


def flat_items(layout):
    """A list menu's clickable rows, groups opened up (as a person sees them)."""
    for it in layout.items:
        if it["kind"] == "group":
            yield from flat_items(it["sub"])
        else:
            yield it


def find_item(layout, parts):
    """The item for 'Mesh > Cylinder' (or just 'Cylinder', also inside submenus, nearest first)."""
    want = _norm(parts[0])
    rows = list(flat_items(layout))
    if len(parts) > 1:
        for it in rows:
            if it["kind"] == "menu" and want in it["names"] and it["sub"]:
                hit = find_item(it["sub"], parts[1:])
                if hit:
                    return hit
        return None
    for it in rows:
        if it["kind"] in ("op", "prop") and want in it["names"]:
            return it
    for it in rows:
        if it["kind"] == "menu" and it["sub"]:
            hit = find_item(it["sub"], parts)
            if hit:
                return hit
    return None


def pie_slots(layout):
    """The pie's slots in order (the items of layout.menu_pie())."""
    pie = next((it["sub"] for it in layout.items if it["kind"] == "group"), None)
    return pie.items if pie else []


def op_matches(op, idname, props):
    """The operator that ran is this menu item: same operator and the options the item sets."""
    if not op_matches_name(op.bl_idname, idname):
        return False
    for k, v in props.items():
        got = getattr(op.properties, k, None)
        if isinstance(v, (set, frozenset)):
            got = set(got or ())
        if got != v:
            return False
    return True


def read_popup(inp):
    """Rows of a popup menu built in C (Ctrl+P Set Parent To ...), read off the screen by the runner."""
    k = bpy.context.preferences.view.ui_scale
    w, h = int(800 * k), int(560 * k)
    x = max(0, min(window().width - w, inp.x - w // 2))
    y = max(0, min(window().height - h, window().height - inp.y - h // 2))
    crop = crop_screen(x, y, w, h, f"popup_{len(OUT_CROPS):02d}")
    OUT_CROPS.append(crop)
    rows = yield from ask_runner(crop)
    return crop, rows


def pick(inp, action, log):
    """Choose an item of the menu that is open now, as a person does: type to search where the menu searches,
    a numpad direction in a pie, arrow keys in a popup that does not search; then make sure the item that ran
    is the one the label names."""
    global CONFIRMED_DIALOG
    label = action["label"]
    parts = [p.strip() for p in label.split(">") if p.strip()]
    opened = opened_by(LAST_KEY)
    log["menu"] = list(opened[:2]) if opened else None
    area_kind = LAST_KEY[2] if LAST_KEY else "VIEW_3D"
    tree = draw_menu(opened[1], area_kind=area_kind) if opened and opened[0] in ("pie", "menu") else None
    hit = find_item(tree, parts) if tree else None
    ops = bpy.context.window_manager.operators
    before = len(ops)
    checked = False  # the item that ran is known to be the labelled one
    if _norm(parts[-1]) not in ("ok", "확인"):
        CONFIRMED_DIALOG = None  # only the very next OK is that dialog's click
    elif CONFIRMED_DIALOG:
        # The step just before already clicked OK in its item's options dialog: this is that click. The key that
        # opened that item's menu (U for Smart UV Project) still names the menu here, so `opened` is not asked
        # (11-29 E21·G15: "U > Smart UV Project > OK" failed with "nothing ran after picking 'OK'").
        log["dialog_ok"] = f"already confirmed by the step that opened {CONFIRMED_DIALOG!r}"
        CONFIRMED_DIALOG = None
        return
    if _norm(parts[-1]) in ("ok", "확인") and opened is None and PENDING_DIALOG and not window().modal_operators:
        # The OK button of the options dialog the previous menu/search step opened (Smart UV Project): Enter
        # confirms it and runs that item, whose name is not "OK". The operator that ran must be that item.
        item = PENDING_DIALOG
        yield from press_enter(inp, before)
        ran = list(bpy.context.window_manager.operators)[before:]
        log["ran"] = [o.bl_idname for o in ran]
        if not ran:
            raise StepError(f"nothing ran after pressing {label!r} (no options dialog was open)")
        names, items = op_item_names(ran[-1])
        if not any(close_label(item, n) for n in names | items):
            raise StepError(f"pressing {label!r} ran {sorted(names)}, not the dialog of {item!r}")
        log["dialog_ok"] = True
        return
    if opened and opened[0] == "pie":
        if tree is None:
            raise StepError(f"cannot read the pie menu {opened[1]}")
        slots = pie_slots(tree)
        slot = next((i for i, it in enumerate(slots) if it["kind"] in ("op", "prop") and _norm(parts[-1])
                     in it["names"]), None)
        if slot is None or slot >= len(PIE_KEYS):
            raise StepError(f"{label!r} is not an item of the pie menu {opened[1]}")
        hit = slots[slot]
        yield from inp.gap()
        inp.combo([], PIE_KEYS[slot])
        yield
        yield
    elif opened and opened[0] == "op" and _norm(parts[-1]) in _texts(*_op_rna_names(opened[1])):
        yield from press_enter(inp, before)  # a confirmation popup ("Delete selected objects?" -> Delete)
        hit = {"kind": "op", "op": opened[1], "props": {}}
    elif opened and opened[0] == "op":
        # A popup built in C does not search by typing (letters run the item they underline), so read its rows
        # and walk to the labelled one with the arrow keys.
        for _ in range(3):
            yield
        crop, rows = yield from read_popup(inp)
        log["popup_crop"], log["shown"] = crop, rows
        row = next((i for i, r in enumerate(rows) if _norm(r) and _norm(r) in _texts(parts[-1])), None)
        if row is None:
            inp.combo([], "ESC")
            yield
            raise StepError(f"{label!r} is not in the open menu; it shows {rows!r}")
        for chord in ["HOME"] + ["DOWN_ARROW"] * row:
            yield from inp.gap()
            inp.combo([], chord)
            yield
        yield from press_enter(inp, before)
        checked = True
    else:
        # Blender menus search as you type after Space (status bar "Space: Search"); the search also finds
        # items inside submenus, so type the last part of "Mesh > Cylinder".
        yield from inp.gap()
        inp.combo([], "SPACE")
        yield
        inp.text_unicode(parts[-1])
        yield
        yield
        inp.combo([], "RET")
        yield
        yield
        if len(bpy.context.window_manager.operators) <= before and not window().modal_operators:
            # The item opened its options dialog (Smart UV Project, Lightmap Pack): a person clicks OK with the
            # shown values.
            yield from press_enter(inp, before)
            if len(bpy.context.window_manager.operators) > before:
                log["dialog_ok"] = True
                CONFIRMED_DIALOG = parts[-1]
    ops = bpy.context.window_manager.operators
    ran = list(ops)[before:] if len(ops) > before else []
    log["ran"] = [o.bl_idname for o in ran]
    want_op = hit.get("op") if hit else None
    if not ran:
        modal = [o.bl_idname for o in window().modal_operators]
        if modal:
            # A modal tool (Loop Cut, Knife) registers only when finished. A Python menu item such as Extrude
            # Faces Along Normals starts another operator's modal (shrink/fatten), so any running modal counts.
            log["modal"] = modal
            return
        if action.get("expect_op", not (hit and hit["kind"] == "prop")):
            raise StepError(f"nothing ran after picking {label!r} (is it in the open menu?)")
        return
    if want_op:
        if not op_matches(ran[-1], want_op, hit.get("props", {})):
            raise StepError(f"picking {label!r} ran {ran[-1].bl_idname}, not the menu's item ({want_op})")
        return
    names, items = op_item_names(ran[-1])
    # Only an operator with a chosen enum value tells which row ran when the row was found on screen; without
    # knowing the menu's items, the operator's own name must fit the label.
    if (items or not checked) and not any(close_label(parts[-1], n) for n in names | items):
        raise StepError(f"picking {label!r} ran {sorted(names)} instead (wrong item, or a menu that does not "
                        "search by typing)")


def press_enter(inp, before):
    """Enter in an open popup. Under Xvfb a popup now and then ignores the Enter (about one run in three, with
    the same events in Blender's event log; cause not found) and stays open, so press again while nothing ran."""
    for _ in range(3):
        yield from inp.gap()
        inp.combo([], "RET")
        yield
        yield
        if len(bpy.context.window_manager.operators) > before:
            return


def op_matches_name(bl_idname, idname):
    mod, name = idname.split(".")
    return bl_idname == f"{mod.upper()}_OT_{name}"


# --- node editors -------------------------------------------------------------------------

def eval_owner(expr):
    return eval(expr, {"bpy": bpy, "C": bpy.context, "D": bpy.data,
                       "view3d": lambda: area_of("VIEW_3D").spaces[0]})


SOCKET_EXPR = re.compile(r"^(?P<node>.+)\.(?P<side>inputs|outputs)\[(?P<q>['\"])(?P<name>.+)(?P=q)\]$")


def set_owner(expr, log):
    """The thing a `set` step changes. A node socket the answer names as the manual does ("Glare Type") when 5.2
    shows it shorter ("Type") is the one socket whose name is close to it, as fields get with close_label."""
    m = SOCKET_EXPR.match(expr.strip())
    if m is None:
        return eval_owner(expr)
    node = eval_owner(m["node"])
    if not isinstance(node, bpy.types.Node):
        return eval_owner(expr)
    socks, name = getattr(node, m["side"]), m["name"]
    if name in socks:
        return socks[name]
    tr = bpy.app.translations.pgettext_iface
    close = [s for s in socks if not s.is_unavailable
             and any(close_label(name, n) or close_label(n, name) for n in (s.name, tr(s.name)))]
    shown = [s.name for s in socks if not s.is_unavailable]
    if len(close) != 1:
        raise StepError(f"node {node.name!r} has no {m['side'][:-1]} socket {name!r}"
                        + (f"; it is close to several: {[s.name for s in close]}" if close else f"; it shows {shown}"))
    log["socket_redirect"] = f"{name!r} -> {close[0].name!r}"
    return close[0]


def node_tree(expr):
    tree = eval_owner(expr)
    if not isinstance(tree, bpy.types.NodeTree):
        raise StepError(f"{expr} is not a node tree")
    return tree


def node_type_names(node_cls):
    """Names a person sees for a node type: the Add menu / header name, English and translated."""
    rna = node_cls.bl_rna
    names = {rna.name, getattr(node_cls, "bl_label", "") or ""}
    return _texts(*names) | _texts(*(bpy.app.translations.pgettext_iface(n, rna.translation_context) for n in names))


def find_node(tree, text):
    """A node the answer names: its name, its label, or (when only one) its type's shown name."""
    for n in tree.nodes:
        if n.name == text:
            return n
    want = _norm(text)
    by_label = [n for n in tree.nodes if n.label and _norm(n.label) == want]
    by_type = [n for n in tree.nodes if want in node_type_names(type(n))]
    for found in (by_label, by_type):
        if len(found) == 1:
            return found[0]
        if len(found) > 1:
            raise StepError(f"{text!r} is more than one node: {[n.name for n in found]}")
    return None


def find_socket(node, text, outputs):
    """A visible socket of the node by its shown name (English or translated) or identifier; the first of
    several with the same name, as the top one on screen."""
    want = _norm(text)
    for s in (node.outputs if outputs else node.inputs):
        if s.is_unavailable or s.hide:
            continue
        if s.identifier == text or want in _texts(s.name):
            return s
    return None


def node_socket(tree, spec, outputs):
    """'Image Texture.Alpha' -> the socket. Node names may hold dots (Math.001), so try each split."""
    parts = spec.split(".")
    for i in range(len(parts) - 1, 0, -1):
        node = find_node(tree, ".".join(parts[:i]))
        if node is None:
            continue
        sock = find_socket(node, ".".join(parts[i:]), outputs)
        if sock is None:
            side = "output" if outputs else "input"
            shown = [s.name for s in (node.outputs if outputs else node.inputs) if not s.is_unavailable and not s.hide]
            raise StepError(f"node {node.name!r} has no {side} socket {'.'.join(parts[i:])!r}; it shows {shown}")
        return sock
    raise StepError(f"no node for {spec!r} in {tree.name}; nodes are {[n.name for n in tree.nodes]}")


def add_node(action):
    """Drag a node in from the Add menu: it lands selected and active, left of the nodes already there."""
    tree = node_tree(action["tree"])
    cls = getattr(bpy.types, action["type"], None)
    if cls is None or not issubclass(cls, bpy.types.Node):
        raise StepError(f"no node type {action['type']!r}")
    label = action.get("label") or ""
    if _norm(label) not in node_type_names(cls):
        raise StepError(f"node {action['type']} shows as {cls.bl_rna.name!r}, not {label!r}")
    # The class poll() is False for nodes shared between trees (Math, Vector Math, Separate XYZ in Geometry
    # Nodes) although the Add menu offers them; nodes.new refuses exactly the ones the tree cannot take
    # (Image Texture in Geometry Nodes). Checked by running it, 11-29 dev5 G05.
    try:
        node = tree.nodes.new(action["type"])
    except RuntimeError as e:
        raise StepError(f"a {action['type']} node cannot go into the {tree.bl_idname} tree {tree.name}") from e
    for n in tree.nodes:
        n.select = n == node
    if action.get("location"):
        node.location = action["location"]
    else:
        others = [n for n in tree.nodes if n != node]
        node.location = (min((n.location.x for n in others), default=0) - 300, 0)
    node.select = True
    tree.nodes.active = node
    return node.name


def select_node(action):
    """Click a node (Shift+click with "extend"): selected and active, as the node a bake writes into."""
    tree = node_tree(action["tree"])
    node = find_node(tree, action["node"])
    if node is None:
        raise StepError(f"no node {action['node']!r} in {tree.name}; nodes are {[n.name for n in tree.nodes]}")
    if not action.get("extend"):
        for n in tree.nodes:
            n.select = False
    node.select = True
    tree.nodes.active = node
    return node.name


def link_nodes(action):
    """Drag from an output socket to an input socket; an input takes one link, so an old one is replaced."""
    tree = node_tree(action["tree"])
    src = node_socket(tree, action["from"], outputs=True)
    dst = node_socket(tree, action["to"], outputs=False)
    tree.links.new(src, dst)
    return f"{src.node.name}.{src.name} -> {dst.node.name}.{dst.name}"


def unlink_nodes(action):
    """Ctrl+right-drag across a link (or drag it off the input): remove the links into `to` (from `from`)."""
    tree = node_tree(action["tree"])
    dst = node_socket(tree, action["to"], outputs=False)
    src = node_socket(tree, action["from"], outputs=True) if action.get("from") else None
    gone = [lk for lk in tree.links if lk.to_socket == dst and (src is None or lk.from_socket == src)]
    if not gone:
        raise StepError(f"no link into {action['to']!r}" + (f" from {action['from']!r}" if src else ""))
    for lk in gone:
        tree.links.remove(lk)
    return len(gone)


def nodes_modifier_input(mod, prop):
    """A Geometry Nodes modifier input named by the answer (as the panel shows it, or its identifier) ->
    (the input's struct, 'value'). 5.2 keeps the values at modifier.properties.inputs.<identifier>.value."""
    want = prop.strip()
    if want.startswith("[") and want.endswith("]"):  # ["Input_1"], the old id-property form
        want = want[1:-1].strip("'\"")
    if mod.node_group is None:
        return None
    for it in mod.node_group.interface.items_tree:
        if it.item_type == "SOCKET" and it.in_out == "INPUT" and (it.identifier == want
                                                                    or _norm(want) in _texts(it.name)):
            sock = getattr(mod.properties.inputs, it.identifier, None)
            if sock is not None and hasattr(sock, "value"):
                return sock
    return None


def set_median(action):
    """N panel > Item > Median (one vertex: Vertex) X / Y / Z in Edit Mode: move the selected vertices so their
    median on that axis is the value. "space" is the panel's Global / Local toggle; it opens on Local."""
    ob = bpy.context.edit_object
    if ob is None or ob.type != "MESH":
        raise StepError("the Median fields are in the N panel in mesh Edit Mode")
    import bmesh
    from mathutils import Vector
    axis = "xyz".index(action["axis"].lower())
    space = action.get("space", "local").lower()
    if space not in ("global", "local"):
        raise StepError(f"space is 'global' or 'local', not {space!r}")
    bm = bmesh.from_edit_mesh(ob.data)
    sel = [v for v in bm.verts if v.select]
    if not sel:
        raise StepError("no vertices are selected, so the panel shows no Median")
    mw = ob.matrix_world
    pts = [mw @ v.co if space == "global" else v.co.copy() for v in sel]
    median = sum(pts, Vector()) / len(pts)
    delta = Vector()
    delta[axis] = action["value"] - median[axis]
    if space == "global":
        delta = mw.inverted().to_3x3() @ delta
    for v in sel:
        v.co += delta
    bmesh.update_edit_mesh(ob.data)
    return len(sel)


# --- actions ------------------------------------------------------------------------------

def run_action(inp, action, log):
    """Generator: perform one action, yielding so Blender can process the events."""
    global LAST_KEY, PENDING_DIALOG, CONFIRMED_DIALOG
    kind = action["do"]
    if kind not in ("key", "pick", "wait"):
        LAST_KEY = None  # a menu opened by a key stays the one `pick` sees only until something else happens
    if kind not in ("pick", "wait"):
        CONFIRMED_DIALOG = None
    area_kind = action.get("area", "VIEW_3D")
    if kind in ("key", "type", "menu", "search"):
        area = area_of(area_kind)
        if area is None:
            raise StepError(f"no {area_kind} area on screen")
        if action.get("move_mouse", True):
            inp.move(*area_center(area))
            yield
    if kind == "key":
        for chord in action["keys"].split():
            mods, key, uni = parse_keys(chord)
            LAST_KEY = (mods, key, area_kind, bpy.context.mode)
            yield from inp.gap()
            inp.combo(mods, key, uni)
            yield
    elif kind == "type":
        for ch in str(action["text"]):
            if ch not in TEXT_KEYS:
                raise StepError(f"cannot type {ch!r}")
            key, shift = TEXT_KEYS[ch]
            inp.combo(["LEFT_SHIFT"] if shift else [], key, ch)
        yield
    elif kind in ("menu", "search"):
        before = len(bpy.context.window_manager.operators)
        inp.combo([], "F3")
        yield
        yield
        text = action["path"] if kind == "menu" else action["name"]
        if kind == "menu":
            text = " ▸ ".join(p.strip() for p in text.replace("->", ">").replace("›", ">").split(">"))
        inp.text_unicode(text)
        yield
        yield
        if kind == "menu" and JOB.get("verify_menus", True):
            for _ in range(4):  # let the popup draw its results
                yield
            # F3 matches loosely ("Aply > Rotations" still finds Apply > Rotation) and may rank another item
            # first, so the runner reads the result list off the screen and we go down to the line that is the
            # path the answer gave, as a person would; none of them -> fail.
            k = bpy.context.preferences.view.ui_scale
            crop = crop_screen(int(inp.x - 5 * k), int(window().height - inp.y + 26 * k), int(520 * k),
                               int(200 * k), f"menu_{len(OUT_CROPS):02d}")
            OUT_CROPS.append(crop)
            log["verify_crop"] = crop
            lines = yield from ask_runner(crop)
            log["shown"] = lines
            want = split_path(action["path"])
            hit = next((i for i, line in enumerate(lines) if same_path(split_path(line), want)), None)
            if hit is None:
                inp.combo([], "ESC")
                yield
                raise StepError(f"menu path {action['path']!r} is not on screen; the results are {lines[:5]!r}")
            for _ in range(hit):
                inp.combo([], "DOWN_ARROW")
                yield
        inp.combo([], "RET")
        yield
        yield
        ops = bpy.context.window_manager.operators
        log["ran"] = [o.bl_idname for o in list(ops)[before:]] if len(ops) > before else []
        if not log["ran"] and not window().modal_operators:
            # The item opened its options dialog (Follow Active Quads, Smart UV Project): a person clicks OK with
            # the shown values, as `pick` does. What runs must be that item.
            yield from press_enter(inp, before)
            ran = list(ops)[before:] if len(ops) > before else []
            if ran:
                names, items = op_item_names(ran[-1])
                if not any(close_label(split_path(text)[-1], n) for n in names | items):
                    raise StepError(f"pressing OK after {text!r} ran {sorted(names)}, not that item")
                log["ran"], log["dialog_ok"] = [o.bl_idname for o in ran], True
                CONFIRMED_DIALOG = split_path(text)[-1]
        PENDING_DIALOG = None if log["ran"] or window().modal_operators else split_path(text)[-1]
        # A modal tool (Inset, Loop Cut, Knife) starts here and registers only when finished, so "nothing ran"
        # is not an error for a menu path that was verified on screen.
        if not log["ran"] and kind == "search":
            if window().modal_operators:
                log["modal"] = [o.bl_idname for o in window().modal_operators]
            elif unregistered_op_named(text):
                # View operators (Frame All, View Selected) leave no record in the operator list.
                log["unregistered"] = unregistered_op_named(text)
            else:
                raise StepError(f"nothing ran for {text!r} (no such menu item or operator on screen?)")
        elif not log["ran"] and action.get("expect_op", not JOB.get("verify_menus", True)):
            raise StepError(f"nothing ran for {text!r} (no such menu item or operator on screen?)")
    elif kind == "pick":
        yield from pick(inp, action, log)
    elif kind == "editor":
        # Editor Type menu at an area's top left: the area becomes another editor (Timeline -> Nonlinear
        # Animation), as a person opens an editor the screen does not show (11-29 dev4 F23).
        area = area_of(action.get("area", "DOPESHEET_EDITOR"))
        if area is None:
            raise StepError(f"no {action.get('area')} area on screen")
        area.ui_type = action["to"]
        yield
        yield
    elif kind == "select_strip":
        # Click a strip in the Nonlinear Animation editor (Shift+click with "extend"): it is selected and its
        # track is the active one. The editor must be on screen, as for a person.
        if area_of("NLA_EDITOR") is None:
            raise StepError("no Nonlinear Animation editor on screen to click a strip in")
        ad = bpy.data.objects[action["object"]].animation_data
        tracks = list(ad.nla_tracks) if ad else []
        hit = [(t, s) for t in tracks for s in t.strips if s.name == action["strip"]]
        if not hit:
            raise StepError(f"no strip {action['strip']!r}; strips are {[s.name for t in tracks for s in t.strips]}")
        if not action.get("extend"):
            for t in tracks:
                t.select = False
                for st in t.strips:
                    st.select = False
        track, strip = hit[0]
        strip.select = track.select = True
        ad.nla_tracks.active = track
        yield
    elif kind == "single_user":
        # The user-count number beside a data-block name (Material, Mesh data...): "Clicking it will create a
        # single-user copy" for this user only (manual files/data_blocks.html, User Count; 11-29 dev4 F21).
        target = set_owner(action["owner"], log)
        prop = target.bl_rna.properties.get(action["prop"])
        if prop is None or prop.type != "POINTER":
            raise StepError(f"{action['owner']} has no data-block field {action['prop']}")
        old = getattr(target, action["prop"])
        if old is None or old.users < 2:
            raise StepError(f"no user count is shown: {action['prop']} has {old and old.users} user(s)")
        setattr(target, action["prop"], old.copy())
        yield
    elif kind == "mark_asset":
        # Outliner right-click > Mark as Asset on a data-block of the open file (11-29 dev4 F26).
        ids = getattr(bpy.data, action["id"], None)
        if ids is None or action["name"] not in ids:
            raise StepError(f"no {action['id']} {action['name']!r} in this file")
        ids[action["name"]].asset_mark()
        yield
    elif kind == "asset_drop":
        # Drag an asset from the Asset Browser into the 3D Viewport. Only what the library file saved as an asset
        # is in the browser. Import Method: Append (Reuse Data) by default, Append, or Link. A collection is
        # dropped by the same operator the screen runs, with its defaults (use_instance is on: a collection
        # comes in as an instance empty, run-confirmed 11-29); an object by the Add Named drop operator.
        lib = str(OUT / action["file"])  # beside the scene, as the operator file paths
        with bpy.data.libraries.load(lib, assets_only=True) as (src, _):
            shown = list(getattr(src, action["id"]))
        if action["name"] not in shown:
            raise StepError(f"{action['name']!r} is not an asset of {action['file']}; its {action['id']} assets "
                            f"are {shown}")
        method = action.get("method", "APPEND_REUSE")
        with bpy.data.libraries.load(lib, link=method == "LINK", reuse_local_id=method == "APPEND_REUSE") as (_, dst):
            setattr(dst, action["id"], [action["name"]])
        block = getattr(dst, action["id"])[0]
        if action["id"] == "collections":
            bpy.ops.object.collection_external_asset_drop(session_uid=block.session_uid)
        elif action["id"] == "objects":
            bpy.ops.object.add_named(session_uid=block.session_uid)
        else:
            raise StepError(f"dropping {action['id']} assets into the 3D Viewport is not played")
        yield
    elif kind == "set":
        target = set_owner(action["owner"], log)
        prop_id = action["prop"]
        prop = target.bl_rna.properties.get(prop_id)
        if prop is None and isinstance(target, bpy.types.NodesModifier):
            sock = nodes_modifier_input(target, prop_id)
            if sock is not None:  # a Geometry Nodes input field in the modifier panel
                target, prop_id = sock, "value"
                prop = sock.bl_rna.properties["value"]
        if prop is None:
            raise StepError(f"{action['owner']} has no property {action['prop']}")
        if action.get("label"):
            problem = label_problem(action["label"], prop, target)
            if problem:
                # The label is another field of the same thing: a person following the answer changes the
                # field with that label, so do that (the answer's words count, not the translator's guess).
                other = next(o for o in target.bl_rna.properties
                             if o.identifier != prop.identifier and label_matches(action["label"], o, target))
                log["label_redirect"] = f"{prop.identifier} -> {other.identifier}"
                prop_id, prop = other.identifier, other
                action = {**action, "prop": other.identifier}
            elif problem == "":
                log["label_unverified"] = f"{action['label']!r} vs {sorted(shown_names(prop))}"
        value = action["value"]
        if isinstance(value, dict) and "id" in value:  # an ID field such as a modifier's Object
            value = getattr(bpy.data, value["id"])[value["name"]]
        if prop.type == "ENUM" and prop.is_enum_flag and isinstance(value, (list, str)):
            value = {value} if isinstance(value, str) else set(value)  # toggle buttons such as Snap Target
        if prop.type == "ENUM" and isinstance(value, str):
            # Accept the shown name too. Some lists are filled at run time (view_transform, look) or by
            # add-ons (render engine CYCLES) and are not in RNA, so Blender itself decides on set.
            names = {i.name.lower(): i.identifier for i in prop.enum_items}
            names.update({bpy.app.translations.pgettext_iface(i.name).lower(): i.identifier for i in prop.enum_items})
            value = names.get(value.lower(), value)
            try:
                setattr(target, prop_id, value)
            except TypeError as exc:
                raise StepError(f"{value!r} is not a choice of {prop.identifier}: {exc}") from exc
            push_panel_edit(target, prop.name)
            yield
            return
        setattr(target, prop_id, value)
        # A panel edit re-evaluates the object; a Python write to a Geometry Nodes input does not by itself.
        owner_id = getattr(target, "id_data", None)
        if owner_id is not None:
            owner_id.update_tag()
        push_panel_edit(target, prop.name)
        yield
    elif kind == "operator":
        # A dialog-style operator (export, import...) run with the options a person ticks in its window.
        # `labels` maps option -> the label the answer used; each must be what the dialog shows.
        mod, name = action["op"].split(".")
        op = getattr(getattr(bpy.ops, mod), name)
        rna = op.get_rna_type()
        props = dict(action.get("props", {}))
        labels = dict(action.get("labels") or {})
        button = action.get("label") or labels.pop("", None)  # the button's own text, not an option
        if button:
            names = _op_rna_names(action["op"])
            if len(_norm(button)) <= 1:  # an icon button such as "+", "-" or "X": nothing to compare
                log["label_unverified"] = [f"button {button!r} vs {sorted(set(names))}"]
            elif not any(close_label(button, n) for n in names):
                # button texts often differ from the operator name (modifier menu "Delete" runs Remove Modifier)
                log["label_unverified"] = [f"button {button!r} vs {sorted(set(names))}"]
        for prop_id, label in labels.items():
            prop = rna.properties.get(prop_id)
            if prop is None:
                raise StepError(f"{action['op']} has no option {prop_id}")
            if not label_matches(label, prop):
                log.setdefault("label_unverified", []).append(f"{label!r} vs {sorted(shown_names(prop))}")
        for key in ("filepath", "directory"):
            if key in props and not Path(props[key]).is_absolute():
                reopen = (action["op"] == "wm.open_mainfile" and START_BLEND and props[key] == START_BLEND.name
                          and not (OUT / props[key]).exists())
                props[key] = str(START_BLEND if reopen else OUT / props[key])
        mats_before = set(bpy.data.materials)
        ctx = context_for(action.get("area", "VIEW_3D"))
        if action.get("image"):  # the image shown in the Image Editor (Image > Save As, Pack...)
            if action["image"] not in bpy.data.images:
                raise StepError(f"no image {action['image']!r}")
            ctx["edit_image"] = bpy.data.images[action["image"]]
            if action["op"] == "image.save_as" and ctx["edit_image"].type == "RENDER_RESULT":
                # Image > Save As in the render window. Its poll needs that window's image user (render slot),
                # which a context override cannot give; save_render writes the same file (view transform
                # applied, as the dialog's default "Save as Render" does) and fails when nothing was rendered.
                try:
                    ctx["edit_image"].save_render(props.get("filepath", str(OUT / "render.png")),
                                                  scene=bpy.context.scene)
                except RuntimeError as e:
                    raise StepError(f"Render Result: {e}") from e
                yield
                return
        with bpy.context.temp_override(**ctx):
            # True: push an undo step as a button press does. material.new pushes its own step below, after the
            # slot assignment that the UI button does in the same step.
            res = op("EXEC_DEFAULT", action["op"] != "material.new", **props)
        if "FINISHED" not in res:
            raise StepError(f"{action['op']} returned {res}")
        ob = bpy.context.view_layer.objects.active
        if action["op"] == "material.new" and ob is not None and hasattr(ob.data, "materials"):
            # The New button sits in the active object's material slot (Material tab, Shader Editor header) and
            # puts the new material there, adding a slot when there is none; called from Python it only makes one.
            new = [m for m in bpy.data.materials if m not in mats_before]
            if not ob.material_slots:
                ob.data.materials.append(None)
            ob.material_slots[ob.active_material_index].material = new[-1]
            log["assigned"] = f"{new[-1].name} -> {ob.name} slot {ob.active_material_index}"
        if action["op"] == "material.new":
            bpy.ops.ed.undo_push(message="New Material")
        yield
    elif kind == "redo":
        # F9 / Adjust Last Operation panel: change options of the operation that just ran and redo it.
        ops = bpy.context.window_manager.operators
        if not len(ops):
            raise StepError("there is no last operation to adjust")
        last = ops[-1]
        rna = last.properties.bl_rna
        for prop_id, value in action["props"].items():
            prop = rna.properties.get(prop_id)
            if prop is None:
                raise StepError(f"the last operation {last.bl_idname} has no option {prop_id}")
            label = (action.get("labels") or {}).get(prop_id)
            if label and not label_matches(label, prop):
                log.setdefault("label_unverified", []).append(f"{label!r} vs {sorted(shown_names(prop))}")
            setattr(last.properties, prop_id, value)
        with bpy.context.temp_override(**context_for("VIEW_3D")):
            # True: the redone operation pushes its undo step as the F9 panel does. Without it the next F9 on
            # another tool undoes past this one (11-26: Add Cylinder, F9, Add Cone, F9 left no Cylinder).
            res = bpy.ops.ed.undo_redo("EXEC_DEFAULT", True)
        if "FINISHED" not in res:
            raise StepError(f"redoing {last.bl_idname} returned {res}")
        yield
        yield
    elif kind == "select_objects":
        names = action["names"]
        if bpy.context.mode != "OBJECT" and not action.get("in_edit"):
            raise StepError("objects are picked by clicking in Object Mode, but the scene is in " + bpy.context.mode)
        if not action.get("extend"):
            for ob in bpy.context.view_layer.objects:
                ob.select_set(False)
        for n in names:
            ob = bpy.data.objects.get(n)
            if ob is None:
                raise StepError(f"no object named {n!r}")
            ob.select_set(True)
        active = action.get("active", names[-1] if names else None)
        if active:
            bpy.context.view_layer.objects.active = bpy.data.objects[active]
        bpy.ops.ed.undo_push(message="Select")  # a click select is an undo step, as in select_elements
        yield
    elif kind == "select_elements":
        # Click/box-select mesh elements in Edit Mode. `where` is a Python expression over the
        # element's world-space position `co` (x, y, z) or, for faces, its center.
        ob = bpy.context.edit_object
        if ob is None:
            raise StepError("mesh elements can only be picked in Edit Mode")
        # This stands for the whole picking gesture; a box/circle select the answer started with B or C
        # would otherwise still be waiting for its drag and swallow the next key.
        if any(o.bl_idname in ("VIEW3D_OT_select_box", "VIEW3D_OT_select_circle", "VIEW3D_OT_select_lasso")
               for o in window().modal_operators):
            inp.combo([], "ESC")
            yield
            yield
        import bmesh
        bm = bmesh.from_edit_mesh(ob.data)
        mw = ob.matrix_world
        elem = action.get("elem", "vert")
        seq = {"vert": bm.verts, "edge": bm.edges, "face": bm.faces}[elem]
        if not action.get("extend"):
            for e in list(bm.verts) + list(bm.edges) + list(bm.faces):
                e.select_set(False)
        count = 0
        for e in seq:
            if elem == "vert":
                co = mw @ e.co
            elif elem == "edge":
                co = mw @ ((e.verts[0].co + e.verts[1].co) / 2)
            else:
                co = mw @ e.calc_center_median()
            x, y, z = co
            if eval(action["where"], {"math": math}, {"x": x, "y": y, "z": z, "co": co}):
                e.select_set(True)
                count += 1
        bm.select_flush_mode()
        bmesh.update_edit_mesh(ob.data)
        log["selected"] = count
        # A click or box select is an undo step; without it F9/redo after the next tool replays the old selection.
        bpy.ops.ed.undo_push(message="Select")
        yield
    elif kind in ("add_node", "select_node", "link", "unlink", "median"):
        do = {"add_node": add_node, "select_node": select_node, "link": link_nodes, "unlink": unlink_nodes,
              "median": set_median}[kind]
        log["done"] = do(action)
        yield
    elif kind in ("hover", "click", "drag"):
        # Mouse aimed at world-space points in the 3D View, e.g. hover an edge for Loop Cut, click for Knife,
        # drag a selection box; with "area":"IMAGE_EDITOR" the points are UV coordinates [u, v] in the UV Editor.
        # "button" LEFTMOUSE by default; "mods" like ["Shift"].
        area = area_of(area_kind)
        if area is None:
            raise StepError(f"no {area_kind} area on screen")
        region = next(r for r in area.regions if r.type == "WINDOW")
        if area_kind == "IMAGE_EDITOR":
            def screen(pt):
                x, y = region.view2d.view_to_region(pt[0], pt[1], clip=False)
                if not (0 <= x < region.width and 0 <= y < region.height):
                    raise StepError(f"UV point {pt} is outside the UV Editor's view")
                return region.x + x, region.y + y
        elif area_kind == "VIEW_3D":
            rv3d = area.spaces[0].region_3d
            from bpy_extras.view3d_utils import location_3d_to_region_2d

            def screen(pt):
                co = location_3d_to_region_2d(region, rv3d, pt)
                if co is None:
                    raise StepError(f"point {pt} is behind the view")
                return region.x + co.x, region.y + co.y
        else:
            raise StepError(f"mouse points are aimed in VIEW_3D or IMAGE_EDITOR, not {area_kind}")

        held = {MODIFIERS[m.upper()] for m in action.get("mods", [])}
        button = action.get("button", "LEFTMOUSE")
        points = [action["at"]] if kind != "drag" else [action["from"], action["to"]]
        x, y = screen(points[0])
        inp.move(x, y)
        yield
        if kind == "click":
            inp._send(button, "PRESS", held)
            inp._send(button, "RELEASE", held)
        elif kind == "drag":
            inp._send(button, "PRESS", held)
            yield
            x2, y2 = screen(points[1])
            for t in (0.25, 0.5, 0.75, 1.0):
                inp.move(x + (x2 - x) * t, y + (y2 - y) * t)
                yield
            inp._send(button, "RELEASE", held)
        yield
    elif kind == "drop":
        log["linked"] = drop_on_list(action)
        yield
    elif kind == "unsupported":
        raise StepError(TOOL_LIMIT + action.get("text", ""))
    elif kind == "unclear":
        raise StepError("the answer asked for something that cannot be done as written: " + action.get("text", ""))
    elif kind == "wait":
        yield
    else:
        raise StepError(f"unknown action {kind!r}")
    for _ in range(int(action.get("settle", 1))):
        yield


GEOMETRY_TYPES = {"MESH", "CURVE", "SURFACE", "FONT", "META", "CURVES", "POINTCLOUD", "VOLUME", "GREASEPENCIL"}


def drop_on_list(action):
    """Drag an object or collection from the Outliner onto the active object's light linking list (Object
    properties > Light Linking / Shadow Linking). As the list's drop in 5.2 (interface_template_light_linking.cc,
    BKE_light_linking_add_receiver_to_collection): it goes into that collection with the state Include; an object
    without geometry (a light, a camera) is left out; with no collection the list is not shown."""
    ob = bpy.context.view_layer.objects.active
    onto = action["onto"]
    if ob is None or onto not in ("light_linking.receiver_collection", "light_linking.blocker_collection"):
        raise StepError(f"no light linking list {onto!r} of an active object to drop onto")
    coll = getattr(ob.light_linking, onto.split(".")[1])
    if coll is None:
        raise StepError(f"{ob.name} has no {onto.split('.')[1]}, so no list is shown to drop onto (press New first)")
    name = action["object"]
    item = bpy.data.objects.get(name) or bpy.data.collections.get(name)
    if item is None:
        raise StepError(f"no object or collection {name!r} in the Outliner")
    if isinstance(item, bpy.types.Object):
        if item.type not in GEOMETRY_TYPES and not (item.type == "EMPTY" and item.instance_collection):
            return f"{name} has no geometry: the drop adds nothing"
        if item not in coll.objects.values():
            coll.objects.link(item)
        entry = dict(zip(coll.objects, coll.collection_objects, strict=True))[item]
    else:
        if item not in coll.children.values():
            coll.children.link(item)
        entry = dict(zip(coll.children, coll.collection_children, strict=True))[item]
    entry.light_linking.link_state = "INCLUDE"
    push_panel_edit(coll, "Drop")
    return f"{name} -> {coll.name} (Include)"


TOOL_LIMIT = "tool limit: the bench cannot play this valid gesture: "


class StepError(Exception):
    pass


# --- checks -------------------------------------------------------------------------------

def check_env():
    for ob in bpy.context.objects_in_mode or []:
        ob.update_from_editmode()

    def obj(name):
        ob = bpy.data.objects.get(name)
        if ob is None:
            raise KeyError(f"no object {name!r}")
        return ob

    def world_verts(name):
        ob = obj(name)
        return [ob.matrix_world @ v.co for v in ob.data.vertices]

    def approx(a, b, tol=1e-3):
        return abs(a - b) <= tol

    def mesh(name):
        """The object's own mesh as it is now, also in Edit Mode: there 5.2 leaves ob.data.uv_layers[...].data
        empty even after update_from_editmode, while to_mesh() carries the edit mesh's UVs."""
        return obj(name).to_mesh()

    def selected_verts(name):
        ob = obj(name)
        return [ob.matrix_world @ v.co for v in ob.data.vertices if v.select]

    def evaluated(name):
        ob = obj(name)
        return ob.evaluated_get(bpy.context.evaluated_depsgraph_get())

    def view3d():
        """The 3D View space on screen (shading, overlays, region_3d, local_view...)."""
        area = area_of("VIEW_3D")
        return area.spaces[0] if area else None

    def render_stats(percent=25):
        """Render the scene camera at low size; mean (r, g, b) and luminance of the picture, 0-1 display values."""
        sc = bpy.context.scene
        old = sc.render.resolution_percentage, sc.render.filepath
        path = str(OUT / "render_check.png")
        sc.render.resolution_percentage = percent
        sc.render.filepath = path
        bpy.ops.render.render(write_still=True)
        sc.render.resolution_percentage, sc.render.filepath = old
        img = bpy.data.images.load(path, check_existing=False)
        px = list(img.pixels)
        n = len(px) // 4
        rgb = [sum(px[i::4]) / n for i in range(3)]
        bpy.data.images.remove(img)
        return {"rgb": rgb, "luma": 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]}

    def gltf(path):
        """Parsed JSON part of a .glb / .gltf file written during the run."""
        import struct
        p = Path(path)
        if not p.is_absolute():
            p = OUT / p
        data = p.read_bytes()
        if data[:4] == b"glTF":
            length = struct.unpack_from("<I", data, 12)[0]
            return json.loads(data[20:20 + length])
        return json.loads(data)

    def newest(pattern):
        """The file matching `pattern` (e.g. '*.glb') in the run folder that was written last."""
        found = sorted(OUT.glob(pattern), key=lambda p: p.stat().st_mtime)
        if not found:
            raise FileNotFoundError(f"no {pattern} in the run folder")
        return found[-1]

    def op_log():
        """Operators that ran during the steps, in order: [{"op": "VIEW3D_OT_select_box", "xray": True}, ...]."""
        return [dict(e) for e in OP_LOG]

    return {"bpy": bpy, "C": bpy.context, "D": bpy.data, "math": math, "obj": obj, "world_verts": world_verts,
            "approx": approx, "selected_verts": selected_verts, "mesh": mesh, "evaluated": evaluated, "mode": bpy.context.mode,
            "view3d": view3d, "render_stats": render_stats, "gltf": gltf, "OUT": OUT, "newest": newest,
            "op_log": op_log, "describe": _describe}


def _describe(**kw):
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import describe

    out = describe.describe(**kw)
    out["language"] = bpy.context.preferences.view.language
    return out


def run_checks(checks):
    out = []
    env = check_env()
    for c in checks:
        try:
            ok = bool(eval(c["expr"], env))
            out.append({"name": c["name"], "ok": ok})
        except Exception as exc:  # a check that cannot be evaluated counts as failed, with the reason
            out.append({"name": c["name"], "ok": False, "error": f"{type(exc).__name__}: {exc}"})
    return out


# --- main loop ----------------------------------------------------------------------------

def prepare():
    prefs = bpy.context.preferences
    prefs.view.show_splash = False
    prefs.view.smooth_view = 0
    prefs.view.use_save_prompt = False
    lang = JOB.get("language", "en_US")
    prefs.view.language = lang
    prefs.view.ui_scale = JOB.get("ui_scale", 1.0)
    if lang != "en_US":
        prefs.view.use_translate_interface = True
        prefs.view.use_translate_tooltips = True
        prefs.view.use_translate_new_dataname = False
    for k, v in (JOB.get("prefs") or {}).items():
        target, attr = k.rsplit(".", 1)
        setattr(eval("prefs." + target), attr, v)


def program():
    global _op_seen
    result = {"steps": [], "setup_steps": [], "error": None}
    started = time.time()
    try:
        prepare()
        for _ in range(10):
            yield
        inp = Input(window())
        inp.combo([], "ESC")  # closes the first-run splash; does nothing in a plain 3D View
        for _ in range(3):
            yield
        for key, actions in (("setup_steps", JOB.get("setup", [])), ("steps", JOB.get("actions", []))):
            if key == "steps":
                for _ in range(3):
                    yield
                result["before"] = screenshot("before") if JOB.get("screens", True) else None
                t0 = time.time()
                while time.time() - t0 < JOB.get("start_pause", 1.0):
                    yield
                _op_seen = {o.as_pointer() for o in bpy.context.window_manager.operators}
            for i, action in enumerate(actions):
                log = {"i": i, "action": action, "ok": True}
                before_ops = len(bpy.context.window_manager.operators)
                try:
                    yield from run_action(inp, action, log)
                except StepError as exc:
                    log["ok"] = False
                    log["error"] = str(exc)
                except ValueError as exc:
                    log["ok"] = False
                    log["error"] = str(exc)
                except (KeyError, RuntimeError) as exc:  # a bad owner expression, an operator that failed
                    log["ok"] = False
                    log["error"] = f"{type(exc).__name__}: {exc}"
                ops = list(bpy.context.window_manager.operators)
                log["ops"] = [o.bl_idname for o in ops[before_ops:]] if len(ops) > before_ops else []
                log["mode"] = bpy.context.mode
                result[key].append(log)
                if JOB.get("screens_each") and key == "steps":
                    log["shot"] = screenshot(f"step{i:02d}")
                if not log["ok"] and JOB.get("stop_on_error", True):
                    break
        for _ in range(4):
            yield
        note_ops()
        _op_seen = None  # what the checks themselves run is not part of the steps
        result["mode"] = bpy.context.mode
        result["op_log"] = OP_LOG
        result["checks"] = run_checks(JOB.get("checks", []))
        result["after"] = screenshot("after") if JOB.get("screens", True) else None
        if JOB.get("render"):
            bpy.context.scene.render.filepath = str(OUT / "render.png")
            bpy.ops.render.render(write_still=True)
            result["render"] = "render.png"
        if JOB.get("probe"):
            result["probe"] = eval(JOB["probe"], check_env())
    except Exception:
        result["error"] = traceback.format_exc()
    result["seconds"] = round(time.time() - started, 2)
    (OUT / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    bpy.ops.wm.quit_blender()


def timer():
    note_ops()
    if timer.ticks < TICKS:
        timer.ticks += 1
        return 0.0
    timer.ticks = 0
    if bpy.context.window_manager.is_event_handling_break:
        return 0.0
    try:
        next(timer.gen)
    except StopIteration:
        return None
    return 0.0


timer.ticks = 0
timer.gen = program()
bpy.app.timers.register(timer, first_interval=0.5, persistent=True)

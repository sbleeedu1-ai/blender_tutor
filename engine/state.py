"""Turn a work-state dict (bench/blender/describe.py, later the add-on) into short text for the answer model."""

from __future__ import annotations

MODES = {"OBJECT": "Object Mode", "EDIT_MESH": "Edit Mode (mesh)", "SCULPT": "Sculpt Mode",
         "PAINT_TEXTURE": "Texture Paint", "POSE": "Pose Mode", "EDIT_ARMATURE": "Edit Mode (armature)"}


def _vec(v):
    return "(" + ", ".join(f"{x:g}" for x in v) + ")"


def _kv(d: dict) -> str:
    def val(v):
        if isinstance(v, list):
            return _vec(v) if all(isinstance(x, (int, float)) for x in v) else "/".join(map(str, v))
        return v
    return ", ".join(f"{k}={val(v)}" for k, v in d.items())


def _tool(t: dict) -> str:
    parts = [f"pivot {t['pivot']}" if t.get("pivot") else None]
    if t.get("use_snap"):
        parts.append(f"snap on ({'/'.join(t.get('snap_elements', []))}, target {t.get('snap_target')})")
    else:
        parts.append("snap off")
    if t.get("proportional"):
        parts.append(f"proportional editing on ({t.get('proportional_falloff')}, size {t.get('proportional_size')}"
                     f"{', connected only' if t.get('proportional_connected') else ''})")
    else:
        parts.append("proportional editing off")
    if t.get("affect_only"):
        parts.append("affect only " + "/".join(t["affect_only"]))
    if t.get("auto_merge"):
        parts.append("auto merge on")
    return ", ".join(p for p in parts if p)


def state_text(s: dict) -> str:
    lines = []
    sel_mode = s.get("tool", {}).get("mesh_select_mode")
    mode = MODES.get(s.get("mode"), s.get("mode"))
    if s.get("mode") == "EDIT_MESH" and sel_mode:
        mode += " · select " + "/".join(n for n, on in zip(("vertex", "edge", "face"), sel_mode, strict=True) if on)
    lines.append(f"Mode: {mode}")
    if s.get("language"):
        lines.append(f"UI language: {s['language']}")
    if s.get("practice"):  # 따라 하기 중이면 지금 과정·단계·조작(11-30: 보내기만 하고 읽지 않던 것)
        p = s["practice"]
        doing = "checking whether the step's goal is met" if p.get("asking") else (p.get("operation") or "step done")
        lines.append(f"Follow-along course: {p.get('course_name')} · step {p.get('step')}/{p.get('steps')} "
                     f"{p.get('step_name')} · operation {(p.get('op') or 0) + 1}/{p.get('ops')}: {doing}")
    lines.append(f"Active: {s.get('active')} · Selected: {', '.join(s.get('selected') or []) or 'none'}")
    for o in s.get("objects", []):
        parts = [f"- {o['name']} [{o['type']}] loc {_vec(o['location'])} rot° {_vec(o['rotation_deg'])}"
                 f" scale {_vec(o['scale'])} dims {_vec(o['dimensions'])}"]
        if o.get("hidden"):
            parts.append("hidden")
        if o.get("parent"):
            parts.append(f"parent {o['parent']}")
        if o.get("counts"):
            c = o["counts"]
            parts.append(f"{c['verts']} verts/{c['faces']} faces")
            sc = o.get("selected_counts") or {}
            if s.get("mode") == "EDIT_MESH" and o["name"] == s.get("active"):
                parts.append(f"selected {sc.get('verts', 0)} verts/{sc.get('faces', 0)} faces")
        if o.get("no_uv_map"):
            parts.append("no UV map")
        if o.get("health"):
            parts.append("mesh " + _kv(o["health"]))
        for m in o.get("modifiers", []):
            extra = _kv({k: v for k, v in m.items() if k not in ("name", "type", "inputs")})
            if m.get("inputs"):
                extra += (", " if extra else "") + "inputs: " + _kv(m["inputs"])
            parts.append(f"modifier {m['name']}({m['type']}{': ' + extra if extra else ''})")
        if o.get("materials"):
            parts.append("materials " + ", ".join(str(x) for x in o["materials"]))
        if o.get("camera"):
            parts.append(f"camera {o['camera']}")
        if o.get("light"):
            parts.append(f"light {o['light']}")
        lines.append(" · ".join(parts))
    if s.get("scene"):
        sc = s["scene"]
        lines.append("Scene: " + _kv(sc))
    if s.get("annotations"):
        lines.append("Annotations: " + ", ".join(f"layer {a['layer']} ({a['strokes']} strokes{', hidden' if a['hidden'] else ''})"
                                                  for a in s["annotations"]))
    for name, m in (s.get("materials") or {}).items():
        if m.get("links"):
            lines.append(f"Material {name} links: " + "; ".join(m["links"]))
    if s.get("tool", {}).get("pivot"):
        lines.append("Tool settings: " + _tool(s["tool"]))
    if s.get("prefs_changed"):
        lines.append("Preferences changed from default: " + _kv(s["prefs_changed"]))
    for v in s.get("views", [])[:1]:  # describe lists the active screen's 3D Views, largest first
        lines.append("3D View: " + ", ".join(f"{k}={val}" for k, val in v.items() if k != "screen"))
    if s.get("workspace"):
        lines.append(f"Workspace: {s['workspace']}")
    if s.get("recent_ops"):
        lines.append("Recent operations: " + ", ".join(s["recent_ops"]))
    return "\n".join(lines)


def search_hints(s: dict | None) -> list[str]:
    """Manual names for scene facts a beginner's question rarely names but the cause often is. The search terms
    come from the question alone, so a question about "blue lines" found sculpt pages while the scene held an
    annotation layer (11-30: dev D08 got no annotation page in 37 runs, E21 no UV page in 38). Each fact is a
    general Blender one, not a dev question's answer."""
    if not s:
        return []
    objs = s.get("objects", [])
    health = [o.get("health") or {} for o in objs]
    views = s.get("views", [])[:1]
    facts = [
        (any(o.get("no_uv_map") for o in objs), "The mesh has no UV map, so an image texture reads one pixel: UV Maps, Unwrap, Smart UV Project"),
        (bool(s.get("annotations")), "Annotation strokes drawn in the viewport: Annotate tool, Annotate Eraser, Annotations layers"),
        (any(v.get("persp") == "ORTHO" for v in views), "The 3D View is orthographic: Perspective/Orthographic toggle, Camera View, focal length"),
        (any(v.get("local_view") for v in views), "The 3D View is in Local View: only some objects are shown"),
        (any(h.get("faces_flipped_vs_recalc_outside") for h in health), "Some faces point inward (flipped normals): Face Orientation overlay, Recalculate Outside"),
        (any(h.get("duplicate_verts") for h in health), "The mesh has overlapping duplicate vertices: Merge by Distance"),
        (any(o.get("hidden") for o in objs) or any(h.get("hidden_faces") for h in health), "Something is hidden: Hide, Reveal Hidden"),
        (any(h.get("sculpt_mask_masked_share") for h in health), "Part of the mesh is masked in Sculpt Mode: Mask, Clear Mask"),
    ]
    return [names for on, names in facts if on]

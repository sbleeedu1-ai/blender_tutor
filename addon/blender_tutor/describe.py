"""Describe the open scene as JSON (objects, modifiers, materials, mode, view, tool settings, preferences, mesh health) -
used for authoring bench cases and as the scene summary the step translator sees. Run: blender -b file --python describe.py -- out.json"""
import json
import sys

import bmesh
import bpy

SIG = 4  # significant figures: 0.0003 stays 0.0003, float noise below 1e-6 becomes 0
# language is reported on its own; header_align reads off-default even in factory settings; the bench driver turns off
# the splash, save prompt and smooth view in every run, and none of them changes what the user is told to do
PREF_SKIP = {"language", "header_align", "show_splash", "use_save_prompt", "smooth_view"}


def num(x):
    if isinstance(x, float):
        return 0.0 if abs(x) < 1e-6 else float(f"{x:.{SIG}g}")
    return x


def r(v):
    return [num(float(x)) for x in v]


def plain(v):
    """A property / ID-property value as JSON-friendly data."""
    if hasattr(v, "name") and not isinstance(v, str):
        return v.name
    if isinstance(v, set):
        return sorted(v)
    if hasattr(v, "__len__") and not isinstance(v, str):
        return r(v) if all(isinstance(x, float) for x in v) else list(v)
    return num(v)


def mesh_health(me):
    """Counts that explain odd shading, booleans, merges and 3D prints; only the nonzero ones are kept."""
    bm = bmesh.new()
    bm.from_mesh(me)
    h = {"duplicate_verts": len(bmesh.ops.find_doubles(bm, verts=bm.verts, dist=1e-4)["targetmap"]),
         "boundary_edges": sum(e.is_boundary for e in bm.edges),
         "nonmanifold_edges": sum(not e.is_manifold and not e.is_boundary for e in bm.edges),  # wire or 3+ faces
         "hidden_faces": sum(f.hide for f in bm.faces)}
    before = [f.normal.copy() for f in bm.faces]
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    h["faces_flipped_vs_recalc_outside"] = sum(f.normal.dot(n) < 0 for f, n in zip(bm.faces, before, strict=True))
    bm.verts.index_update()
    parent = list(range(len(bm.verts)))

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    for e in bm.edges:
        a, b = root(e.verts[0].index), root(e.verts[1].index)
        parent[a] = b
    parts = len({root(i) for i in range(len(parent))})
    bm.free()
    if parts > 1:
        h["loose_parts"] = parts
    mask = me.attributes.get(".sculpt_mask")
    if mask and len(mask.data):
        vals = [d.value for d in mask.data]
        h["sculpt_mask_masked_share"] = num(sum(v > 0 for v in vals) / len(vals))
    return {k: v for k, v in h.items() if v}


def nodes_inputs(m):
    """Geometry Nodes modifier: group name and its input values by input name."""
    g = m.node_group
    if not g:
        return {"node_group": None}
    vals = {}
    inputs = m.properties.inputs  # 5.2: one struct per interface socket, by identifier (value / type / attribute_name)
    for it in g.interface.items_tree:
        if it.item_type == "SOCKET" and it.in_out == "INPUT" and it.socket_type != "NodeSocketGeometry":
            sock = getattr(inputs, it.identifier, None)
            if sock is None or not hasattr(sock, "value"):
                continue
            vals[it.name] = f"attribute {sock.attribute_name}" if getattr(sock, "type", "VALUE") == "ATTRIBUTE" else plain(sock.value)
    return {"node_group": g.name, "inputs": vals}


def node_links(tree):
    return [f"{lk.from_node.name}.{lk.from_socket.name} → {lk.to_node.name}.{lk.to_socket.name}"
            for lk in tree.links if not lk.is_muted]


def world_info(w):
    bg = w.node_tree.nodes.get("Background") if w and w.node_tree else None
    if not bg:
        return {"world_strength": None}
    col, strength = bg.inputs["Color"], bg.inputs["Strength"]
    return {"world_color": "linked" if col.is_linked else r(col.default_value[:3]),
            "world_strength": "linked" if strength.is_linked else num(strength.default_value)}


def tool_info(ts, mode):
    t = {"mesh_select_mode": list(ts.mesh_select_mode), "pivot": ts.transform_pivot_point, "use_snap": ts.use_snap}
    if ts.use_snap:
        t["snap_elements"] = sorted(ts.snap_elements)
        t["snap_target"] = ts.snap_target
    prop = ts.use_proportional_edit_objects if mode == "OBJECT" else ts.use_proportional_edit
    t["proportional"] = prop
    if prop:
        t["proportional_connected"] = ts.use_proportional_connected
        t["proportional_falloff"] = ts.proportional_edit_falloff
        t["proportional_size"] = num(ts.proportional_size)
    affect = [n for n, on in (("Origins", ts.use_transform_data_origin), ("Locations", ts.use_transform_pivot_point_align),
                              ("Parents", ts.use_transform_skip_children)) if on]
    if affect:
        t["affect_only"] = affect
    if ts.use_mesh_automerge:
        t["auto_merge"] = True
    return t


def prefs_off_default(prefs):
    """Viewport and input preferences that differ from their defaults (e.g. Navigation Controls off, Zoom to Mouse Position on)."""
    out = {}
    for st, area in ((prefs.view, "view"), (prefs.inputs, "inputs")):
        for p in st.bl_rna.properties:
            if p.is_readonly or p.identifier in PREF_SKIP or p.type in ("POINTER", "COLLECTION", "STRING") or getattr(p, "is_array", False):
                continue
            default = (p.default_flag if p.is_enum_flag else p.default) if p.type == "ENUM" else p.default
            v = getattr(st, p.identifier)
            if v != default and not (p.type == "FLOAT" and abs(v - default) < 1e-6):
                out[f"{area}.{p.identifier}"] = plain(v)
    return out


def active_screen(C):
    win = C.window or (C.window_manager.windows[0] if C.window_manager.windows else None)
    return win, (win.screen if win else C.screen)


def describe(max_verts=60):
    C = bpy.context
    out = {"mode": C.mode, "active": C.view_layer.objects.active.name if C.view_layer.objects.active else None,
           "selected": [o.name for o in C.selected_objects], "objects": []}
    for ob in C.edit_object and [C.edit_object] or []:
        ob.update_from_editmode()
    ts = C.scene.tool_settings
    for ob in bpy.data.objects:
        d = {"name": ob.name, "type": ob.type, "location": r(ob.location), "rotation_deg": r([x * 57.2958 for x in ob.rotation_euler]),
             "scale": r(ob.scale), "dimensions": r(ob.dimensions), "hidden": ob.hide_get() if ob.name in C.view_layer.objects else None,
             "parent": ob.parent.name if ob.parent else None, "modifiers": []}
        for m in ob.modifiers:
            md = {"name": m.name, "type": m.type, **{p.identifier: plain(getattr(m, p.identifier)) for p in m.bl_rna.properties if p.identifier in (
                "segments", "width", "levels", "render_levels", "operation", "object", "use_clip", "use_axis", "thickness", "use_mirror_merge",
                "show_viewport", "solver", "affect", "limit_method")}}
            if m.type == "NODES":
                md.update(nodes_inputs(m))
            d["modifiers"].append(md)
        if ob.type == "MESH":
            me = ob.data
            d["counts"] = {"verts": len(me.vertices), "edges": len(me.edges), "faces": len(me.polygons)}
            d["materials"] = [s.material.name if s.material else None for s in ob.material_slots]
            if len(me.vertices) <= max_verts:
                d["verts"] = [r(ob.matrix_world @ v.co) + (["sel"] if v.select else []) for v in me.vertices]
            d["selected_counts"] = {"verts": sum(v.select for v in me.vertices), "faces": sum(p.select for p in me.polygons)}
            images = any(s.material and s.material.node_tree and any(n.type == "TEX_IMAGE" for n in s.material.node_tree.nodes)
                         for s in ob.material_slots)
            if images and not me.uv_layers:  # an image texture with an empty UV Maps list reads one pixel
                d["no_uv_map"] = True
            health = mesh_health(me)
            if health:
                d["health"] = health
        if ob.type == "CAMERA":
            d["camera"] = {"type": ob.data.type, "ortho_scale": num(ob.data.ortho_scale), "lens": num(ob.data.lens)}
        if ob.type == "LIGHT":
            d["light"] = {"type": ob.data.type, "energy": num(ob.data.energy)}
        out["objects"].append(d)
    sc = C.scene
    out["scene"] = {"engine": sc.render.engine, "view_transform": sc.view_settings.view_transform, "look": sc.view_settings.look,
                    "exposure": num(sc.view_settings.exposure), "unit_scale": num(sc.unit_settings.scale_length),
                    "camera": sc.camera.name if sc.camera else None, **world_info(sc.world)}
    ann = sc.annotation  # strokes drawn with the Annotate tool or D + drag: lines on screen that are not geometry
    layers = [{"layer": la.info, "strokes": sum(len(f.strokes) for f in la.frames), "hidden": la.annotation_hide}
              for la in (ann.layers if ann else [])]
    if any(la["strokes"] for la in layers):
        out["annotations"] = layers
    out["tool"] = tool_info(ts, C.mode)
    out["prefs_changed"] = prefs_off_default(C.preferences)
    out["materials"] = {m.name: {"nodes": [n.type for n in m.node_tree.nodes], "links": node_links(m.node_tree)} if m.node_tree else {"nodes": []}
                        for m in bpy.data.materials}
    win, scr = active_screen(C)
    views = []  # the active window's screen only, largest 3D View first
    for a in sorted(scr.areas if scr else [], key=lambda a: -a.width * a.height):
        if a.type == "VIEW_3D":
            s = a.spaces[0]
            views.append({"screen": scr.name, "shading": s.shading.type, "color_type": s.shading.color_type, "xray": s.shading.show_xray,
                          "persp": s.region_3d.view_perspective, "local_view": s.local_view is not None,
                          "show_navigate": getattr(s, "show_gizmo_navigate", None), "clip_start": num(s.clip_start)})
    out["views"] = views
    out["workspace"] = win.workspace.name if win else None
    return out


if __name__ == "__main__" and "--" in sys.argv:
    path = sys.argv[sys.argv.index("--") + 1]
    with open(path, "w", encoding="utf-8") as f:
        json.dump(describe(), f, ensure_ascii=False, indent=1, default=str)

"""dev4 F20: a smooth, beveled box part with custom normals (Weighted Normal modifier applied, a common hard-surface
step) that was rotated and scaled unevenly in Object Mode (rotation and scale not applied), then given a Mirror
modifier with an Empty "Center" as Mirror Object.
In 5.2 the mirrored copy's custom normals are then not the mirror image of the original side's (executed: up to
about 51 degrees off, mean 13 degrees; with rotation and scale applied, or with the custom normals cleared, the two
sides shade alike). That is the asker's "the mirrored one's smoothing is a mess, fine after applying and Reset
Vectors".
Part: 1 m cube moved 1.2 m along local X in edit mode, Bevel (width 0.1, 3 segments) applied, Shade Smooth,
Weighted Normal (Keep Sharp) applied; object rotation Z 0.5 rad, scale (1, 2.5, 0.6). Center: empty at the origin.
Run: blender -b content/bench/scenes/base/untitled.blend --python this.py"""
import os

import bpy

out = os.path.join(os.path.dirname(bpy.data.filepath), "..", "dv4_F20_mirror_custom_normals")
os.makedirs(out, exist_ok=True)
bpy.data.objects.remove(bpy.data.objects["Cube"])
bpy.ops.mesh.primitive_cube_add(size=1, location=(0, 0, 0))
part = bpy.context.active_object
part.name = "Part"
bpy.ops.object.mode_set(mode="EDIT")
bpy.ops.mesh.select_all(action="SELECT")
bpy.ops.transform.translate(value=(1.2, 0, 0))
bpy.ops.object.mode_set(mode="OBJECT")
bpy.ops.object.modifier_add(type="BEVEL")
part.modifiers["Bevel"].width = 0.1
part.modifiers["Bevel"].segments = 3
bpy.ops.object.modifier_apply(modifier="Bevel")
bpy.ops.object.shade_smooth()
bpy.ops.object.modifier_add(type="WEIGHTED_NORMAL")
part.modifiers["WeightedNormal"].keep_sharp = True
bpy.ops.object.modifier_apply(modifier="WeightedNormal")
part.rotation_euler = (0, 0, 0.5)
part.scale = (1, 2.5, 0.6)
bpy.ops.object.empty_add(location=(0, 0, 0))
bpy.context.active_object.name = "Center"
bpy.ops.object.select_all(action="DESELECT")
part.select_set(True)
bpy.context.view_layer.objects.active = part
bpy.ops.object.modifier_add(type="MIRROR")
part.modifiers["Mirror"].mirror_object = bpy.data.objects["Center"]
bpy.context.view_layer.update()
ev = part.evaluated_get(bpy.context.evaluated_depsgraph_get())
ws = [part.matrix_world @ v.co for v in ev.data.vertices]
print("custom", part.data.has_custom_normals, "verts", len(ws),
      "bbox", [round(min(w[i] for w in ws), 3) for i in range(3)], [round(max(w[i] for w in ws), 3) for i in range(3)])
bpy.ops.object.select_all(action="DESELECT")
bpy.context.view_layer.objects.active = None
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, "untitled.blend"), copy=True)

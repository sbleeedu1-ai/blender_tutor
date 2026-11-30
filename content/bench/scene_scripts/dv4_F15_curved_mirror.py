"""dev4 F15: a convex road mirror modelled for a game engine. The asker subdivided and smoothed the curved mesh, but in
the engine the reflected picture on it still looks faceted. Reply that solved it: make the mirror mesh flat and give
it a normal map that is smooth and curved (bake the curved shape into a normal map for a flat plane).
CurvedMirror: a 2 x 2 m grid (16 x 16) bulged into a dome (middle vertex moved up 0.3 with proportional editing, Sphere falloff, size 1.5),
Shade Smooth, already UV mapped (grid UVs), lying flat on the ground, facing +Z, dome top about z 0.3.
Run: blender -b content/bench/scenes/base/untitled.blend --python this.py"""
import os

import bpy

out = os.path.join(os.path.dirname(bpy.data.filepath), "..", "dv4_F15_curved_mirror")
os.makedirs(out, exist_ok=True)
bpy.data.objects.remove(bpy.data.objects["Cube"])
bpy.ops.mesh.primitive_grid_add(x_subdivisions=16, y_subdivisions=16, size=2, location=(0, 0, 0))
m = bpy.context.active_object
m.name = "CurvedMirror"
bpy.ops.object.mode_set(mode="EDIT")
bpy.ops.mesh.select_all(action="DESELECT")
bpy.ops.object.mode_set(mode="OBJECT")
min(m.data.vertices, key=lambda v: v.co.length).select = True  # the middle vertex
bpy.ops.object.mode_set(mode="EDIT")
bpy.ops.transform.translate(value=(0, 0, 0.3), use_proportional_edit=True, proportional_edit_falloff="SPHERE",
                            proportional_size=1.5)
bpy.ops.mesh.select_all(action="DESELECT")
bpy.ops.object.mode_set(mode="OBJECT")
bpy.ops.object.shade_smooth()
zs = [v.co.z for v in m.data.vertices]
xs = [v.co.x for v in m.data.vertices]
print("z range", round(min(zs), 3), round(max(zs), 3), "x range", round(min(xs), 3), round(max(xs), 3))
bpy.ops.object.select_all(action="DESELECT")
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, "untitled.blend"), copy=True)

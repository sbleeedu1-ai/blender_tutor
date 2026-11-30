"""dv2_D08_sculpt_note (dev2 D08): a UV Sphere in Sculpt Mode with a light-blue scribble over it, as in the asker's
post (while practising sculpting a blue drawing appeared and they cannot find the eraser): an annotation, which
the Annotate tool draws or D + left-drag makes by accident. The annotation data and its layer "Note" come from
gpencil.annotation_add (the operator the Annotate tool runs on its first stroke; its layer colour is the 5.2 default
light blue (0.38, 0.61, 0.78), checked by running). A stroke cannot be drawn in background mode, so its points are
written into that layer's frame (3D-placed zig-zag in front of the sphere). The Cube is removed.
Run: blender -b content/bench/scenes/base/untitled.blend --python this.py"""
import os

import bpy

bpy.data.objects.remove(bpy.data.objects["Cube"])
bpy.ops.mesh.primitive_uv_sphere_add(radius=1.0, location=(0, 0, 0))
ob = bpy.context.active_object
ob.name = "Sphere"
area = [a for a in bpy.data.screens["Layout"].areas if a.type == "VIEW_3D"][0]
with bpy.context.temp_override(window=bpy.context.window_manager.windows[0], area=area,
                               region=[r for r in area.regions if r.type == "WINDOW"][0], space_data=area.spaces[0]):
    bpy.ops.gpencil.annotation_add()
note = bpy.context.scene.annotation
layer = note.layers["Note"]
frame = layer.frames[0] if len(layer.frames) else layer.frames.new(bpy.context.scene.frame_current)
for row in range(2):
    stroke = frame.strokes.new()
    stroke.display_mode = "3DSPACE"
    pts = [(-0.8 + 0.1 * i, -1.05, 0.3 - 0.5 * row + (0.15 if i % 2 else -0.15)) for i in range(17)]
    stroke.points.add(len(pts))
    for p, co in zip(stroke.points, pts, strict=True):
        p.co = co
bpy.ops.object.mode_set(mode="SCULPT")
out = os.path.join(os.path.dirname(bpy.data.filepath), "..", "dv2_D08_sculpt_note")
os.makedirs(out, exist_ok=True)
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, "untitled.blend"), copy=True)

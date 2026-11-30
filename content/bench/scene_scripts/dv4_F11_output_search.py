"""dv4 F11: the asker's scene with the Properties editor on the Output tab; resolution set to 1280 x 720 and an
object "Robot" stand for their own work. The case setup types "post" into the Properties editor's search field
(Ctrl+F), which 5.2 does not save in the .blend; then only Post Processing stays open and Format, Frame Range,
Output, Metadata are collapsed and greyed (screenshot 2026-11-29). One reading of the asker's symptom; the cause was
not answered in the original post.
Run: blender -b content/bench/scenes/base/untitled.blend --python this.py"""
import os

import bpy

sc = bpy.context.scene
sc.render.resolution_x, sc.render.resolution_y = 1280, 720
bpy.data.objects["Cube"].name = "Robot"
for scr in bpy.data.screens:
    for area in scr.areas:
        if area.type == "PROPERTIES":
            area.spaces[0].context = "OUTPUT"
out = os.path.join(os.path.dirname(bpy.data.filepath), "..", "dv4_F11_output_search")
os.makedirs(out, exist_ok=True)
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, "untitled.blend"), copy=True)

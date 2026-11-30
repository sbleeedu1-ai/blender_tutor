"""dv2_D10_texpaint (dev2 D10): the base Cube (it has UVs) in Texture Paint Mode with a paint texture, as when a
lecture's texture-painting step starts and the next instruction is to turn on face mask mode. The texture comes
from the Texture Slots panel's + > Base Color (paint.add_texture_paint_slot, 1024 px, name "Cube Base Color"),
which makes the image and an Image Texture node linked to Base Color. Paint Mask (Face Selection Masking) is off.
Run: blender -b content/bench/scenes/base/untitled.blend --python this.py"""
import os

import bpy

ob = bpy.data.objects["Cube"]
bpy.context.view_layer.objects.active = ob
ob.select_set(True)
bpy.ops.object.mode_set(mode="TEXTURE_PAINT")
area = [a for a in bpy.data.screens["Layout"].areas if a.type == "VIEW_3D"][0]
with bpy.context.temp_override(window=bpy.context.window_manager.windows[0], area=area,
                               region=[r for r in area.regions if r.type == "WINDOW"][0], space_data=area.spaces[0]):
    bpy.ops.paint.add_texture_paint_slot(type="BASE_COLOR", slot_type="IMAGE", name="Cube Base Color",
                                         width=1024, height=1024)
assert not ob.data.use_paint_mask
out = os.path.join(os.path.dirname(bpy.data.filepath), "..", "dv2_D10_texpaint")
os.makedirs(out, exist_ok=True)
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, "untitled.blend"), copy=True)

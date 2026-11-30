"""dv4 F13: the default scene rendered with Cycles, where the camera's Lens Type was left on Panoramic > Fisheye
Equisolid (a setting tried while studying cameras). The Solid viewport, even through the camera, draws it as a normal
perspective view, but F12 renders a round fisheye picture. Object Mode. Camera data "Camera".
Run: blender -b content/bench/scenes/base/untitled.blend --python this.py"""
import os

import bpy

sc = bpy.context.scene
sc.render.engine = "CYCLES"
sc.cycles.samples = 16
cam = bpy.data.cameras["Camera"]
cam.type = "PANO"
cam.panorama_type = "FISHEYE_EQUISOLID"
out = os.path.join(os.path.dirname(bpy.data.filepath), "..", "dv4_F13_fisheye_cam")
os.makedirs(out, exist_ok=True)
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, "untitled.blend"), copy=True)

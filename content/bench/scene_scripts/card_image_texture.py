"""card image-texture-base-color: the base scene (default Cube with its Material, plain Principled BSDF) plus a
picture file next to it, wood.png (a 64x64 brown checker), so the card's Open step has a file to pick.
The bench copies files next to the .blend into the run folder, so `image.open` reads it there.
Run: blender -b content/bench/scenes/base/untitled.blend --python this.py"""
import os

import bpy

out = os.path.join(os.path.dirname(bpy.data.filepath), "..", "card_image_texture")
os.makedirs(out, exist_ok=True)
W = H = 64
img = bpy.data.images.new("wood", W, H)
px = []
for j in range(H):
    for i in range(W):
        dark = ((i // 8) + (j // 8)) % 2
        px += [0.25, 0.12, 0.04, 1.0] if dark else [0.7, 0.45, 0.2, 1.0]
img.pixels = px
img.filepath_raw = os.path.join(out, "wood.png")
img.file_format = "PNG"
img.save()
bpy.data.images.remove(img)
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, "untitled.blend"), copy=True)

"""dev4 F21: three letter-like shapes imported with File > Import > Scalable Vector Graphics (.svg) as curves.
The importer gives every path of the same fill colour one shared material (executed in 5.2.5: one "SVGMat" with a
Diffuse BSDF, 3 users), so changing the colour of one letter changes all of them.
Objects S, K, Y (named after the path ids), all blue (#1f6fd0), sharing one material.
Run: blender -b content/bench/scenes/base/untitled.blend --python this.py"""
import os

import bpy

SVG = """<svg xmlns="http://www.w3.org/2000/svg" width="300" height="100" viewBox="0 0 300 100">
<path id="S" d="M10 10 L90 10 L90 30 L30 30 L30 40 L90 40 L90 90 L10 90 L10 70 L70 70 L70 60 L10 60 Z" fill="#1f6fd0"/>
<path id="K" d="M110 10 L130 10 L130 40 L160 10 L185 10 L145 50 L185 90 L160 90 L130 60 L130 90 L110 90 Z" fill="#1f6fd0"/>
<path id="Y" d="M200 10 L222 10 L240 40 L258 10 L280 10 L250 55 L250 90 L230 90 L230 55 Z" fill="#1f6fd0"/>
</svg>
"""
out = os.path.join(os.path.dirname(bpy.data.filepath), "..", "dv4_F21_svg_letters")
os.makedirs(out, exist_ok=True)
path = os.path.join(bpy.app.tempdir, "sky_logo.svg")
with open(path, "w") as f:
    f.write(SVG)
bpy.data.objects.remove(bpy.data.objects["Cube"])
bpy.ops.import_curve.svg(filepath=path)
for name in "SKY":
    ob = bpy.data.objects[name]
    print(name, ob.type, [(m.name, m.users) for m in ob.data.materials])
bpy.ops.object.select_all(action="DESELECT")
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, "untitled.blend"), copy=True)

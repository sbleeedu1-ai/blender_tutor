"""dev4 F16: a Grease Pencil drawing imported from an SVG (File > Import > SVG as Grease Pencil). The importer writes
the SVG colours into the point attribute vertex_color (stroke) and the curve attribute fill_color (fill)
(executed in 5.2.5: vertex_color (0,0,0,1), fill_color blue). The asker then made a red material "Leaf Red" and
assigned it to every stroke (edit mode, select all, Assign), so Solid mode shows red but Material Preview / render
still show the imported blue fill and black lines.
Run: blender -b content/bench/scenes/base/untitled.blend --python this.py"""
import os

import bpy

SVG = """<svg xmlns="http://www.w3.org/2000/svg" width="300" height="100" viewBox="0 0 300 100">
<path d="M10 90 L50 10 L90 90 L70 90 L50 50 L30 90 Z" fill="#1f6fd0" stroke="#000000" stroke-width="2"/>
<path d="M110 10 L170 10 L170 90 L110 90 Z" fill="#1f6fd0" stroke="#000000" stroke-width="2"/>
<path d="M200 10 L280 10 L280 30 L220 30 L220 70 L280 70 L280 90 L200 90 Z" fill="#1f6fd0" stroke="#000000" stroke-width="2"/>
</svg>
"""
out = os.path.join(os.path.dirname(bpy.data.filepath), "..", "dv4_F16_gp_svg_color")
os.makedirs(out, exist_ok=True)
svg_dir = bpy.app.tempdir
with open(os.path.join(svg_dir, "leaves.svg"), "w") as f:
    f.write(SVG)
bpy.data.objects.remove(bpy.data.objects["Cube"])
bpy.ops.wm.grease_pencil_import_svg(filepath=os.path.join(svg_dir, "leaves.svg"), directory=svg_dir,
                                    files=[{"name": "leaves.svg"}])
gp = bpy.context.active_object
gp.name = "Leaves"
mat = bpy.data.materials.new("Leaf Red")
bpy.data.materials.create_gpencil_data(mat)
mat.grease_pencil.show_fill = True
mat.grease_pencil.color = (0.8, 0.02, 0.02, 1)
mat.grease_pencil.fill_color = (0.8, 0.02, 0.02, 1)
gp.data.materials.append(mat)
gp.active_material_index = len(gp.data.materials) - 1
bpy.ops.object.mode_set(mode="EDIT")
bpy.ops.grease_pencil.select_all(action="SELECT")
bpy.ops.grease_pencil.stroke_material_set(material="Leaf Red")  # material panel Assign button
bpy.ops.grease_pencil.select_all(action="DESELECT")
bpy.ops.object.mode_set(mode="OBJECT")
for layer in gp.data.layers:
    for fr in layer.frames:
        a = fr.drawing.attributes
        print(layer.name, len(a["vertex_color"].data), [m.value for m in a["material_index"].data],
              list(a["fill_color"].data[0].color))
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, "untitled.blend"), copy=True)

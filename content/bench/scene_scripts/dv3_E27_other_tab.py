"""dev3 E27: the Layout tab's 3D View is still in Local View of the Cube (the learner isolated it earlier), and a
Monkey was added later in the Shading tab (which is not in local view). Back in Layout the Monkey is in the
Outliner but not in the viewport. The scene file is the state after adding the Monkey (nothing hidden, nothing
excluded); the bench `setup` enters local view of the Cube only (Monkey not selected) to rebuild the isolated view.
Run: blender -b content/bench/scenes/base/untitled.blend --python this.py"""
import os

import bpy

bpy.ops.mesh.primitive_monkey_add(location=(2.5, 0, 1))
monkey = bpy.context.active_object
monkey.name = "Suzanne"
cube = bpy.data.objects["Cube"]
bpy.ops.object.select_all(action="DESELECT")
cube.select_set(True)
bpy.context.view_layer.objects.active = cube
out = os.path.join(os.path.dirname(bpy.data.filepath), "..", "dv3_E27_other_tab")
os.makedirs(out, exist_ok=True)
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, "untitled.blend"), copy=True)

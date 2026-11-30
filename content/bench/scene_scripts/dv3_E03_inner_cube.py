"""dv3 E03: a big box "Room" (5 m) with a small cube "Cube.001" newly added at the 3D cursor, i.e. inside the
box at the origin. In the viewport the asker only ever sees/clicks the big box, which stays the selected, active
object, so G moves the box and never the small cube. Object Mode, Room selected and active.
Run: blender -b content/bench/scenes/base/untitled.blend --python this.py"""
import os

import bpy

room = bpy.data.objects["Cube"]
room.name = "Room"
room.scale = (2.5, 2.5, 2.5)
room.location = (0, 0, 2.5)
bpy.context.scene.cursor.location = (0, 0, 2.5)
bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0, 0, 2.5))
bpy.context.active_object.name = "Cube.001"
bpy.ops.object.select_all(action="DESELECT")
room.select_set(True)
bpy.context.view_layer.objects.active = room
out = os.path.join(os.path.dirname(bpy.data.filepath), "..", "dv3_E03_inner_cube")
os.makedirs(out, exist_ok=True)
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, "untitled.blend"), copy=True)

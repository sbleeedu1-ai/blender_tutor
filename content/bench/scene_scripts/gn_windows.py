"""Q44: three windows that each carry the same Geometry Nodes group "창문" with their own value.
The user just changed Frame Width on Window.001 (active, 0.15); the other two still have 0.05.
States/base.json has no geometry-nodes objects, so this scene builds them on top of the base scene.
Run: blender -b content/bench/scenes/base/untitled.blend --python this.py"""
import os

import bpy

for ob in list(bpy.data.objects):
    if ob.type == "MESH":
        bpy.data.objects.remove(ob)

ng = bpy.data.node_groups.new("창문", "GeometryNodeTree")
ng.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
ng.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
width = ng.interface.new_socket("Frame Width", in_out="INPUT", socket_type="NodeSocketFloat")
width.default_value = 0.05
width.min_value = 0.0
gi = ng.nodes.new("NodeGroupInput")
go = ng.nodes.new("NodeGroupOutput")
ext = ng.nodes.new("GeometryNodeExtrudeMesh")  # frame depth follows Frame Width
ng.links.new(gi.outputs["Geometry"], ext.inputs["Mesh"])
ng.links.new(gi.outputs["Frame Width"], ext.inputs["Offset Scale"])
ng.links.new(ext.outputs["Mesh"], go.inputs["Geometry"])

key = width.identifier
for i, value in enumerate([0.05, 0.15, 0.05]):
    me = bpy.data.meshes.new(f"Window{i}")
    me.from_pydata([(-0.5, 0, -0.7), (0.5, 0, -0.7), (0.5, 0, 0.7), (-0.5, 0, 0.7)], [], [(0, 1, 2, 3)])
    ob = bpy.data.objects.new("Window" if i == 0 else f"Window.{i:03d}", me)
    bpy.context.scene.collection.objects.link(ob)
    ob.location = (i * 1.5 - 1.5, 0, 1)
    mod = ob.modifiers.new("GeometryNodes", "NODES")
    mod.node_group = ng
    getattr(mod.properties.inputs, key).value = value  # 5.2: inputs live under modifier.properties.inputs
for ob in bpy.data.objects:
    ob.select_set(False)
active = bpy.data.objects["Window.001"]
active.select_set(True)
bpy.context.view_layer.objects.active = active

out = os.path.join(os.path.dirname(bpy.data.filepath), "..", "gn_windows")
os.makedirs(out, exist_ok=True)
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, "창문.blend"), copy=True)

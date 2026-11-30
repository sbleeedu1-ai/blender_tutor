"""dev3 E11: the asker wants a glow around a bright lamp (found a tutorial saying "add a Glare node") but looked
for Glare in the Shader Editor's Add menu, where it does not exist (Glare is a Compositor node).
Scene: a small emissive sphere (material Lamp, Emission Strength 15) on a floor. The compositor already has the
tree the New button makes (Render Layers -> Group Output), so the only job left is adding and wiring Glare.
Run: blender -b content/bench/scenes/base/untitled.blend --python this.py"""
import os

import bpy

out = os.path.join(os.path.dirname(bpy.data.filepath), "..", "dv3_E11_glare_compositor")
os.makedirs(out, exist_ok=True)
sc = bpy.context.scene

bpy.data.objects.remove(bpy.data.objects["Cube"])
bpy.ops.mesh.primitive_plane_add(size=8, location=(0, 0, -0.5))
bpy.context.active_object.name = "Floor"
bpy.ops.mesh.primitive_uv_sphere_add(radius=0.4, location=(0, 0, 0))
lamp = bpy.context.active_object
lamp.name = "Lamp"
bpy.ops.object.shade_smooth()
mat = bpy.data.materials.new("Lamp")
nt = mat.node_tree
for n in list(nt.nodes):
    nt.nodes.remove(n)
emi = nt.nodes.new("ShaderNodeEmission")
emi.inputs["Strength"].default_value = 15.0
o = nt.nodes.new("ShaderNodeOutputMaterial")
nt.links.new(emi.outputs["Emission"], o.inputs["Surface"])
lamp.data.materials.append(mat)

# what the Compositor's New button gives: Render Layers -> Group Output (Image)
tree = bpy.data.node_groups.new("Compositing Nodetree", "CompositorNodeTree")
tree.interface.new_socket("Image", in_out="OUTPUT", socket_type="NodeSocketColor")
rl = tree.nodes.new("CompositorNodeRLayers")
rl.location = (-300, 0)
go = tree.nodes.new("NodeGroupOutput")
go.location = (300, 0)
tree.links.new(rl.outputs["Image"], go.inputs["Image"])
sc.compositing_node_group = tree
sc.render.use_compositing = True
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, "untitled.blend"), copy=True)

"""base_nav_off (Q19): the base scene with Preferences > Interface > Editors > Navigation Controls off
(data/eval/dev50/states_20261114/base_nav_off.settings.json: Preferences.view.show_navigate_ui = False,
show_gizmo / show_gizmo_navigate still True, so the axis gizmo stays).
Preferences are not stored in a .blend and the bench starts with --factory-startup, so the .blend is a plain copy
of base and the case's `setup` turns show_navigate_ui off before the answer is played.
Run: blender -b content/bench/scenes/base/untitled.blend --python this.py"""
import os

import bpy

out = os.path.join(os.path.dirname(bpy.data.filepath), "..", "base_nav_off")
os.makedirs(out, exist_ok=True)
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, "untitled.blend"), copy=True)

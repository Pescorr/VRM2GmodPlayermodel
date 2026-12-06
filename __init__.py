# Blender 5.0 Extension format uses blender_manifest.toml instead of bl_info
# Keep bl_info for backwards compatibility with Blender 4.x legacy addon install
bl_info = {
    "name": "VRM to GMod Playermodel",
    "author": "Pescorr",
    "version": (0, 2, 0),
    "blender": (4, 0, 0),
    "location": "View3D > Sidebar > VRM2GMod",
    "description": "Convert VRM/VRC/3D models to Garry's Mod playermodels & NPCs",
    "category": "Import-Export",
}

import bpy

from . import preferences
from .operators import (
    bone_remap,
    mesh_prepare,
    material_convert,
    physics_generate,
    qc_generate,
    convert_full,
    weight_paint,
    flex_detect,
    auto_rig,
    material_setup_op,
    apply_a_pose,
    texture_scan,
    smd_export,
)
from .ui import (
    panel_main,
    panel_paths,
    panel_weight_paint,
    panel_flex,
    panel_material,
    panel_material_advanced,
    panel_diagnostics,
)

modules = [
    preferences,
    bone_remap,
    mesh_prepare,
    material_convert,
    physics_generate,
    qc_generate,
    convert_full,
    weight_paint,
    flex_detect,
    auto_rig,
    material_setup_op,
    apply_a_pose,
    texture_scan,
    smd_export,
    panel_main,
    panel_paths,
    panel_weight_paint,
    panel_flex,
    panel_material,
    panel_material_advanced,
    panel_diagnostics,
]


def register():
    for mod in modules:
        mod.register()


def unregister():
    for mod in reversed(modules):
        mod.unregister()


if __name__ == "__main__":
    register()

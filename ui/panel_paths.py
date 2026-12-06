import os
import bpy
from bpy.types import Panel

from ..preferences import get_preferences


class VRM2GMOD_PT_PathSettings(Panel):
    """パス設定サブパネル（折りたたみ可能）"""
    bl_label = "パス設定"
    bl_idname = "VRM2GMOD_PT_paths"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "VRM2GMod"
    bl_parent_id = "VRM2GMOD_PT_main"
    bl_options = {'DEFAULT_CLOSED'}

    def draw(self, context):
        layout = self.layout

        try:
            prefs = get_preferences(context)
        except (KeyError, AttributeError):
            layout.label(text="アドオン設定が読み込めません", icon='ERROR')
            return

        # Auto-detect button
        layout.operator("vrm2gmod.auto_detect_paths",
                         text="出力先から自動検出", icon='VIEWZOOM')
        layout.separator()

        # studiomdl.exe path with status icon
        row = layout.row(align=True)
        studiomdl_ok = (prefs.studiomdl_path
                        and os.path.isfile(
                            bpy.path.abspath(prefs.studiomdl_path)))
        row.label(text="", icon='CHECKMARK' if studiomdl_ok else 'X')
        row.prop(prefs, "studiomdl_path", text="studiomdl")

        # GMod addons path with status icon
        row = layout.row(align=True)
        addons_ok = (prefs.gmod_addons_path
                     and os.path.isdir(
                         bpy.path.abspath(prefs.gmod_addons_path)))
        row.label(text="", icon='CHECKMARK' if addons_ok else 'X')
        row.prop(prefs, "gmod_addons_path", text="addons")

        # VTFCmd path (optional)
        row = layout.row(align=True)
        vtfcmd_ok = (prefs.vtfcmd_path
                     and os.path.isfile(
                         bpy.path.abspath(prefs.vtfcmd_path)))
        icon = 'CHECKMARK' if vtfcmd_ok else 'REMOVE'
        row.label(text="", icon=icon)
        row.prop(prefs, "vtfcmd_path", text="VTFCmd")
        row.enabled = False  # VTFCmd is optional (built-in writer available)


classes = (
    VRM2GMOD_PT_PathSettings,
)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)

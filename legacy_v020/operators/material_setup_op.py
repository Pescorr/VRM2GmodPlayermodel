"""Operator: Disable VRM/VRC/MMD special materials before conversion."""

import bpy
from bpy.types import Operator

from ..utils.material_setup import disable_vrm_mtoon_materials, detect_special_materials


class VRM2GMOD_OT_MaterialSetup(Operator):
    """VRM/VRC/MMDマテリアルをPrincipled BSDFに変換"""
    bl_idname = "vrm2gmod_legacy.material_setup"
    bl_label = "マテリアル再設定"
    bl_description = (
        "VRM MToon, lilToon, MMD等の特殊シェーダーを無効化し、"
        "Principled BSDFに変換します"
    )
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        # Detect before converting (for reporting)
        detected = detect_special_materials()
        total_detected = sum(len(v) for v in detected.values())

        if total_detected == 0:
            self.report({'INFO'}, "特殊シェーダーは検出されませんでした")
            return {'FINISHED'}

        converted = disable_vrm_mtoon_materials()

        if converted:
            self.report(
                {'INFO'},
                f"{len(converted)}個のマテリアルをPrincipled BSDFに変換: "
                f"{', '.join(converted[:5])}"
                f"{'...' if len(converted) > 5 else ''}")
        else:
            self.report(
                {'WARNING'},
                f"{total_detected}個の特殊シェーダーを検出しましたが、"
                "自動変換できませんでした。手動で変換してください")

        return {'FINISHED'}


classes = (VRM2GMOD_OT_MaterialSetup,)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)

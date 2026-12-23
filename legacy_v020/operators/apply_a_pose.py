"""Operator: Apply A-pose correction to ValveBiped skeleton."""

import bpy
from bpy.types import Operator

from ..utils.bone_utils import find_armature
from ..utils.pose_correction import apply_a_pose


class VRM2GMOD_OT_ApplyAPose(Operator):
    """ValveBipedスケルトンにA-ポーズを適用"""
    bl_idname = "vrm2gmod_legacy.apply_a_pose"
    bl_label = "A-ポーズ変換"
    bl_description = (
        "T-ポーズからA-ポーズ（male_07準拠）に変換します。"
        "ボーンリマップ後に実行してください"
    )
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        armature = find_armature(context)
        if not armature:
            return False
        return "ValveBiped.Bip01_Pelvis" in armature.data.bones

    def execute(self, context):
        armature = find_armature(context)
        if not armature:
            self.report({'ERROR'}, "アーマチュアが見つかりません")
            return {'CANCELLED'}

        # Find child mesh
        mesh_obj = None
        for obj in context.view_layer.objects:
            try:
                if obj.type == 'MESH' and obj.parent == armature:
                    mesh_obj = obj
                    break
            except ReferenceError:
                continue

        if not mesh_obj:
            self.report({'ERROR'}, "メッシュが見つかりません")
            return {'CANCELLED'}

        try:
            apply_a_pose(armature, mesh_obj)
            self.report({'INFO'}, "A-ポーズ変換完了")
            return {'FINISHED'}
        except Exception as e:
            self.report({'ERROR'}, f"A-ポーズ変換エラー: {e}")
            return {'CANCELLED'}


classes = (VRM2GMOD_OT_ApplyAPose,)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)

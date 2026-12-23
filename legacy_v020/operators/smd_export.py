"""Operator: Standalone SMD export."""

import os

import bpy
from bpy.types import Operator

from ..utils.bone_utils import find_armature
from ..utils.material_names import sanitize_name
from ..utils.smd_export import write_reference_smd


class VRM2GMOD_OT_SMDExport(Operator):
    """SMDファイルを単体エクスポート"""
    bl_idname = "vrm2gmod_legacy.smd_export"
    bl_label = "SMDエクスポート"
    bl_description = (
        "現在のメッシュとスケルトンからSMDファイルを出力します。"
        "ボーンリマップ・メッシュ準備後に実行してください"
    )
    bl_options = {'REGISTER'}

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

        props = context.scene.vrm2gmod
        model_name = sanitize_name(props.model_name) or "my_model"

        output_base = bpy.path.abspath(props.output_path)
        if not output_base:
            output_base = os.path.join(
                os.path.dirname(bpy.data.filepath or os.getcwd()),
                "vrm2gmod_output")

        compile_dir = os.path.join(output_base, "compile")
        os.makedirs(compile_dir, exist_ok=True)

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

        if context.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')

        smd_path = os.path.join(compile_dir, f"{model_name}.smd")
        naming_mode = getattr(props, 'material_naming', 'SEQUENTIAL')
        ok = write_reference_smd(
            smd_path, armature, mesh_obj,
            model_name=model_name, naming_mode=naming_mode)

        if ok and os.path.isfile(smd_path):
            size_kb = os.path.getsize(smd_path) / 1024
            self.report(
                {'INFO'},
                f"SMDエクスポート成功: {model_name}.smd ({size_kb:.0f} KB)")
            return {'FINISHED'}

        self.report({'ERROR'}, "SMDファイルの書き出しに失敗しました")
        return {'CANCELLED'}


classes = (VRM2GMOD_OT_SMDExport,)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)

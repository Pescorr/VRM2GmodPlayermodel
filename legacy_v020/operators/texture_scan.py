"""Operator: Scan and validate textures, sanitize material names."""

import bpy
from bpy.types import Operator

from ..utils.bone_utils import find_armature
from ..utils.material_names import sanitize_name, collect_materials_ordered, build_material_name_map


class VRM2GMOD_OT_TextureScan(Operator):
    """テクスチャスキャン＋マテリアル名サニタイズ"""
    bl_idname = "vrm2gmod_legacy.texture_scan"
    bl_label = "テクスチャスキャン"
    bl_description = (
        "マテリアルのテクスチャ状態を検出し、"
        "マテリアル名マッピングをプレビュー表示します"
    )
    bl_options = {'REGISTER'}

    def execute(self, context):
        # Trigger the existing scan_materials operator to populate material_items
        try:
            bpy.ops.vrm2gmod_legacy.scan_materials()
        except Exception:
            pass

        # Show material name mapping preview
        armature = find_armature(context)
        mesh_objects = []
        if armature:
            for obj in context.view_layer.objects:
                try:
                    if obj.type == 'MESH' and obj.parent == armature:
                        mesh_objects.append(obj)
                except ReferenceError:
                    continue

        if not mesh_objects:
            # Try all mesh objects if no armature
            mesh_objects = [
                obj for obj in context.view_layer.objects
                if obj.type == 'MESH']

        if not mesh_objects:
            self.report({'WARNING'}, "メッシュオブジェクトが見つかりません")
            return {'FINISHED'}

        materials = collect_materials_ordered(mesh_objects)
        props = context.scene.vrm2gmod
        model_name = sanitize_name(props.model_name) or "my_model"
        naming_mode = getattr(props, 'material_naming', 'SEQUENTIAL')
        name_map = build_material_name_map(materials, model_name, naming_mode)

        # Report summary
        lines = [f"{len(materials)}マテリアル検出:"]
        for mat in materials[:8]:
            safe_name = name_map.get(mat.name, "?")
            lines.append(f"  {mat.name} -> {safe_name}")
        if len(materials) > 8:
            lines.append(f"  ...他{len(materials) - 8}個")

        self.report({'INFO'}, " | ".join(lines))
        return {'FINISHED'}


classes = (VRM2GMOD_OT_TextureScan,)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)

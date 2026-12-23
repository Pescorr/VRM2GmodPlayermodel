import os
import bpy
from bpy.types import Panel, Operator

from ..utils.bone_utils import find_armature


class VRM2GMOD_OT_ScanMaterials(Operator):
    """マテリアルのテクスチャ状態をスキャン"""
    bl_idname = "vrm2gmod.scan_materials"
    bl_label = "テクスチャスキャン"
    bl_description = "全マテリアルのテクスチャ取得状態をスキャンして表示"
    bl_options = {'REGISTER'}

    @classmethod
    def poll(cls, context):
        return find_armature(context) is not None

    def execute(self, context):
        from ..utils.material_names import (
            collect_materials_ordered,
            build_material_name_map,
            sanitize_name,
        )
        from ..utils.texture_utils import check_texture_status
        from ..data.vmt_properties import save_advanced_props, restore_advanced_props

        armature = find_armature(context)
        props = context.scene.vrm2gmod

        mesh_objects = [obj for obj in context.scene.objects
                        if obj.type == 'MESH' and obj.parent == armature]

        materials = collect_materials_ordered(mesh_objects)
        if not materials:
            self.report({'WARNING'}, "マテリアルが見つかりません")
            return {'CANCELLED'}

        model_name = sanitize_name(props.model_name) or "my_vrm_model"
        naming_mode = getattr(props, 'material_naming', 'SEQUENTIAL')
        mat_name_map = build_material_name_map(
            materials, model_name=model_name, naming_mode=naming_mode)

        # Preserve existing overrides and VMT advanced properties
        existing_overrides = {}
        for item in props.material_items:
            if item.override_texture:
                existing_overrides[item.blender_name] = item.override_texture
        saved_advanced = save_advanced_props(props.material_items)

        props.material_items.clear()

        ok_count = 0
        missing_count = 0
        solid_count = 0

        for mat in materials:
            item = props.material_items.add()
            item.blender_name = mat.name
            item.safe_name = mat_name_map[mat.name]

            # Restore existing override
            if mat.name in existing_overrides:
                override_path = existing_overrides[mat.name]
                abs_path = bpy.path.abspath(override_path)
                if abs_path and os.path.isfile(abs_path):
                    item.override_texture = override_path
                    item.status = 'OVERRIDE'
                    ok_count += 1
                    continue

            status, color = check_texture_status(mat)
            item.status = status
            if color:
                item.base_color_r = color[0]
                item.base_color_g = color[1]
                item.base_color_b = color[2]
                item.base_color_a = color[3] if len(color) > 3 else 1.0

            if status == 'OK':
                ok_count += 1
            elif status == 'MISSING':
                missing_count += 1
            elif status == 'SOLID':
                solid_count += 1

        # Restore VMT advanced properties from before the scan
        restore_advanced_props(props.material_items, saved_advanced)

        self.report(
            {'INFO'},
            f"テクスチャスキャン完了: OK={ok_count}, 単色={solid_count}, "
            f"不明={missing_count}")
        return {'FINISHED'}


class VRM2GMOD_OT_RelinkTextures(Operator):
    """見つからない画像を、指定フォルダから同じファイル名で探して付け直す"""
    bl_idname = "vrm2gmod.relink_textures"
    bl_label = "テクスチャフォルダから接続"
    bl_description = (
        "画像ファイルが見つからないテクスチャ（作者のPCのパスのまま等）を、"
        "指定したフォルダの中から同じファイル名で探して付け直す（サブフォルダも検索）"
    )
    bl_options = {'REGISTER', 'UNDO'}

    directory: bpy.props.StringProperty(subtype='DIR_PATH')

    def invoke(self, context, event):
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    def execute(self, context):
        from ..utils.texture_utils import relink_missing_images
        folder = bpy.path.abspath(self.directory)
        if not os.path.isdir(folder):
            self.report({'ERROR'}, f"フォルダが見つかりません: {folder}")
            return {'CANCELLED'}
        relinked, still = relink_missing_images([folder])
        for line in relinked:
            self.report({'INFO'}, f"接続: {line}")
        if find_armature(context) is not None:
            bpy.ops.vrm2gmod.scan_materials()
        msg = f"テクスチャ接続: {len(relinked)}件"
        if still:
            msg += f" / 見つからない {len(still)}件: {', '.join(still[:5])}"
            self.report({'WARNING'}, msg)
        else:
            self.report({'INFO'}, msg)
        return {'FINISHED'}


class VRM2GMOD_PT_MaterialOverview(Panel):
    """マテリアル概要サブパネル（テクスチャ状態表示・手動割り当て）"""
    bl_label = "マテリアル概要"
    bl_idname = "VRM2GMOD_PT_material_overview"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "VRM2GMod"
    bl_parent_id = "VRM2GMOD_PT_main"
    bl_options = {'DEFAULT_CLOSED'}

    @classmethod
    def poll(cls, context):
        return find_armature(context) is not None

    def draw(self, context):
        layout = self.layout
        props = context.scene.vrm2gmod

        # Scan button
        row = layout.row(align=True)
        row.operator("vrm2gmod.scan_materials",
                     text="テクスチャスキャン", icon='VIEWZOOM')
        row.operator("vrm2gmod.relink_textures", icon='FILE_FOLDER')

        if len(props.material_items) == 0:
            layout.label(text="スキャンボタンを押してください", icon='INFO')
            return

        # Summary counts
        ok = sum(1 for i in props.material_items if i.status == 'OK')
        solid = sum(1 for i in props.material_items if i.status == 'SOLID')
        missing = sum(1 for i in props.material_items if i.status == 'MISSING')
        override = sum(1 for i in props.material_items
                       if i.status == 'OVERRIDE')
        total = len(props.material_items)

        row = layout.row()
        row.label(text=f"{total}個のマテリアル", icon='MATERIAL')

        # Status summary with color coding
        summary_parts = []
        if ok > 0:
            summary_parts.append(f"OK={ok}")
        if solid > 0:
            summary_parts.append(f"単色={solid}")
        if override > 0:
            summary_parts.append(f"手動={override}")
        if missing > 0:
            summary_parts.append(f"不明={missing}")
        if summary_parts:
            layout.label(text="  ".join(summary_parts))

        # Material list
        for item in props.material_items:
            box = layout.box()
            row = box.row(align=True)

            # Status icon
            if item.status == 'OK':
                icon = 'CHECKMARK'
            elif item.status == 'OVERRIDE':
                icon = 'FILE_IMAGE'
            elif item.status == 'SOLID':
                icon = 'COLORSET_01_VEC'
            else:  # MISSING
                icon = 'ERROR'

            # Material name: "safe_name (blender_name)"
            if item.safe_name:
                label = f"{item.safe_name} ({item.blender_name})"
            else:
                label = item.blender_name
            row.label(text=label, icon=icon)

            # Status label
            row.label(text=item.status)

            # Solid-color info
            if item.status == 'SOLID':
                r = int(item.base_color_r * 255)
                g = int(item.base_color_g * 255)
                b = int(item.base_color_b * 255)
                box.label(text=f"  色: #{r:02X}{g:02X}{b:02X} → 4x4 PNG生成")

            # Override texture path (for MISSING or user override)
            if item.status in ('MISSING', 'OVERRIDE', 'SOLID'):
                box.prop(item, "override_texture", text="手動指定")


classes = (
    VRM2GMOD_OT_ScanMaterials,
    VRM2GMOD_OT_RelinkTextures,
    VRM2GMOD_PT_MaterialOverview,
)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)

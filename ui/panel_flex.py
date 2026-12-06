import bpy
from bpy.types import Panel

from ..data.flex_mapping import GMOD_FLEX_LIMIT


class VRM2GMOD_PT_FlexExport(Panel):
    """表情エクスポート設定サブパネル（折りたたみ可能）"""
    bl_label = "表情エクスポート (Flex)"
    bl_idname = "VRM2GMOD_PT_flex_export"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "VRM2GMod"
    bl_parent_id = "VRM2GMOD_PT_main"
    bl_options = {'DEFAULT_CLOSED'}

    @classmethod
    def poll(cls, context):
        # Only show for PLAYERMODEL / NPC model types
        props = getattr(context.scene, 'vrm2gmod', None)
        if not props:
            return False
        return props.model_type in ('PLAYERMODEL', 'NPC')

    def draw(self, context):
        layout = self.layout
        props = context.scene.vrm2gmod

        layout.prop(props, "export_flex")

        if not props.export_flex:
            layout.label(text="無効時は従来の出力（flexなし）", icon='INFO')
            return

        # Detect button
        layout.operator("vrm2gmod.detect_shape_keys",
                         text="Shape Key検出", icon='SHAPEKEY_DATA')

        if len(props.flex_items) == 0:
            layout.label(text="検出ボタンを押してください", icon='INFO')
            return

        # Count assigned items (flex_target != 'NONE')
        assigned_count = sum(1 for item in props.flex_items
                             if item.flex_target != 'NONE')
        total_count = len(props.flex_items)
        layout.label(
            text=f"検出: {total_count}個 / 割当済み: {assigned_count}個",
            icon='SHAPEKEY_DATA')

        if assigned_count > GMOD_FLEX_LIMIT:
            layout.label(
                text=f"GMod上限{GMOD_FLEX_LIMIT}個を超えています",
                icon='ERROR')

        # Batch buttons
        row = layout.row(align=True)
        row.operator("vrm2gmod.flex_deselect_all",
                      text="全解除", icon='CHECKBOX_DEHLT')
        row.operator("vrm2gmod.flex_select_standard",
                      text="VRM標準のみ", icon='CHECKMARK')
        row.operator("vrm2gmod.flex_assign_all",
                      text="全自動割当", icon='FILE_TICK')

        # Shape key list with dropdown
        for item in props.flex_items:
            box = layout.box()
            row = box.row(align=True)

            # Shape key name with icon
            if item.is_standard:
                row.label(text=item.name, icon='SHAPEKEY_DATA')
            else:
                row.label(text=item.name, icon='BLANK1')

            # Flex target dropdown
            row.prop(item, "flex_target", text="")

            # Custom name input (only when CUSTOM is selected)
            if item.flex_target == 'CUSTOM':
                box.prop(item, "custom_flex_name", text="名前")


classes = (
    VRM2GMOD_PT_FlexExport,
)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)

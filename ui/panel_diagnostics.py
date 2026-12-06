import bpy
from bpy.types import Panel


class VRM2GMOD_PT_Diagnostics(Panel):
    """変換後診断レポートサブパネル"""
    bl_label = "診断レポート"
    bl_idname = "VRM2GMOD_PT_diagnostics"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "VRM2GMod"
    bl_parent_id = "VRM2GMOD_PT_main"
    bl_options = {'DEFAULT_CLOSED'}

    @classmethod
    def poll(cls, context):
        props = getattr(context.scene, 'vrm2gmod', None)
        if not props:
            return False
        return hasattr(props, 'diagnostic_items') and len(props.diagnostic_items) > 0

    def draw(self, context):
        layout = self.layout
        props = context.scene.vrm2gmod

        errors = sum(1 for d in props.diagnostic_items if d.level == 'ERROR')
        warnings = sum(1 for d in props.diagnostic_items if d.level == 'WARNING')
        infos = sum(1 for d in props.diagnostic_items if d.level == 'INFO')

        # Summary
        if errors > 0:
            layout.label(text=f"エラー: {errors}  警告: {warnings}",
                         icon='ERROR')
        elif warnings > 0:
            layout.label(text=f"警告: {warnings}  情報: {infos}",
                         icon='INFO')
        else:
            layout.label(text="問題なし", icon='CHECKMARK')

        # Detail list
        for item in props.diagnostic_items:
            row = layout.row()
            if item.level == 'ERROR':
                row.label(text=item.message, icon='CANCEL')
            elif item.level == 'WARNING':
                row.label(text=item.message, icon='ERROR')
            else:
                row.label(text=item.message, icon='CHECKMARK')


classes = (
    VRM2GMOD_PT_Diagnostics,
)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)

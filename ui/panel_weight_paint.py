import bpy
from bpy.types import Panel

from ..utils.bone_utils import find_armature
from ..data.bone_mapping import WEIGHT_PAINT_BONE_GROUPS


class VRM2GMOD_PT_WeightPaint(Panel):
    """ウェイトペイント用ボーン選択サブパネル（折りたたみ可能）"""
    bl_label = "ウェイトペイント"
    bl_idname = "VRM2GMOD_PT_weight_paint"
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
        if props.model_type not in ('PLAYERMODEL', 'NPC'):
            return False
        armature = find_armature(context)
        if armature is None:
            return False
        return "ValveBiped.Bip01_Pelvis" in armature.data.bones

    def draw(self, context):
        layout = self.layout
        armature = find_armature(context)

        # Find mesh child
        mesh_obj = None
        for obj in context.view_layer.objects:
            try:
                if obj.type == 'MESH' and obj.parent == armature:
                    mesh_obj = obj
                    break
            except ReferenceError:
                continue

        if mesh_obj is None:
            layout.label(text="メッシュが見つかりません", icon='ERROR')
            return

        for group_name, icon, bones in WEIGHT_PAINT_BONE_GROUPS:
            box = layout.box()
            box.label(text=group_name, icon=icon)
            col = box.column(align=True)
            for bone_name in bones:
                # Short display name: "ValveBiped.Bip01_R_Finger01" -> "R_Finger01"
                short = bone_name.replace("ValveBiped.Bip01_", "")

                # Enable/disable based on vertex group existence
                has_vg = bone_name in mesh_obj.vertex_groups
                row = col.row(align=True)
                row.enabled = has_vg

                # Highlight currently active bone
                is_active = (context.mode == 'WEIGHT_PAINT'
                             and mesh_obj.vertex_groups.active
                             and mesh_obj.vertex_groups.active.name == bone_name)
                if is_active:
                    row.alert = True

                op = row.operator(
                    "vrm2gmod.select_bone_weight",
                    text=short,
                    icon='BONE_DATA' if has_vg else 'BLANK1')
                op.bone_name = bone_name


classes = (
    VRM2GMOD_PT_WeightPaint,
)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)

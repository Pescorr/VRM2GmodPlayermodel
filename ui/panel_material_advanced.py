"""Advanced per-material VMT property panel (Phase 2).

Provides UI for setting Source Engine shader properties (phong, envmap,
selfillum, rimlight, etc.) on each material individually, with preset support.
"""

import bpy
from bpy.types import Panel, Operator
from bpy.props import EnumProperty, IntProperty

from ..data.vmt_properties import VMT_PRESET_ITEMS, apply_preset
from ..utils.bone_utils import find_armature


# ---------------------------------------------------------------------------
# Operators
# ---------------------------------------------------------------------------

class VRM2GMOD_OT_ApplyPreset(Operator):
    """選択マテリアルにVMTプリセットを適用"""
    bl_idname = "vrm2gmod.apply_material_preset"
    bl_label = "プリセット適用"
    bl_description = "選択したマテリアルにVMTプリセットを適用"
    bl_options = {'REGISTER', 'UNDO'}

    preset: EnumProperty(
        name="プリセット",
        items=VMT_PRESET_ITEMS,
        default='DEFAULT',
    )
    material_index: IntProperty(default=-1)

    def execute(self, context):
        props = context.scene.vrm2gmod
        idx = self.material_index
        if idx < 0:
            idx = props.active_material_advanced_index
        if idx < 0 or idx >= len(props.material_items):
            self.report({'WARNING'}, "マテリアルが選択されていません")
            return {'CANCELLED'}

        item = props.material_items[idx]
        apply_preset(item, self.preset)
        self.report({'INFO'},
                    f"プリセット '{self.preset}' を {item.safe_name or item.blender_name} に適用")
        return {'FINISHED'}


class VRM2GMOD_OT_ApplyPresetAll(Operator):
    """全マテリアルにVMTプリセットを一括適用"""
    bl_idname = "vrm2gmod.apply_material_preset_all"
    bl_label = "全マテリアルにプリセット適用"
    bl_description = "全マテリアルに同じVMTプリセットを一括適用"
    bl_options = {'REGISTER', 'UNDO'}

    preset: EnumProperty(
        name="プリセット",
        items=VMT_PRESET_ITEMS,
        default='DEFAULT',
    )

    def execute(self, context):
        props = context.scene.vrm2gmod
        if not props.material_items:
            self.report({'WARNING'}, "マテリアルがスキャンされていません")
            return {'CANCELLED'}

        for item in props.material_items:
            apply_preset(item, self.preset)

        self.report({'INFO'},
                    f"プリセット '{self.preset}' を {len(props.material_items)}個のマテリアルに適用")
        return {'FINISHED'}


# ---------------------------------------------------------------------------
# Panel
# ---------------------------------------------------------------------------

class VRM2GMOD_PT_MaterialAdvanced(Panel):
    """マテリアル詳細設定サブパネル"""
    bl_label = "マテリアル詳細設定"
    bl_idname = "VRM2GMOD_PT_material_advanced"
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

        if not props.material_items:
            layout.label(text="先にテクスチャスキャンを実行してください",
                         icon='INFO')
            return

        # ── Preset batch apply ──
        row = layout.row(align=True)
        row.label(text="一括プリセット:", icon='PRESET')
        op = row.operator("vrm2gmod.apply_material_preset_all",
                          text="デフォルト")
        op.preset = 'DEFAULT'
        op = row.operator("vrm2gmod.apply_material_preset_all",
                          text="ツルツル")
        op.preset = 'GLOSSY'
        op = row.operator("vrm2gmod.apply_material_preset_all",
                          text="マット")
        op.preset = 'MATTE'

        row = layout.row(align=True)
        op = row.operator("vrm2gmod.apply_material_preset_all",
                          text="発光")
        op.preset = 'EMISSIVE'
        op = row.operator("vrm2gmod.apply_material_preset_all",
                          text="メタル")
        op.preset = 'METAL'
        op = row.operator("vrm2gmod.apply_material_preset_all",
                          text="アンリット")
        op.preset = 'UNLIT'

        layout.separator()

        # ── Material selector ──
        n = len(props.material_items)
        idx = props.active_material_advanced_index
        if idx >= n:
            props.active_material_advanced_index = max(0, n - 1)
            idx = props.active_material_advanced_index

        # Navigation row
        row = layout.row(align=True)
        row.label(text=f"マテリアル ({idx + 1}/{n}):", icon='MATERIAL')
        sub = row.row(align=True)
        sub.enabled = idx > 0
        op_prev = sub.operator("vrm2gmod.material_nav", text="",
                               icon='TRIA_LEFT')
        op_prev.direction = -1
        sub = row.row(align=True)
        sub.enabled = idx < n - 1
        op_next = sub.operator("vrm2gmod.material_nav", text="",
                               icon='TRIA_RIGHT')
        op_next.direction = 1

        if idx < 0 or idx >= n:
            return

        item = props.material_items[idx]

        # Material name header
        box = layout.box()
        header = box.row()
        label = item.safe_name or item.blender_name
        header.label(text=f"{label} ({item.blender_name})", icon='NODE_MATERIAL')

        # Per-material preset
        row = box.row(align=True)
        row.label(text="プリセット:")
        for preset_id, preset_label, _ in VMT_PRESET_ITEMS:
            op = row.operator("vrm2gmod.apply_material_preset",
                              text=preset_label)
            op.preset = preset_id
            op.material_index = idx

        # ── Shader selector ──
        box.prop(item, "shader")

        is_vlg = (item.shader == 'VertexLitGeneric')

        # ── Specular / Phong ──
        if is_vlg:
            section = box.box()
            row = section.row()
            row.prop(item, "use_phong", text="スペキュラ / 光沢")
            if item.use_phong:
                col = section.column(align=True)
                col.prop(item, "phong_boost", text="強さ (Boost)")
                col.prop(item, "phong_exponent", text="鋭さ (Exponent)")

        # ── Half-Lambert ──
        if is_vlg:
            box.prop(item, "use_halflambert", text="Half Lambert (トゥーン風)")

        # ── Environment Map (Reflection) ──
        if is_vlg:
            section = box.box()
            row = section.row()
            row.prop(item, "use_envmap", text="環境マップ (反射・ツルツル)")
            if item.use_envmap:
                section.prop(item, "envmap_tint", text="反射色/強さ")

        # ── Self-illumination ──
        section = box.box()
        row = section.row()
        row.prop(item, "use_selfillum", text="自発光 (グロー)")
        if item.use_selfillum:
            section.prop(item, "selfillum_tint", text="発光色")

        # ── Rim Light ──
        if is_vlg:
            section = box.box()
            row = section.row()
            row.prop(item, "use_rimlight", text="リムライト (輪郭光)")
            if item.use_rimlight:
                col = section.column(align=True)
                col.prop(item, "rimlight_exponent", text="鋭さ")
                col.prop(item, "rimlight_boost", text="強さ")

        # ── Color Tint ──
        section = box.box()
        row = section.row()
        row.prop(item, "use_color2", text="カラーティント")
        if item.use_color2:
            section.prop(item, "color2", text="色")


class VRM2GMOD_OT_MaterialNav(Operator):
    """マテリアル選択を前後に移動"""
    bl_idname = "vrm2gmod.material_nav"
    bl_label = "マテリアル移動"
    bl_options = {'INTERNAL'}

    direction: IntProperty(default=1)

    def execute(self, context):
        props = context.scene.vrm2gmod
        n = len(props.material_items)
        if n == 0:
            return {'CANCELLED'}
        new_idx = props.active_material_advanced_index + self.direction
        props.active_material_advanced_index = max(0, min(new_idx, n - 1))
        return {'FINISHED'}


# ---------------------------------------------------------------------------
# Registration
# ---------------------------------------------------------------------------

classes = (
    VRM2GMOD_OT_ApplyPreset,
    VRM2GMOD_OT_ApplyPresetAll,
    VRM2GMOD_OT_MaterialNav,
    VRM2GMOD_PT_MaterialAdvanced,
)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)

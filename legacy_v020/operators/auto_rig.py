"""Auto-rigging operator for 超アバウトモード (non-humanoid models).

Creates a ValveBiped-compatible skeleton for any mesh, allowing it to be
used as a GMod playermodel even without humanoid bone structure.

Three rigging strategies:
  RIGID     — All vertices → Pelvis. Model moves as a block.
  SEMI_AUTO — Height-based weight distribution. Rough deformation.
  MANUAL    — Empty skeleton created, user paints weights.
"""

import bpy
from bpy.types import Operator
from mathutils import Vector

from ..data.bone_mapping import (
    VALVEBIPED_HIERARCHY,
    SMD_BONES,
    QC_ONLY_BONES,
)


# ---------------------------------------------------------------------------
# Bone positions as fractions of mesh bounding box
# (height_pct, forward_pct, side_pct)
#   height_pct: 0=bottom, 1=top of mesh
#   forward_pct: Y offset as fraction of height (negative = forward)
#   side_pct: X offset as fraction of width (negative = right)
# ---------------------------------------------------------------------------
_BONE_PCT: dict[str, tuple[float, float, float]] = {
    # Spine chain
    "ValveBiped.Bip01_Pelvis":       (0.53, 0.00, 0.00),
    "ValveBiped.Bip01_Spine":        (0.57, -0.01, 0.00),
    "ValveBiped.Bip01_Spine1":       (0.62, -0.015, 0.00),
    "ValveBiped.Bip01_Spine2":       (0.67, -0.015, 0.00),
    "ValveBiped.Bip01_Spine4":       (0.78, -0.015, 0.00),
    "ValveBiped.Bip01_Neck1":        (0.83, -0.01, 0.00),
    "ValveBiped.Bip01_Head1":        (0.90, -0.005, 0.00),
    # Right arm
    "ValveBiped.Bip01_R_Clavicle":   (0.79, -0.015, -0.06),
    "ValveBiped.Bip01_R_UpperArm":   (0.79, -0.015, -0.15),
    "ValveBiped.Bip01_R_Forearm":    (0.79, -0.015, -0.30),
    "ValveBiped.Bip01_R_Hand":       (0.79, -0.015, -0.43),
    # Left arm
    "ValveBiped.Bip01_L_Clavicle":   (0.79, -0.015, 0.06),
    "ValveBiped.Bip01_L_UpperArm":   (0.79, -0.015, 0.15),
    "ValveBiped.Bip01_L_Forearm":    (0.79, -0.015, 0.30),
    "ValveBiped.Bip01_L_Hand":       (0.79, -0.015, 0.43),
    # Right leg
    "ValveBiped.Bip01_R_Thigh":      (0.50, 0.00, -0.06),
    "ValveBiped.Bip01_R_Calf":       (0.27, 0.00, -0.06),
    "ValveBiped.Bip01_R_Foot":       (0.04, -0.04, -0.06),
    "ValveBiped.Bip01_R_Toe0":       (0.01, -0.10, -0.06),
    # Left leg
    "ValveBiped.Bip01_L_Thigh":      (0.50, 0.00, 0.06),
    "ValveBiped.Bip01_L_Calf":       (0.27, 0.00, 0.06),
    "ValveBiped.Bip01_L_Foot":       (0.04, -0.04, 0.06),
    "ValveBiped.Bip01_L_Toe0":       (0.01, -0.10, 0.06),
}

# Bones that get vertex weights (core skeleton, no fingers/helpers)
_WEIGHT_BONES: list[str] = [
    name for name in _BONE_PCT
    if name not in QC_ONLY_BONES
]

# Height-based weight zones for SEMI_AUTO mode
# (min_height_pct, max_height_pct, bone_name)
# Zones overlap for smooth blending
_HEIGHT_ZONES: list[tuple[float, float, str]] = [
    # Feet
    (0.00, 0.08, "ValveBiped.Bip01_R_Toe0"),
    (0.00, 0.08, "ValveBiped.Bip01_L_Toe0"),
    (0.04, 0.15, "ValveBiped.Bip01_R_Foot"),
    (0.04, 0.15, "ValveBiped.Bip01_L_Foot"),
    # Lower legs
    (0.10, 0.35, "ValveBiped.Bip01_R_Calf"),
    (0.10, 0.35, "ValveBiped.Bip01_L_Calf"),
    # Upper legs
    (0.30, 0.55, "ValveBiped.Bip01_R_Thigh"),
    (0.30, 0.55, "ValveBiped.Bip01_L_Thigh"),
    # Pelvis / spine
    (0.48, 0.60, "ValveBiped.Bip01_Pelvis"),
    (0.55, 0.65, "ValveBiped.Bip01_Spine"),
    (0.60, 0.70, "ValveBiped.Bip01_Spine1"),
    (0.65, 0.75, "ValveBiped.Bip01_Spine2"),
    (0.72, 0.83, "ValveBiped.Bip01_Spine4"),
    # Neck / head
    (0.80, 0.90, "ValveBiped.Bip01_Neck1"),
    (0.86, 1.00, "ValveBiped.Bip01_Head1"),
]


def _compute_mesh_bounds(mesh_objects):
    """Compute combined world-space bounding box of all mesh objects."""
    import sys
    bb_min = Vector((sys.float_info.max,) * 3)
    bb_max = Vector((-sys.float_info.max,) * 3)

    for obj in mesh_objects:
        for corner in obj.bound_box:
            world_co = obj.matrix_world @ Vector(corner)
            for i in range(3):
                if world_co[i] < bb_min[i]:
                    bb_min[i] = world_co[i]
                if world_co[i] > bb_max[i]:
                    bb_max[i] = world_co[i]

    return bb_min, bb_max


def _bone_world_pos(name, bb_min, bb_max):
    """Compute world position for a bone based on bounding box fractions."""
    height = bb_max.z - bb_min.z
    width = max(bb_max.x - bb_min.x, height * 0.01)  # Avoid zero width
    center_x = (bb_min.x + bb_max.x) / 2
    center_y = (bb_min.y + bb_max.y) / 2

    h_pct, fwd_pct, side_pct = _BONE_PCT.get(name, (0.53, 0.0, 0.0))

    return Vector((
        center_x + side_pct * width,
        center_y + fwd_pct * height,
        bb_min.z + h_pct * height,
    ))


class VRM2GMOD_OT_AutoRig(Operator):
    """超アバウトモード: 非ヒューマノイドメッシュにValveBiped骨格を自動生成"""
    bl_idname = "vrm2gmod_legacy.auto_rig"
    bl_label = "超アバウト リグ生成"
    bl_description = (
        "メッシュにValveBiped骨格を自動生成し、"
        "GMod上で動作するプレイヤーモデルにする"
    )
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        # Needs at least one mesh object
        return any(obj.type == 'MESH' for obj in context.scene.objects)

    def execute(self, context):
        props = context.scene.vrm2gmod
        rig_mode = getattr(props, 'abauto_rig_mode', 'RIGID')

        # Ensure object mode
        if context.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')

        # Collect mesh objects
        mesh_objects = [obj for obj in context.scene.objects
                        if obj.type == 'MESH']

        # If meshes already parented to an armature, remove that armature
        # (we'll create a fresh one)
        existing_armature = None
        for obj in mesh_objects:
            if obj.parent and obj.parent.type == 'ARMATURE':
                existing_armature = obj.parent
                break

        if not mesh_objects:
            self.report({'ERROR'}, "メッシュオブジェクトが見つかりません")
            return {'CANCELLED'}

        # Compute bounding box
        bb_min, bb_max = _compute_mesh_bounds(mesh_objects)
        height = bb_max.z - bb_min.z

        if height < 0.001:
            self.report({'ERROR'}, "メッシュの高さが0です")
            return {'CANCELLED'}

        self.report({'INFO'},
                    f"メッシュBBox: {height:.2f}m 高さ, "
                    f"幅 {bb_max.x - bb_min.x:.2f}m")

        # Create ValveBiped armature
        armature = self._create_armature(context, bb_min, bb_max)

        # Parent meshes to armature
        for obj in mesh_objects:
            obj.parent = armature
            obj.parent_type = 'OBJECT'

        # Apply weights
        if rig_mode == 'RIGID':
            count = self._apply_rigid_weights(mesh_objects)
            self.report({'INFO'},
                        f"リジッドモード: 全{count}頂点 → Pelvis")
        elif rig_mode == 'SEMI_AUTO':
            count = self._apply_height_weights(mesh_objects, bb_min, bb_max)
            self.report({'INFO'},
                        f"セミオートリグ: {count}頂点を高さベースで分配")
        else:  # MANUAL
            self._create_empty_vertex_groups(mesh_objects)
            self.report({'INFO'},
                        "手動モード: 空の頂点グループを作成しました。"
                        "ウェイトペイントで割り当ててください")

        # Remove old armature if it was replaced
        if existing_armature and existing_armature != armature:
            bpy.data.objects.remove(existing_armature, do_unlink=True)

        # Select the armature
        bpy.ops.object.select_all(action='DESELECT')
        armature.select_set(True)
        context.view_layer.objects.active = armature

        return {'FINISHED'}

    def _create_armature(self, context, bb_min, bb_max):
        """Create a ValveBiped armature scaled to the mesh bounding box."""
        armature_data = bpy.data.armatures.new("ValveBiped_AutoRig")
        armature_obj = bpy.data.objects.new("Armature", armature_data)
        context.collection.objects.link(armature_obj)
        context.view_layer.objects.active = armature_obj
        armature_obj.select_set(True)

        height = bb_max.z - bb_min.z
        bone_len = max(height * 0.03, 0.01)  # Minimum bone length

        bpy.ops.object.mode_set(mode='EDIT')

        created_bones = {}

        # Create bones for all SMD_BONES (the ones with vertex weights)
        # plus Spine4 which is critical for HL2 animations
        bones_to_create = set()
        for name in SMD_BONES:
            bones_to_create.add(name)
        # Also add Spine4 which is critical
        bones_to_create.add("ValveBiped.Bip01_Spine4")

        for bone_name in bones_to_create:
            eb = armature_data.edit_bones.new(bone_name)
            pos = _bone_world_pos(bone_name, bb_min, bb_max)
            eb.head = pos
            # Tail points upward (or along parent direction)
            eb.tail = pos + Vector((0, 0, bone_len))
            created_bones[bone_name] = eb

        # Set up parent relationships
        for bone_name, eb in created_bones.items():
            parent_name = VALVEBIPED_HIERARCHY.get(bone_name, "")
            if parent_name and parent_name in created_bones:
                eb.parent = created_bones[parent_name]

        # Adjust tails to point toward child bones for cleaner display
        for bone_name, eb in created_bones.items():
            children = [c for c in created_bones.values() if c.parent == eb]
            if children:
                # Point tail toward first child
                eb.tail = children[0].head
                # Ensure non-zero length
                if (eb.tail - eb.head).length < 0.001:
                    eb.tail = eb.head + Vector((0, 0, bone_len))

        bpy.ops.object.mode_set(mode='OBJECT')
        return armature_obj

    def _apply_rigid_weights(self, mesh_objects):
        """Assign all vertices to Pelvis with weight 1.0."""
        total = 0
        pelvis = "ValveBiped.Bip01_Pelvis"

        for obj in mesh_objects:
            # Remove all existing vertex groups
            obj.vertex_groups.clear()
            # Create pelvis group
            vg = obj.vertex_groups.new(name=pelvis)
            indices = list(range(len(obj.data.vertices)))
            vg.add(indices, 1.0, 'REPLACE')
            total += len(indices)

        return total

    def _apply_height_weights(self, mesh_objects, bb_min, bb_max):
        """Assign weights based on vertex height (Z position)."""
        height = bb_max.z - bb_min.z
        center_x = (bb_min.x + bb_max.x) / 2
        total = 0

        for obj in mesh_objects:
            obj.vertex_groups.clear()

            # Create vertex groups for all weight bones
            vg_map = {}
            for bone_name in _WEIGHT_BONES:
                vg_map[bone_name] = obj.vertex_groups.new(name=bone_name)

            # Also create groups for finger bones (weighted to hand)
            for bone_name in SMD_BONES:
                if bone_name not in vg_map:
                    vg_map[bone_name] = obj.vertex_groups.new(name=bone_name)

            for vert in obj.data.vertices:
                world_co = obj.matrix_world @ vert.co
                h_pct = (world_co.z - bb_min.z) / height if height > 0 else 0.5
                h_pct = max(0.0, min(1.0, h_pct))

                # Determine left/right: positive X = left
                is_right = (world_co.x < center_x)

                weights = {}

                for zone_min, zone_max, bone_name in _HEIGHT_ZONES:
                    if h_pct < zone_min or h_pct > zone_max:
                        continue

                    # Check left/right for paired bones
                    if "_R_" in bone_name and not is_right:
                        continue
                    if "_L_" in bone_name and is_right:
                        continue

                    # Smooth weight within zone
                    zone_center = (zone_min + zone_max) / 2
                    zone_half = (zone_max - zone_min) / 2
                    dist = abs(h_pct - zone_center) / zone_half
                    w = max(0.0, 1.0 - dist)
                    weights[bone_name] = weights.get(bone_name, 0) + w

                # Normalize weights
                total_w = sum(weights.values())
                if total_w > 0:
                    for bone_name, w in weights.items():
                        if bone_name in vg_map:
                            vg_map[bone_name].add(
                                [vert.index], w / total_w, 'ADD')
                else:
                    # Fallback: assign to Pelvis
                    vg_map["ValveBiped.Bip01_Pelvis"].add(
                        [vert.index], 1.0, 'ADD')

                total += 1

        return total

    def _create_empty_vertex_groups(self, mesh_objects):
        """Create empty vertex groups for manual weight painting."""
        for obj in mesh_objects:
            obj.vertex_groups.clear()
            for bone_name in _WEIGHT_BONES:
                obj.vertex_groups.new(name=bone_name)


classes = (VRM2GMOD_OT_AutoRig,)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)

"""Torso model generation for zombie NPC dismemberment.

Duplicates a mesh, removes lower-body vertices (below Spine2),
and exports a separate SMD + QC for the torso variant.
"""

import os

import bpy
import bmesh

from .smd_export import write_reference_smd

# Bones whose vertex groups define the "upper body".
# Vertices weighted to these bones (or their children) are kept.
UPPER_BODY_ROOTS = {
    "ValveBiped.Bip01_Spine1",
    "ValveBiped.Bip01_Spine2",
    "ValveBiped.Bip01_Spine4",
    "ValveBiped.Bip01_Neck1",
    "ValveBiped.Bip01_Head1",
    "ValveBiped.Bip01_L_Clavicle",
    "ValveBiped.Bip01_L_UpperArm",
    "ValveBiped.Bip01_L_Forearm",
    "ValveBiped.Bip01_L_Hand",
    "ValveBiped.Bip01_R_Clavicle",
    "ValveBiped.Bip01_R_UpperArm",
    "ValveBiped.Bip01_R_Forearm",
    "ValveBiped.Bip01_R_Hand",
}


def _collect_upper_bones(armature):
    """Return the set of all bone names that belong to the upper body."""
    upper = set()
    for bone in armature.data.bones:
        if bone.name in UPPER_BODY_ROOTS:
            upper.add(bone.name)
        else:
            # Walk up the parent chain to see if this bone descends from
            # an upper body root.
            parent = bone.parent
            while parent:
                if parent.name in UPPER_BODY_ROOTS or parent.name in upper:
                    upper.add(bone.name)
                    break
                parent = parent.parent
    return upper


def _is_vertex_upper(mesh_obj, vertex, upper_bone_names, threshold=0.1):
    """Return True if a vertex is predominantly weighted to upper body bones."""
    upper_weight = 0.0
    total_weight = 0.0
    for g in vertex.groups:
        if g.group < len(mesh_obj.vertex_groups):
            vg = mesh_obj.vertex_groups[g.group]
            total_weight += g.weight
            if vg.name in upper_bone_names:
                upper_weight += g.weight
    if total_weight < 0.001:
        return False
    return (upper_weight / total_weight) >= threshold


def generate_torso_model(
    armature,
    mesh_obj,
    model_name: str,
    compile_dir: str,
    model_dir: str = "zombie",
    naming_mode: str = "SEQUENTIAL",
) -> str | None:
    """Generate a torso-only variant of the model.

    Parameters
    ----------
    armature : bpy.types.Object
        The armature.
    mesh_obj : bpy.types.Object
        The mesh object (child of armature).
    model_name : str
        Sanitized model name.
    compile_dir : str
        Path to the compile/ output directory.
    model_dir : str
        Model subdirectory (e.g. "zombie").
    naming_mode : str
        Material naming mode.

    Returns
    -------
    str or None
        Path to the generated torso SMD, or None on failure.
    """
    upper_bones = _collect_upper_bones(armature)
    if not upper_bones:
        return None

    # Duplicate the mesh
    torso_obj = mesh_obj.copy()
    torso_obj.data = mesh_obj.data.copy()
    torso_obj.name = f"{mesh_obj.name}_torso"
    bpy.context.collection.objects.link(torso_obj)

    try:
        # Switch to edit mode to delete lower body vertices
        bpy.context.view_layer.objects.active = torso_obj
        bpy.ops.object.select_all(action='DESELECT')
        torso_obj.select_set(True)

        bm = bmesh.new()
        bm.from_mesh(torso_obj.data)

        # Build set of vertex indices to remove (lower body)
        deform_layer = bm.verts.layers.deform.active
        verts_to_remove = []

        for v in bm.verts:
            if not _is_vertex_upper(torso_obj, torso_obj.data.vertices[v.index],
                                     upper_bones):
                verts_to_remove.append(v)

        if not verts_to_remove:
            bm.free()
            return None

        bmesh.ops.delete(bm, geom=verts_to_remove, context='VERTS')
        bm.to_mesh(torso_obj.data)
        bm.free()

        # Export torso SMD
        torso_name = f"{model_name}_torso"
        smd_path = os.path.join(compile_dir, f"{torso_name}.smd")
        ok = write_reference_smd(
            smd_path, armature, torso_obj,
            model_name=torso_name, naming_mode=naming_mode)

        if not ok:
            return None

        # Generate torso QC
        qc_path = os.path.join(compile_dir, f"{torso_name}.qc")
        _write_torso_qc(qc_path, torso_name, model_name, model_dir)

        return smd_path

    finally:
        # Clean up the temporary mesh
        bpy.data.objects.remove(torso_obj, do_unlink=True)


def _write_torso_qc(
    qc_path: str,
    torso_name: str,
    base_model_name: str,
    model_dir: str,
):
    """Write a minimal QC file for the torso model."""
    lines = [
        '// Auto-generated torso model by VRM2GmodPlayermodel',
        f'// Torso variant of: {base_model_name}',
        '',
        f'$modelname "{model_dir}/{base_model_name}/{torso_name}.mdl"',
        f'$cdmaterials "models/{model_dir}/{base_model_name}/"',
        '$surfaceprop "flesh"',
        '',
        f'$body studio "{torso_name}.smd"',
        '',
        f'$sequence idle "{torso_name}" fps 30',
        '',
        '// Zombie animations',
        '$includemodel "zombie\\zmanims.mdl"',
        '',
    ]

    with open(qc_path, 'w', encoding='ascii', errors='replace') as f:
        f.write('\n'.join(lines))

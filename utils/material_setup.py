"""Material setup utilities for pre-conversion preparation.

Handles disabling VRM MToon, VRC, and MMD-specific shader nodes
so that Source Engine export can access standard Principled BSDF textures.
"""

import bpy


def disable_vrm_mtoon_materials() -> list[str]:
    """Disable VRM MToon materials, converting them to Principled BSDF.

    The VRM addon's MToon shader wraps textures in a group node that
    our SMD exporter can't reliably access.  Disabling MToon converts
    the material back to a standard Principled BSDF with the base
    texture directly connected.

    Returns
    -------
    list[str]
        Names of materials that were converted.
    """
    converted = []

    for mat in bpy.data.materials:
        if not mat.use_nodes or not mat.node_tree:
            continue

        # --- Method 1: VRM addon extension property ---
        # This is the cleanest way — uses the VRM addon's own conversion.
        if _try_disable_via_extension(mat):
            converted.append(mat.name)
            continue

        # --- Method 2: Fallback — detect MToon group nodes directly ---
        # Works even without the vrm_addon_extension property.
        if _try_disable_via_nodes(mat):
            converted.append(mat.name)
            continue

    return converted


def _try_disable_via_extension(mat) -> bool:
    """Disable MToon via the VRM addon's extension property.

    Returns True if a conversion was performed.
    """
    try:
        ext = getattr(mat, 'vrm_addon_extension', None)
        if ext is None:
            return False

        mtoon1 = getattr(ext, 'mtoon1', None)
        if mtoon1 is None:
            return False

        # Check if MToon is actually enabled
        enabled = getattr(mtoon1, 'enabled', False)
        if not enabled:
            return False

        # Disable it — this triggers the VRM addon's conversion
        # from MToon to Principled BSDF internally.
        mtoon1.enabled = False
        return True

    except Exception:
        return False


def _try_disable_via_nodes(mat) -> bool:
    """Detect and replace MToon/lilToon/MMD group nodes.

    Fallback method when VRM extension property isn't available.
    Tries to call the VRM operator directly, or manually extracts
    textures from group nodes.

    Returns True if a conversion was performed.
    """
    mtoon_group = None
    for node in mat.node_tree.nodes:
        if node.type != 'GROUP' or not node.node_tree:
            continue
        tree_name = node.node_tree.name.lower()
        if any(kw in tree_name for kw in
               ('mtoon', 'liltoon', 'mmd', 'unitoon', 'unigltf')):
            mtoon_group = node
            break

    if mtoon_group is None:
        return False

    # Try the VRM operator if available
    try:
        bpy.ops.vrm.convert_mtoon1_to_bsdf_principled(
            material_name=mat.name)
        return True
    except Exception:
        pass

    # Manual fallback: extract base texture from group node and
    # create a minimal Principled BSDF setup.
    base_image = _extract_image_from_group(mtoon_group)
    if base_image is None:
        return False

    _replace_with_principled(mat, base_image)
    return True


def _extract_image_from_group(group_node) -> 'bpy.types.Image | None':
    """Extract the base color texture image from a shader group node."""
    for inner in group_node.node_tree.nodes:
        if inner.type != 'TEX_IMAGE' or not inner.image:
            continue
        label = (inner.label or inner.name).lower()
        if any(kw in label for kw in ('base', 'main', 'lit', 'color', 'tex')):
            return inner.image

    # If no labeled match, just take the first image texture
    for inner in group_node.node_tree.nodes:
        if inner.type == 'TEX_IMAGE' and inner.image:
            return inner.image

    return None


def _replace_with_principled(mat, image):
    """Replace the material's node tree with a simple Principled BSDF + texture."""
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links

    # Clear existing nodes
    nodes.clear()

    # Create output
    output_node = nodes.new('ShaderNodeOutputMaterial')
    output_node.location = (300, 0)

    # Create Principled BSDF
    bsdf = nodes.new('ShaderNodeBsdfPrincipled')
    bsdf.location = (0, 0)
    links.new(bsdf.outputs['BSDF'], output_node.inputs['Surface'])

    # Create texture node
    tex_node = nodes.new('ShaderNodeTexImage')
    tex_node.location = (-300, 0)
    tex_node.image = image
    links.new(tex_node.outputs['Color'], bsdf.inputs['Base Color'])
    links.new(tex_node.outputs['Alpha'], bsdf.inputs['Alpha'])


def detect_special_materials() -> dict[str, list[str]]:
    """Detect materials using VRM/VRC/MMD-specific shaders.

    Returns
    -------
    dict[str, list[str]]
        Keys are shader types ('mtoon', 'liltoon', 'mmd', 'other_group'),
        values are lists of material names using that shader.
    """
    result = {
        'mtoon': [],
        'liltoon': [],
        'mmd': [],
        'other_group': [],
    }

    for mat in bpy.data.materials:
        if not mat.use_nodes or not mat.node_tree:
            continue

        # Check VRM extension first
        ext = getattr(mat, 'vrm_addon_extension', None)
        if ext:
            mtoon1 = getattr(ext, 'mtoon1', None)
            if mtoon1 and getattr(mtoon1, 'enabled', False):
                result['mtoon'].append(mat.name)
                continue

        # Check group nodes
        for node in mat.node_tree.nodes:
            if node.type != 'GROUP' or not node.node_tree:
                continue
            tree_name = node.node_tree.name.lower()
            if 'mtoon' in tree_name:
                result['mtoon'].append(mat.name)
            elif 'liltoon' in tree_name:
                result['liltoon'].append(mat.name)
            elif 'mmd' in tree_name:
                result['mmd'].append(mat.name)
            elif any(kw in tree_name for kw in
                     ('unitoon', 'unigltf', 'vrc', 'vrchat')):
                result['other_group'].append(mat.name)
            break  # Only check first group node per material

    return result

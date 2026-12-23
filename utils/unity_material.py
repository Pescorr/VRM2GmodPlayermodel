"""Connect Unity .mat main textures to the Blender materials of an imported FBX.

FBX files exported for VRChat often reference only some textures (Thalion:
6 of 13 materials); the real binding lives in the package's .mat files.
"""

import json
import os

import bpy

_PNG_EXTS = (".png", ".jpg", ".jpeg", ".tga", ".psd")


def _principled(mat):
    if not mat.use_nodes:
        mat.use_nodes = True
    nodes = mat.node_tree.nodes
    for node in nodes:
        if node.type == 'BSDF_PRINCIPLED':
            return node
    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    out = next((n for n in nodes if n.type == 'OUTPUT_MATERIAL'), None)
    if out is None:
        out = nodes.new("ShaderNodeOutputMaterial")
    mat.node_tree.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return bsdf


def _linked_image(bsdf):
    sock = bsdf.inputs["Base Color"]
    if not sock.is_linked:
        return None
    node = sock.links[0].from_node
    return node.image if node.type == 'TEX_IMAGE' else False


def _is_missing(img) -> bool:
    if img.packed_file is not None:
        return False
    return not os.path.isfile(bpy.path.abspath(img.filepath))


def material_has_image(mat) -> bool:
    """Base Color is driven by an image that is packed or exists on disk."""
    if mat is None or not mat.use_nodes:
        return False
    bsdf = next((n for n in mat.node_tree.nodes if n.type == 'BSDF_PRINCIPLED'), None)
    img = _linked_image(bsdf) if bsdf else None
    return bool(img) and not _is_missing(img)


def _find_fallback(png_name: str, fallback_dirs) -> str | None:
    base = os.path.basename(png_name).lower()
    for d in fallback_dirs:
        if not d or not os.path.isdir(d):
            continue
        for entry in os.listdir(d):
            if entry.lower() == base:
                return os.path.join(d, entry)
    return None


def apply_unity_textures(materials, hints: dict, tex_files: dict,
                         fallback_dirs=()) -> tuple[list[str], list[str]]:
    """Link Base Color textures. Returns (linked descriptions, warnings).

    Never overwrites a texture that is already connected; a mismatch with
    the package's texture is only reported.
    """
    linked, warnings = [], []
    table = hints.get("materials", {})
    for mat in materials:
        if mat is None:
            continue
        info = table.get(mat.name)
        if info is None:
            warnings.append(f"マテリアル '{mat.name}' はパッケージ側に対応なし")
            continue
        png = info.get("png") or ""
        path = tex_files.get(info.get("tex_guid") or "")
        if not path or not os.path.isfile(path):
            path = _find_fallback(png, fallback_dirs) if png else None
        if not path:
            warnings.append(f"'{mat.name}' → {info.get('mat')} の画像が見つかりません "
                            f"({png or '_MainTex未設定'})")
            continue
        bsdf = _principled(mat)
        current = _linked_image(bsdf)
        if current and _is_missing(current):
            # FBX referenced a file next to the original FBX (e.g. "acc.png")
            # that does not exist where the FBX was extracted → repoint it.
            old = current.filepath
            current.filepath = path
            current.reload()
            linked.append(f"{mat.name} → {info.get('mat')} → {os.path.basename(png) or os.path.basename(path)}"
                          f" (FBX参照切れ {os.path.basename(old)} を差し替え)")
            continue
        if current:
            cur_name = os.path.basename(bpy.path.abspath(current.filepath)).lower()
            want = os.path.basename(png).lower()
            if want and cur_name not in (want, os.path.basename(path).lower()):
                warnings.append(f"'{mat.name}' は既に {current.name} が接続済み "
                                f"(パッケージ側は {os.path.basename(png)}) — 変更せず")
            continue
        if current is False:
            warnings.append(f"'{mat.name}' のBase Colorは画像以外のノードに接続済み — 変更せず")
            continue
        img = bpy.data.images.load(path, check_existing=True)
        # Keep the human-readable name; file on disk stays GUID-named ASCII.
        want_name = os.path.basename(png)
        if want_name and want_name not in bpy.data.images:
            img.name = want_name
        tex = mat.node_tree.nodes.new("ShaderNodeTexImage")
        tex.image = img
        tex.location = (bsdf.location.x - 320, bsdf.location.y)
        mat.node_tree.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
        linked.append(f"{mat.name} → {info.get('mat')} → {os.path.basename(png) or os.path.basename(path)}")
    return linked, warnings


def apply_unity_textures_from_scene(context) -> tuple[list[str], list[str]]:
    """Re-run the linking using hints saved on the scene (ConvertFull Step 0.5)."""
    try:
        hints = json.loads(context.scene.get("vrm2gmod_unity", "{}"))
    except ValueError:
        return [], ["Unityヒントを読み込めません"]
    mats = {m for o in context.scene.objects if o.type == 'MESH'
            for m in o.data.materials if m}
    linked, warnings = apply_unity_textures(sorted(mats, key=lambda m: m.name), hints,
                                            hints.get("tex_files", {}),
                                            hints.get("fallback_dirs", []))
    # Same rule as the import: no "対応なし" for materials whose own image loads
    by_name = {m.name: m for m in mats}
    warnings = [w for w in dict.fromkeys(warnings)
                if not (w.startswith("マテリアル '") and
                        material_has_image(by_name.get(w.split("'")[1])))]
    return linked, warnings

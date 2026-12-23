"""Collect conversion hints from a .unitypackage (no bpy dependency).

The hints replace what a VRM file would normally provide:

- ``materials``: FBX material name → .mat → main texture (PNG inside the package)
- ``human``: humanoid bone map (Unity Avatar) from the FBX .meta
- ``visemes`` / ``eyelid_indices``: VRC Avatar Descriptor lip-sync and blink
- ``anim_shapes``: blendshapes the FX animations actually drive (= expressions
  the author cares about; used to prioritise flexes under the 96 limit)
- ``toggles``: GameObjects switched on/off by animations (gimmicks or outfit
  toggles — logged for review, never deleted automatically)
"""

import os

from . import unity_yaml as uy


def _fbx_score(pkg, guid: str) -> tuple:
    meta = pkg.meta(guid)
    settings = uy.parse_import_settings(meta)
    humanoid = settings.get("animationType") == "3"
    name = os.path.basename(pkg.pathname(guid)).lower()
    quest_like = name.startswith(("q_", "quest")) or "quest" in name
    return (humanoid, not quest_like, pkg.entries[guid]["size"])


def choose_fbx(pkg, fbx_path: str = "") -> tuple[str | None, list[str]]:
    """Pick the package FBX to use. Returns (guid, candidate pathnames)."""
    fbx_guids = pkg.find_by_ext(".fbx")
    candidates = [pkg.pathname(g) for g in fbx_guids]
    if not fbx_guids:
        return None, candidates
    if fbx_path:
        base = os.path.basename(fbx_path).lower()
        named = [g for g in fbx_guids
                 if os.path.basename(pkg.pathname(g)).lower() == base]
        if named:
            return named[0], candidates
    return max(fbx_guids, key=lambda g: _fbx_score(pkg, g)), candidates


def _choose_prefab(pkg, fbx_guid: str, prefab_texts: dict[str, str]) -> str | None:
    """Prefab that instantiates the FBX and carries a VRC Avatar Descriptor."""
    scored = []
    for guid, text in prefab_texts.items():
        if fbx_guid not in text:
            continue
        has_descriptor = "VisemeBlendShapes:" in text
        name = os.path.basename(pkg.pathname(guid))
        scored.append((not has_descriptor, len(name), name, guid))
    if not scored:
        return None
    scored.sort()
    return scored[0][3]


def collect_hints(pkg, fbx_path: str = "") -> dict:
    """Build the hint dict stored as ``scene['vrm2gmod_unity']`` (JSON-safe)."""
    log: list[str] = []
    warnings: list[str] = []
    fbx_guid, fbx_candidates = choose_fbx(pkg, fbx_path)
    hints = {
        "package": pkg.path,
        "package_summary": pkg.summary(),
        "fbx_guid": fbx_guid,
        "fbx_pathname": pkg.pathname(fbx_guid) if fbx_guid else "",
        "fbx_candidates": fbx_candidates,
        "import_settings": {},
        "materials": {},
        "human": [],
        "prefab": "",
        "visemes": {},
        "eyelid_indices": [],
        "anim_shapes": [],
        "toggles": [],
        "log": log,
        "warnings": warnings,
    }
    if not fbx_guid:
        warnings.append("パッケージ内にFBXがありません")
        return hints

    meta = pkg.meta(fbx_guid)
    hints["import_settings"] = uy.parse_import_settings(meta)
    hints["human"] = uy.parse_human(meta)
    log.append(f"FBX: {hints['fbx_pathname']} (候補{len(fbx_candidates)}個, "
               f"設定 {hints['import_settings']})")
    log.append(f"Humanoid: {len(hints['human'])}ボーン")

    # --- read all text assets we may need in one pass
    mat_guids = pkg.find_by_ext(".mat")
    anim_guids = pkg.find_by_ext(".anim")
    prefab_guids = pkg.find_by_ext(".prefab")
    texts = pkg.read_texts(mat_guids + anim_guids + prefab_guids)

    # --- materials: externalObjects first, then .mat name == FBX material name
    mat_by_name = {}
    for g in mat_guids:
        name = uy.parse_mat_name(texts[g]) or os.path.splitext(
            os.path.basename(pkg.pathname(g)))[0]
        mat_by_name.setdefault(name, g)

    def resolve_mat(mat_guid: str) -> dict:
        tex_guid = uy.parse_mat_texture(texts.get(mat_guid, ""))
        return {
            "mat": os.path.basename(pkg.pathname(mat_guid)),
            "mat_guid": mat_guid,
            "tex_guid": tex_guid,
            "png": pkg.pathname(tex_guid) if tex_guid else "",
        }

    external = uy.parse_external_objects(meta)
    for fbx_mat, mat_guid in external.items():
        if mat_guid in pkg.entries:
            hints["materials"][fbx_mat] = dict(resolve_mat(mat_guid),
                                               source="externalObjects")
    for name, mat_guid in mat_by_name.items():
        if name not in hints["materials"]:
            hints["materials"][name] = dict(resolve_mat(mat_guid),
                                            source="mat-name")
    log.append(f"マテリアル対応: externalObjects {len(external)}件 / "
               f".mat {len(mat_guids)}個 → 解決 {len(hints['materials'])}件")

    # --- prefab / VRC descriptor
    prefab_guid = _choose_prefab(pkg, fbx_guid,
                                 {g: texts[g] for g in prefab_guids})
    if prefab_guid:
        hints["prefab"] = pkg.pathname(prefab_guid)
        desc = uy.parse_vrc_descriptor(texts[prefab_guid])
        for slot, shape in zip(uy.VRC_VISEME_SLOTS, desc["visemes"]):
            flex = uy.VRC_VISEME_TO_FLEX.get(slot)
            if flex and shape:
                hints["visemes"][flex] = shape
        hints["eyelid_indices"] = [i for i in desc["eyelids"] if i >= 0]
        log.append(f"Prefab: {hints['prefab']} viseme={hints['visemes']} "
                   f"eyelid={hints['eyelid_indices']}")
        # Renderer materials overridden on the prefab (m_Materials) are not
        # resolvable without Unity's FBX fileID hashing; recorded as a limitation.
    else:
        warnings.append("VRC Avatar Descriptor付きのprefabが見つかりません")

    # --- animations
    shapes, toggles = [], []
    for g in anim_guids:
        for _path, shape in uy.parse_anim_blendshapes(texts[g]):
            if shape not in shapes:
                shapes.append(shape)
        for path in uy.parse_anim_toggles(texts[g]):
            if path not in toggles:
                toggles.append(path)
    hints["anim_shapes"] = shapes
    hints["toggles"] = toggles
    log.append(f"アニメ参照の表情: {len(shapes)}個 / ON-OFF切替オブジェクト: {len(toggles)}個")
    return hints


def extract_package_textures(pkg, hints: dict, dest_dir: str) -> dict[str, str]:
    """Write every referenced main texture to dest_dir. Returns tex_guid → file."""
    guids = sorted({m["tex_guid"] for m in hints["materials"].values()
                    if m.get("tex_guid")})
    return pkg.extract_assets(guids, dest_dir)

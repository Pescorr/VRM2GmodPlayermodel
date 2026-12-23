"""Line-based extractors for the few Unity YAML fields this addon needs.

Unity YAML uses tagged multi-documents (``--- !u!21 &2100000``) that generic
YAML parsers reject, so each helper here scans lines for one known structure.
No bpy dependency: everything can be unit-tested with plain Python.
"""

import json
import re

_GUID_RE = re.compile(r"guid:\s*([0-9a-f]{32})")
_FILEID_RE = re.compile(r"fileID:\s*(-?\d+)")


def decode_scalar(value: str) -> str:
    """Decode a YAML scalar as Unity writes it.

    Double-quoted values carry ``\\uXXXX`` escapes (Japanese names), which
    ``json.loads`` decodes exactly. Single-quoted values double their quotes.
    """
    value = value.strip()
    if value.startswith('"') and value.endswith('"') and len(value) >= 2:
        try:
            return json.loads(value)
        except ValueError:
            return value[1:-1]
    if value.startswith("'") and value.endswith("'") and len(value) >= 2:
        return value[1:-1].replace("''", "'")
    return value


def _value_after(line: str, key: str) -> str:
    idx = line.find(key)
    return decode_scalar(line[idx + len(key):]) if idx >= 0 else ""


def parse_external_objects(meta: str) -> dict[str, str]:
    """FBX .meta ``externalObjects`` → {FBX material name: .mat GUID}."""
    result = {}
    lines = meta.splitlines()
    in_block = False
    is_material = False
    name = None
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("externalObjects:"):
            in_block = True
            continue
        if not in_block:
            continue
        # Block ends at the next key with the same (2-space) indent.
        if line.startswith("  ") and not line.startswith("   ") and not stripped.startswith("-"):
            break
        if stripped.startswith("- first:"):
            is_material, name = False, None
        elif stripped.startswith("type:"):
            is_material = "Material" in stripped
        elif stripped.startswith("name:"):
            name = _value_after(line, "name:")
        elif stripped.startswith("second:") and is_material and name is not None:
            m = _GUID_RE.search(stripped)
            if m:
                result[name] = m.group(1)
    return result


def parse_import_settings(meta: str) -> dict[str, str]:
    """A handful of ModelImporter scalars worth logging/deciding on."""
    keys = ("animationType", "materialSearch", "materialLocation",
            "materialName", "globalScale", "avatarSetup")
    out = {}
    for line in meta.splitlines():
        stripped = line.strip()
        for key in keys:
            if stripped.startswith(key + ":") and key not in out:
                out[key] = stripped.split(":", 1)[1].strip()
    return out


def parse_human(meta: str) -> list[tuple[str, str]]:
    """FBX .meta ``humanDescription.human`` → [(boneName, humanName)]."""
    pairs = []
    lines = meta.splitlines()
    in_human = False
    bone = None
    for line in lines:
        stripped = line.strip()
        if stripped == "human:" or stripped.startswith("human:") and stripped.endswith(":"):
            in_human = True
            continue
        if not in_human:
            continue
        if stripped.startswith("skeleton:"):
            break
        if stripped.startswith("- boneName:"):
            bone = _value_after(line, "boneName:")
        elif stripped.startswith("humanName:") and bone is not None:
            pairs.append((bone, _value_after(line, "humanName:")))
            bone = None
    return pairs


def parse_mat_texture(mat: str, prop: str = "_MainTex") -> str | None:
    """.mat → GUID of the texture bound to ``prop`` (None if unset)."""
    lines = mat.splitlines()
    for i, line in enumerate(lines):
        if line.strip() == f"- {prop}:":
            for follow in lines[i + 1:i + 4]:
                if "m_Texture:" in follow:
                    fid = _FILEID_RE.search(follow)
                    guid = _GUID_RE.search(follow)
                    if guid and fid and fid.group(1) != "0":
                        return guid.group(1)
                    return None
    return None


def parse_mat_name(mat: str) -> str:
    for line in mat.splitlines():
        if line.strip().startswith("m_Name:"):
            return _value_after(line, "m_Name:")
    return ""


def parse_mat_shader_guid(mat: str) -> str | None:
    for line in mat.splitlines():
        if "m_Shader:" in line:
            m = _GUID_RE.search(line)
            return m.group(1) if m else None
    return None


def parse_anim_curves(anim: str) -> list[tuple[str, str, float]]:
    """.anim → [(attribute, path, max |keyframe value|)] per float curve.

    Keyframe ``value:`` lines come before the curve's ``attribute:`` line,
    so values are accumulated from each ``- curve:`` start.
    """
    out = []
    lines = anim.splitlines()
    peak = 0.0
    for i, line in enumerate(lines):
        stripped = line.strip()
        if stripped.startswith("- curve:"):
            peak = 0.0
        elif stripped.startswith("value:"):
            try:
                peak = max(peak, abs(float(stripped.split(":", 1)[1])))
            except ValueError:
                pass
        elif stripped.startswith("attribute:"):
            attr = _value_after(line, "attribute:")
            path = ""
            for follow in lines[i + 1:i + 3]:
                if follow.strip().startswith("path:"):
                    path = _value_after(follow, "path:")
                    break
            out.append((attr, path, peak))
            peak = 0.0
    return out


def parse_anim_blendshapes(anim: str, driven_only: bool = True) -> list[tuple[str, str]]:
    """.anim → [(renderer path, blendshape name)] referenced by ``blendShape.*``.

    ``driven_only`` drops curves that only hold the shape at 0 (reset clips
    that touch every blendshape would otherwise mark all of them as used).
    """
    return [(path, attr[len("blendShape."):])
            for attr, path, peak in parse_anim_curves(anim)
            if attr.startswith("blendShape.") and (peak > 0 or not driven_only)]


def parse_anim_toggles(anim: str) -> list[str]:
    """.anim → GameObject paths whose ``m_IsActive`` is animated."""
    return [path for attr, path, _peak in parse_anim_curves(anim)
            if attr == "m_IsActive"]


def parse_vrc_descriptor(prefab: str) -> dict:
    """VRC Avatar Descriptor fields from a prefab: visemes and eyelid indices."""
    lines = prefab.splitlines()
    visemes = []
    eyelids = []
    lip_sync = None
    for i, line in enumerate(lines):
        stripped = line.strip()
        if stripped.startswith("VisemeBlendShapes:"):
            for follow in lines[i + 1:]:
                fs = follow.strip()
                if not fs.startswith("- "):
                    break
                visemes.append(decode_scalar(fs[2:]))
        elif stripped.startswith("lipSync:") and lip_sync is None:
            lip_sync = stripped.split(":", 1)[1].strip()
        elif stripped.startswith("eyelidsBlendshapes:"):
            hexval = stripped.split(":", 1)[1].strip()
            if hexval and all(c in "0123456789abcdef" for c in hexval):
                for j in range(0, len(hexval) - 7, 8):
                    eyelids.append(int.from_bytes(bytes.fromhex(hexval[j:j + 8]),
                                                  "little", signed=True))
    return {"visemes": visemes, "eyelids": eyelids, "lip_sync": lip_sync}


# VRChat viseme slot order (VRC_AvatarDescriptor.Viseme enum)
VRC_VISEME_SLOTS = ("sil", "pp", "ff", "th", "dd", "kk", "ch", "ss",
                    "nn", "rr", "aa", "e", "ih", "oh", "ou")
VRC_VISEME_TO_FLEX = {"aa": "aa", "e": "ee", "ih": "ih", "oh": "oh", "ou": "ou"}

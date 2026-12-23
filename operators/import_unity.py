"""Import a VRChat-style avatar from .unitypackage (+ optional FBX).

Everything VRM would normally provide is recovered from the package:
material → texture binding (.mat), humanoid bone map (FBX .meta),
viseme / blink (VRC Avatar Descriptor) and the expressions the avatar's
own animations use. The result is stored on the scene so ConvertFull and
the conversion log can use it.
"""

import json
import os
import time

import bpy
from bpy.props import StringProperty
from bpy.types import Operator

from ..utils.bone_utils import UNITY_HUMAN_PROP, unity_human_to_key
from ..utils.material_names import sanitize_name
from ..data.bone_mapping import VRM_TO_VALVEBIPED


def _cache_dir(context, pkg_path: str, fbx_guid: str) -> str:
    props = context.scene.vrm2gmod
    out = bpy.path.abspath(props.output_path) if props.output_path else ""
    if out:
        return os.path.join(out, "compile", "unity_src")
    stem = "".join(c if c.isascii() and c.isalnum() else "_"
                   for c in os.path.splitext(os.path.basename(pkg_path))[0])
    return os.path.join(os.path.expanduser("~"), ".vrm2gmod_cache",
                        f"{stem}_{(fbx_guid or 'nofbx')[:8]}")


EXCLUDE_COLLECTION = "VRM2GMod_除外"


def _has_weights(obj) -> bool:
    for v in obj.data.vertices:
        for g in v.groups:
            if g.weight > 0.0:
                return True
    return False


def _exclude(context, obj):
    """Move a gimmick object out of the conversion (kept in the file, hidden)."""
    coll = bpy.data.collections.get(EXCLUDE_COLLECTION)
    if coll is None:
        coll = bpy.data.collections.new(EXCLUDE_COLLECTION)
        context.scene.collection.children.link(coll)
    for c in list(obj.users_collection):
        c.objects.unlink(obj)
    coll.objects.link(obj)
    layer_coll = context.view_layer.layer_collection.children.get(EXCLUDE_COLLECTION)
    if layer_coll is not None:
        layer_coll.exclude = True


def _resolve_blink(objects, hints) -> tuple[str | None, str]:
    """Turn the descriptor's eyelid index into a shape key name (pre-join)."""
    idx_list = hints.get("eyelid_indices") or []
    if not idx_list:
        return None, "eyelid未設定"
    visemes = set((hints.get("visemes") or {}).values())
    best, best_hits = None, -1
    for obj in objects:
        sk = obj.data.shape_keys if obj.type == 'MESH' else None
        if not sk:
            continue
        names = {kb.name for kb in sk.key_blocks}
        hits = len(visemes & names)
        if hits > best_hits or (hits == best_hits and best is not None
                                and len(sk.key_blocks) > len(best.data.shape_keys.key_blocks)):
            best, best_hits = obj, hits
    if best is None:
        return None, "Shape Key付きメッシュなし"
    blocks = best.data.shape_keys.key_blocks
    i = idx_list[0] + 1  # Unity index excludes Basis
    if 0 < i < len(blocks):
        return blocks[i].name, f"{best.name}[{idx_list[0]}]"
    return None, f"index {idx_list[0]} が {best.name} の範囲外"


class VRM2GMOD_OT_ImportUnityPackage(Operator):
    bl_idname = "vrm2gmod.import_unitypackage"
    bl_label = "Unityパッケージから読み込み"
    bl_description = (
        ".unitypackage内のFBXを読み込み、.matのテクスチャ・Humanoidボーン対応・"
        "VRC口パク/まばたき・アニメで使う表情を自動設定（VRM不要）"
    )
    bl_options = {'REGISTER', 'UNDO'}

    filepath: StringProperty(subtype='FILE_PATH', options={'HIDDEN'})
    fbx_path: StringProperty(
        name="FBX（任意）",
        description="空ならパッケージ内のFBXを使用",
        subtype='FILE_PATH', default="")

    def invoke(self, context, event):
        props = context.scene.vrm2gmod
        if props.unitypackage_path:
            self.filepath = bpy.path.abspath(props.unitypackage_path)
            self.fbx_path = bpy.path.abspath(props.unity_fbx_path) if props.unity_fbx_path else ""
            return self.execute(context)
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    def execute(self, context):
        from ..utils.unitypackage import UnityPackage
        from ..utils.unity_hints import collect_hints, extract_package_textures
        from ..utils.unity_material import apply_unity_textures

        t0 = time.time()
        pkg_path = bpy.path.abspath(self.filepath)
        if not os.path.isfile(pkg_path):
            self.report({'ERROR'}, f"unitypackageが見つかりません: {pkg_path}")
            return {'CANCELLED'}
        fbx_arg = bpy.path.abspath(self.fbx_path) if self.fbx_path else ""

        pkg = UnityPackage(pkg_path)
        hints = collect_hints(pkg, fbx_arg)
        log, warnings = hints["log"], hints["warnings"]
        if not hints["fbx_guid"] and not fbx_arg:
            self.report({'ERROR'}, "パッケージにFBXがなく、FBXも指定されていません")
            return {'CANCELLED'}

        cache = _cache_dir(context, pkg_path, hints["fbx_guid"])
        if fbx_arg and os.path.isfile(fbx_arg):
            fbx_file = fbx_arg
            log.append(f"FBX: 外部ファイルを使用 {fbx_arg}")
        else:
            fbx_file = pkg.extract_assets([hints["fbx_guid"]], cache).get(hints["fbx_guid"])
            log.append(f"FBX: パッケージ内を展開 → {fbx_file}")
        tex_files = extract_package_textures(pkg, hints, os.path.join(cache, "tex"))
        hints["tex_files"] = tex_files
        log.append(f"テクスチャ展開: {len(tex_files)}枚 → {os.path.join(cache, 'tex')}")

        src_dir = os.path.dirname(fbx_arg or pkg_path)
        hints["fallback_dirs"] = [os.path.join(src_dir, d) for d in
                                  ("Texture", "Textures", "TEX", "tex", "")] + \
                                 [os.path.join(os.path.dirname(src_dir), "TEX")]

        if context.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        before_mats = set(bpy.data.materials)
        before_objs = set(bpy.data.objects)
        before_imgs = set(bpy.data.images)
        bpy.ops.import_scene.fbx(filepath=fbx_file, use_anim=False)
        new_objs = [o for o in bpy.data.objects if o not in before_objs]
        new_mats = [m for m in bpy.data.materials if m not in before_mats]
        log.append(f"FBXインポート: オブジェクト{len(new_objs)} / 新規マテリアル{len(new_mats)}")

        # ---- textures
        linked, mat_warn = apply_unity_textures(new_mats, hints, tex_files,
                                                hints["fallback_dirs"])
        log.append(f"テクスチャ接続: {len(linked)}/{len(new_mats)}")
        log += [f"  {line}" for line in linked]

        # FBX image paths often point at the author's PC; the files usually
        # ship beside the package (Branka: <package>\テクスチャ\体.png).
        from ..utils.texture_utils import relink_missing_images
        roots = list(dict.fromkeys(os.path.dirname(p) for p in (fbx_arg, pkg_path) if p))
        roots += [os.path.dirname(r) for r in roots if fbx_arg and r == os.path.dirname(fbx_arg)]
        new_imgs = [i for i in bpy.data.images if i not in before_imgs]
        # Shallow search: a package kept in a shared folder must not pick up
        # another avatar's "Body.png" from a sibling folder.
        relinked, still = relink_missing_images(roots, new_imgs, max_depth=2)
        log.append(f"画像の参照先を修復: {len(relinked)}件（検索: {', '.join(dict.fromkeys(roots))}）")
        log += [f"  {line}" for line in relinked]
        # A material the package's .mat table did not match is fine once its
        # own (relinked) image loads — only warn about the ones still blank.
        from ..utils.unity_material import material_has_image
        by_name = {m.name: m for m in new_mats}
        warnings += [w for w in mat_warn
                     if not (w.startswith("マテリアル '") and
                             material_has_image(by_name.get(w.split("'")[1])))]
        if still:
            warnings.append(f"画像ファイルが見つからない {len(still)}件: {', '.join(still[:8])}"
                            " → 「テクスチャフォルダから接続」でフォルダを指定してください")

        # ---- humanoid map
        armature = next((o for o in new_objs if o.type == 'ARMATURE'), None)
        if armature is not None:
            bones = {b.name for b in armature.data.bones}
            mapping, skipped, missing = {}, [], []
            for bone, human in hints["human"]:
                key = unity_human_to_key(human)
                if key not in VRM_TO_VALVEBIPED:
                    skipped.append(human)
                    continue
                if bone in bones:
                    mapping[key] = bone
                else:
                    missing.append(bone)
            armature.data[UNITY_HUMAN_PROP] = json.dumps(mapping, ensure_ascii=False)
            log.append(f"Humanoid対応: {len(mapping)}本を登録 "
                       f"(対象外{len(skipped)}: {', '.join(skipped)})")
            if missing:
                warnings.append(f"FBXに無いボーン{len(missing)}本: {', '.join(missing[:10])}")
            context.view_layer.objects.active = armature
        else:
            warnings.append("FBXにアーマチュアがありません")

        # ---- blink + toggles (must happen before mesh join)
        hints["blink"], blink_src = _resolve_blink(new_objs, hints)
        log.append(f"まばたき: {hints['blink']} ({blink_src})")
        by_name = {o.name: o for o in new_objs}
        toggled = [p for p in hints["toggles"] if p.split("/")[-1] in by_name]
        gimmicks = []
        for path in toggled:
            obj = by_name[path.split("/")[-1]]
            # Toggled AND not skinned to the armature → a prop (AFK sign etc.).
            # Skinned toggles are usually outfit parts and stay.
            if obj.type == 'MESH' and obj.parent is None and not _has_weights(obj):
                _exclude(context, obj)
                gimmicks.append(obj.name)
        hints["excluded_gimmicks"] = gimmicks
        if toggled:
            log.append("ON/OFF切替メッシュ: " + ", ".join(toggled))
        if gimmicks:
            log.append("ギミックとして除外(切替対象かつボーン未接続): " + ", ".join(gimmicks))

        # ---- reset per-model scene state
        scene = context.scene
        scene["vrm2gmod_sk_orig"] = "{}"
        props = scene.vrm2gmod
        props.flex_items.clear()
        props.export_flex = True
        if not props.model_name:
            props.model_name = sanitize_name(
                os.path.splitext(os.path.basename(hints["fbx_pathname"] or fbx_file))[0])

        log.append(f"読み込み時間: {time.time() - t0:.1f}s")
        scene["vrm2gmod_unity"] = json.dumps(hints, ensure_ascii=False)

        for line in log:
            print("[VRM2GMod][unity]", line)
        for w in warnings:
            print("[VRM2GMod][unity] WARN", w)
        self.report({'INFO'}, f"Unity読み込み完了: テクスチャ{len(linked)}件接続 / "
                              f"Humanoid {len(hints['human'])} / 警告{len(warnings)}")
        return {'FINISHED'}


classes = (VRM2GMOD_OT_ImportUnityPackage,)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)

"""Full conversion and re-export operators for VRM -> Source Engine pipeline."""

import os
import shutil
import time
import bpy
from bpy.types import Operator

from ..utils.bone_utils import find_armature, find_body_mesh
from ..utils.material_names import sanitize_name
from ..utils.material_setup import disable_vrm_mtoon_materials
from ..utils.pose_correction import apply_a_pose
from ..utils.smd_export import (
    write_reference_smd,
    write_physics_smd,
    write_proportions_smd,
    write_reference_skeleton_smd,
    write_flex_vta,
)
from ..utils.studiomdl_compile import compile_model, verify_output_files
from ..utils.lua_generate import generate_playermodel_lua, generate_npc_lua
from ..data.bone_mapping import NPC_CLASS_CONFIG
from ..preferences import get_preferences


# ------------------------------------------------------------ pipeline choice

# Scene ID property: which pipeline produced this conversion ("V020" / "CURRENT").
PIPELINE_KEY = "vrm2gmod_pipeline"


def resolve_pipeline(context, reexport: bool) -> str:
    """'V020' (frozen v0.2.0 code in legacy_v020/) or 'CURRENT'.

    AUTO keeps finished models stable: a re-export uses the pipeline that made
    the .blend. Unstamped .blend files come from v0.2.0 or earlier — except the
    ones the current code re-exported on 2026-12-11/12 before the stamp
    existed; those stored an arm-spread angle.
    """
    props = context.scene.vrm2gmod
    mode = getattr(props, "pipeline_version", 'AUTO')
    if mode != 'AUTO':
        return mode
    if not reexport:
        return 'CURRENT'
    stamp = context.scene.get(PIPELINE_KEY)
    if stamp in ('V020', 'CURRENT'):
        return stamp
    return 'CURRENT' if props.get("arm_spread_deg") is not None else 'V020'


def _run_legacy(op, context, name):
    """Hand the whole job to the v0.2.0 operator of the same name."""
    context.scene[PIPELINE_KEY] = 'V020'
    op.report({'INFO'}, "処理方式: 従来 (v0.2.0)")
    return getattr(bpy.ops.vrm2gmod_legacy, name)()


# ------------------------------------------------------------ log helpers

def _addon_version() -> str:
    # Extensions take the version from blender_manifest.toml, not bl_info.
    import sys
    import addon_utils
    try:
        pkg = sys.modules[__package__.rsplit(".", 1)[0]]
        return ".".join(str(v) for v in addon_utils.module_bl_info(pkg)["version"])
    except (KeyError, AttributeError, TypeError):
        return "?"


def _scene_stats(context) -> str:
    """One-line inventory of meshes / verts / shape keys / materials."""
    meshes = [o for o in context.scene.objects if o.type == 'MESH']
    verts = sum(len(o.data.vertices) for o in meshes)
    keys = sum(len(o.data.shape_keys.key_blocks) - 1
               for o in meshes if o.data.shape_keys)
    mats = {m.name for o in meshes for m in o.data.materials if m}
    names = ", ".join(o.name for o in meshes[:12])
    more = "..." if len(meshes) > 12 else ""
    return (f"メッシュ{len(meshes)}個 [{names}{more}] / 頂点{verts} / "
            f"ShapeKey計{keys} / マテリアル{len(mats)}")


def _bone_stats(armature) -> str:
    if not armature:
        return "(アーマチュアなし)"
    bones = armature.data.bones
    vb = sum(1 for b in bones if b.name.startswith("ValveBiped."))
    return f"ボーン{len(bones)}本 (ValveBiped {vb}本)"


def _unity_import_log(context) -> list[str]:
    import json
    raw = context.scene.get("vrm2gmod_unity")
    if not raw:
        return ["入力経路: VRM/.blend (Unityヒントなし)"]
    try:
        hints = json.loads(raw)
    except ValueError:
        return ["入力経路: Unity (ヒント読み込み失敗)"]
    lines = [f"入力経路: Unityパッケージ {os.path.basename(hints.get('package', ''))}"]
    lines += [f"  {line}" for line in hints.get("log", [])]
    lines += [f"  ⚠ {w}" for w in hints.get("warnings", [])]
    return lines


# ------------------------------------------------------------------ Mixin
# Shared helper methods used by both ConvertFull (one-click VRM conversion)
# and ReExport (re-export from a manually edited .blend).

class _ConvertMixin:
    """Export / compile helpers shared between convert_full and re_export."""

    def _export_smd(self, context, armature, compile_dir, model_name):
        """Export the reference mesh as SMD using our built-in exporter."""
        try:
            if context.mode != 'OBJECT':
                bpy.ops.object.mode_set(mode='OBJECT')

            mesh_obj = find_body_mesh(context, armature)

            if not mesh_obj:
                self.report({'WARNING'}, "エクスポート対象のメッシュが見つかりません")
                return False

            smd_path = os.path.join(compile_dir, f"{model_name}.smd")
            props = context.scene.vrm2gmod
            naming_mode = getattr(props, 'material_naming', 'SEQUENTIAL')
            ok = write_reference_smd(smd_path, armature, mesh_obj,
                                     model_name=model_name,
                                     naming_mode=naming_mode)

            if ok and os.path.isfile(smd_path):
                size_kb = os.path.getsize(smd_path) / 1024
                self.report({'INFO'},
                            f"SMDエクスポート成功: {model_name}.smd ({size_kb:.0f} KB)")
                return True

            self.report({'WARNING'}, "SMDファイルの書き出しに失敗しました")
            return False

        except Exception as e:
            self.report({'ERROR'}, f"SMDエクスポートエラー: {str(e)}")
            return False

    def _export_flex_vta(self, context, armature, compile_dir, model_name):
        """Export VTA flex animation file if enabled and shape keys exist."""
        props = context.scene.vrm2gmod
        self._flex_log = []
        if not props.export_flex:
            return

        mesh_obj = find_body_mesh(context, armature)

        if not mesh_obj:
            self.report({'WARNING'}, "VTAエクスポート: メッシュが見つかりません")
            return

        self._select_flexes(context, mesh_obj)

        enabled_count = sum(1 for item in props.flex_items
                            if item.flex_target != 'NONE')
        if enabled_count == 0:
            self.report({'INFO'}, "有効なShape Keyがありません。VTAスキップ")
            return

        vta_path = os.path.join(compile_dir, f"{model_name}_flex.vta")
        try:
            ok, flex_names = write_flex_vta(
                vta_path, armature, mesh_obj, props.flex_items)
            if ok:
                size_kb = os.path.getsize(vta_path) / 1024
                self.report({'INFO'},
                            f"VTAエクスポート成功: {len(flex_names)}個のflex "
                            f"({size_kb:.0f} KB)")
            else:
                self.report({'INFO'},
                            "Shape Keyデータなし。VTAスキップ")
        except Exception as e:
            self.report({'WARNING'}, f"VTAエクスポートエラー（続行）: {str(e)}")

    def _select_flexes(self, context, mesh_obj):
        """Fit flex_items to the export mesh: ≤96, no duplicates, priorities.

        Re-detects when flex_items is empty, stale (names not on the mesh),
        or Unity hints exist; otherwise only the user's enabled items are
        de-duplicated and capped.
        """
        import json
        from ..utils.flex_select import select_flex, format_report

        props = context.scene.vrm2gmod
        sk = mesh_obj.data.shape_keys
        if not sk or len(sk.key_blocks) < 2:
            return
        mesh_names = [kb.name for kb in sk.key_blocks[1:]]
        mesh_set = set(mesh_names)
        hints_raw = context.scene.get("vrm2gmod_unity")
        hints = {}
        if hints_raw:
            try:
                unity = json.loads(hints_raw)
                hints = {"visemes": unity.get("visemes"),
                         "blink": unity.get("blink"),
                         "anim_shapes": unity.get("anim_shapes")}
            except ValueError:
                hints = {}
        try:
            originals = json.loads(context.scene.get("vrm2gmod_sk_orig", "{}"))
        except ValueError:
            originals = {}

        # A saved manual selection survives re-export even when the stored
        # names predate mesh_prepare's underscore stripping (laguna: 6/48).
        from ..utils.flex_select import norm_key
        by_key = {norm_key(n): n for n in mesh_names}
        enabled = [item for item in props.flex_items if item.flex_target != 'NONE']
        resolved = {item.name: by_key.get(norm_key(item.name)) for item in enabled}
        manual_ok = (bool(enabled) and not hints
                     and all(v is not None for v in resolved.values()))
        auto = not manual_ok
        if auto:
            names = mesh_names
        else:
            for item in enabled:  # re-point items to the mesh's current names
                item.name = resolved[item.name] or item.name
            names = [item.name for item in props.flex_items
                     if item.flex_target != 'NONE' and item.name in mesh_set]

        plan = select_flex(names, originals, hints)
        kept = {e["shape"]: e for e in plan["kept"]}

        if auto:
            props.flex_items.clear()
            for name in mesh_names:
                item = props.flex_items.add()
                item.name = name
                item.flex_target = 'NONE'
        for item in props.flex_items:
            e = kept.get(item.name)
            if e is None:
                item.flex_target = 'NONE'
            elif e["flex_target"] == 'CUSTOM':
                item.flex_target = 'CUSTOM'
                item.custom_flex_name = e["flex_name"]
            else:
                item.flex_target = e["flex_target"]
            item.is_standard = bool(e and e["priority"] in (0, 2))

        mode = "自動選択" if auto else "手動選択を整理"
        self._flex_log = [f"  Flexモード: {mode}"
                          f"{' (Unityヒントあり)' if hints else ''}"]
        self._flex_log += format_report(plan)
        for line in self._flex_log:
            self.report({'INFO'}, line.strip())

    def _decide_arm_spread(self, context, armature):
        """TYPE_A / TYPE_B: measure arm/torso penetration and store the angle."""
        props = context.scene.vrm2gmod
        mode = getattr(props, 'arm_spread_mode', 'OFF')
        if mode == 'OFF':
            return ["  腕の開き補正: なし（OFF）"]
        if mode == 'MANUAL':
            return [f"  腕の開き補正: {props.arm_spread_deg:.1f}°（手動）"]
        mesh_obj = find_body_mesh(context, armature)
        if mesh_obj is None:
            return ["  腕の開き補正: メッシュなしのためスキップ"]
        try:
            from ..utils.arm_clearance import measure, format_report
            result = measure(armature, mesh_obj, method=mode)
        except Exception as e:  # measurement must never block export
            props.arm_spread_deg = 0.0
            return [f"  腕の開き補正: 測定エラーのため0° ({e})"]
        props.arm_spread_deg = result["spread"]
        return format_report(result)

    def _export_proportion_smds(self, context, armature, compile_dir):
        """Export SMDs for the Proportion Trick."""
        try:
            prop_path = os.path.join(compile_dir, "proportions.smd")
            spread = 0.0
            if getattr(context.scene.vrm2gmod, 'arm_spread_mode', 'OFF') != 'OFF':
                spread = context.scene.vrm2gmod.arm_spread_deg
            ok = write_proportions_smd(prop_path, armature, arm_spread_deg=spread)
            if ok:
                self.report({'INFO'}, "proportions.smd 生成成功")
            else:
                self.report({'WARNING'}, "proportions.smd 生成に失敗")

            ref_path = os.path.join(compile_dir, "reference.smd")
            ok = write_reference_skeleton_smd(ref_path, armature)
            if ok:
                self.report({'INFO'}, "reference.smd 生成成功")
            else:
                self.report({'WARNING'}, "reference.smd 生成に失敗")

        except Exception as e:
            self.report({'WARNING'}, f"Proportion Trick SMD生成エラー: {str(e)}")

    def _export_physics_smd(self, context, armature, compile_dir):
        """Export physics collision meshes as SMD."""
        phys_collection = bpy.data.collections.get("Physics")
        if not phys_collection or not phys_collection.objects:
            return

        try:
            phys_objects = [obj for obj in phys_collection.objects
                           if obj.type == 'MESH']
            if not phys_objects:
                return

            smd_path = os.path.join(compile_dir, "physics.smd")
            ok = write_physics_smd(smd_path, armature, phys_objects)

            if ok:
                self.report({'INFO'}, "物理SMDエクスポート成功")
            else:
                self.report({'WARNING'}, "物理SMDエクスポートをスキップ")

        except Exception as e:
            self.report({'WARNING'}, f"物理メッシュエクスポートエラー: {str(e)}")

    def _find_studiomdl(self, search_path):
        """Auto-detect studiomdl.exe by walking up from a given path."""
        path = os.path.normpath(search_path)
        while path and path != os.path.dirname(path):
            candidate = os.path.join(path, "bin", "studiomdl.exe")
            if os.path.isfile(candidate):
                return candidate
            path = os.path.dirname(path)
        return ""

    def _compile(self, context, compile_dir, model_name, models_dir,
                 output_subdir_name=None):
        """Compile the model using studiomdl."""
        try:
            prefs = get_preferences(context)
            studiomdl_path = prefs.studiomdl_path
            studiomdl_timeout = getattr(prefs, 'studiomdl_timeout', 600)
        except (KeyError, AttributeError):
            studiomdl_path = ""
            studiomdl_timeout = 600

        if not studiomdl_path or not os.path.isfile(studiomdl_path):
            studiomdl_path = self._find_studiomdl(compile_dir)
            if studiomdl_path:
                self.report({'INFO'},
                            f"studiomdl.exe 自動検出: {studiomdl_path}")
            else:
                self.report({'WARNING'},
                            "studiomdl.exeのパスが設定されていません。"
                            "アドオン設定で指定するか、GarrysMod内に"
                            "出力先を設定してください")
                return False

        qc_path = os.path.join(compile_dir, f"{model_name}.qc")

        game_dir = ""
        studiomdl_dir = os.path.dirname(studiomdl_path)
        parent_dir = os.path.dirname(studiomdl_dir)
        potential_game_dir = os.path.join(parent_dir, "garrysmod")
        if os.path.isdir(potential_game_dir):
            game_dir = potential_game_dir

        # P3: timeout を prefs から読み取る（getattr で後方互換維持）
        success, log = compile_model(
            studiomdl_path, qc_path, game_dir,
            timeout=studiomdl_timeout)
        self._last_compile_output = log
        try:
            out_path = os.path.join(compile_dir, f"studiomdl_output_{model_name}.txt")
            with open(out_path, 'w', encoding='utf-8') as f:
                f.write(f"cmd: {studiomdl_path} -game {game_dir} -nop4 {qc_path}\n\n")
                f.write(log)
        except OSError:
            pass  # Non-critical

        if success:
            self.report({'INFO'}, "MDLコンパイル成功")
            # Determine model subdirectory from QC $modelname
            props = context.scene.vrm2gmod
            if props.model_type == 'NPC':
                npc_cfg = NPC_CLASS_CONFIG.get(props.npc_class, {})
                _subdir = npc_cfg.get("model_dir", "npc")
            else:
                _subdir = "player"
            out_folder = output_subdir_name or model_name
            studiomdl_output = os.path.join(game_dir, "models", _subdir, out_folder)
            # Move (not copy): loose files under garrysmod/models override
            # every addon, so leaving them behind would shadow the user's
            # existing addon of the same name in game.
            same_place = (os.path.normcase(os.path.abspath(studiomdl_output))
                          == os.path.normcase(os.path.abspath(models_dir)))
            for ext in ('.mdl', '.dx90.vtx', '.dx80.vtx', '.sw.vtx', '.vvd', '.phy'):
                src = os.path.join(studiomdl_output, f"{model_name}{ext}")
                if os.path.isfile(src) and not same_place:
                    dst = os.path.join(models_dir, f"{model_name}{ext}")
                    shutil.move(src, dst)
            try:
                if not same_place and not os.listdir(studiomdl_output):
                    os.rmdir(studiomdl_output)
            except OSError:
                pass
        else:
            self.report({'WARNING'}, f"コンパイルエラー:\n{log[-2000:]}")

        return success

    def _generate_lua(self, context, output_base, model_name):
        """Generate Lua registration script (playermodel or NPC)."""
        props = context.scene.vrm2gmod
        lua_dir = os.path.join(output_base, "lua", "autorun")
        os.makedirs(lua_dir, exist_ok=True)

        if props.model_type == 'NPC':
            npc_cfg = NPC_CLASS_CONFIG.get(props.npc_class, {})
            model_dir = npc_cfg.get("model_dir", "npc")
            lua_path = os.path.join(lua_dir, f"{model_name}_npc.lua")
            lua_content = generate_npc_lua(
                model_name, props.npc_class, model_dir)
        else:
            lua_path = os.path.join(lua_dir, f"{model_name}_playermodel.lua")
            lua_content = generate_playermodel_lua(model_name)

        try:
            with open(lua_path, 'w', encoding='utf-8', newline='\n') as f:
                f.write(lua_content)
            lua_name = os.path.basename(lua_path)
            self.report({'INFO'}, f"Lua登録スクリプト生成: {lua_name}")
        except Exception as e:
            self.report({'WARNING'}, f"Lua生成エラー: {e}")

    def _copy_to_gmod(self, context, output_base, model_name):
        """Copy output files to GMod addons folder."""
        try:
            prefs = get_preferences(context)
            gmod_addons = bpy.path.abspath(prefs.gmod_addons_path)
        except (KeyError, AttributeError):
            gmod_addons = ""

        if not gmod_addons or not os.path.isdir(gmod_addons):
            self.report({'WARNING'}, "GMod addonsフォルダが設定されていないか存在しません")
            return

        addon_dir = os.path.join(gmod_addons, f"vrm_{model_name}")

        # Copy models
        src_models = os.path.join(output_base, "models")
        dst_models = os.path.join(addon_dir, "models")
        if os.path.isdir(src_models):
            if os.path.isdir(dst_models):
                shutil.rmtree(dst_models)
            shutil.copytree(src_models, dst_models)

        # Copy materials
        src_materials = os.path.join(output_base, "materials")
        dst_materials = os.path.join(addon_dir, "materials")
        if os.path.isdir(src_materials):
            if os.path.isdir(dst_materials):
                shutil.rmtree(dst_materials)
            shutil.copytree(src_materials, dst_materials)

        # Copy Lua registration script
        src_lua = os.path.join(output_base, "lua")
        dst_lua = os.path.join(addon_dir, "lua")
        if os.path.isdir(src_lua):
            if os.path.isdir(dst_lua):
                shutil.rmtree(dst_lua)
            shutil.copytree(src_lua, dst_lua)

        # Create addon.json for GMod workshop
        addon_json = os.path.join(addon_dir, "addon.json")
        if not os.path.isfile(addon_json):
            import json
            props = context.scene.vrm2gmod
            model_type = getattr(props, 'model_type', 'PLAYERMODEL')
            if model_type == 'NPC':
                title_label = "NPC"
            else:
                title_label = "Playermodel"
            addon_info = {
                "title": f"VRM {title_label}: {model_name}",
                "type": "model",
                "tags": ["model"],
                "ignore": ["*.psd", "*.smd", "*.dmx", "*.qc"],
            }
            with open(addon_json, 'w', encoding='utf-8') as f:
                json.dump(addon_info, f, indent=2)

        self.report({'INFO'}, f"GModにコピー完了: {addon_dir}")

    def _run_export_pipeline(self, context, armature, output_base,
                             compile_dir, models_dir, model_name):
        """Run Steps 3-8 + Lua + Gmod copy (shared between full and re-export)."""
        props = context.scene.vrm2gmod
        if props.model_type == 'NPC':
            npc_cfg = NPC_CLASS_CONFIG.get(props.npc_class, {})
            model_subdir = npc_cfg.get("model_dir", "npc")
        else:
            model_subdir = "player"

        # Steps 0-2.5 (and the Unity import) log into _pre_log before we start
        log_lines = list(getattr(self, "_pre_log", []))
        start_time = getattr(self, "_start_time", None) or time.time()

        def log_step(step_num, total, label, status="...", detail=""):
            msg = f"[{step_num}/{total}] {label} {status}"
            if detail:
                msg += f" ({detail})"
            self.report({'INFO'}, msg)
            log_lines.append(msg)

        total_steps = 8

        # Step 3: Export SMD
        log_step(3, total_steps, "SMDエクスポート")
        export_ok = self._export_smd(context, armature, compile_dir, model_name)
        if not export_ok:
            log_step(3, total_steps, "SMDエクスポート", "\u2717 失敗")
            self._write_log(compile_dir, log_lines, start_time)
            self.report({'ERROR'}, "SMDエクスポートに失敗しました")
            return {'CANCELLED'}
        smd_path = os.path.join(compile_dir, f"{model_name}.smd")
        smd_detail = ""
        if os.path.isfile(smd_path):
            smd_detail = f"{os.path.getsize(smd_path)/1024:.0f} KB"
        log_step(3, total_steps, "SMDエクスポート", "\u2713", smd_detail)

        # Step 3.5: Export VTA (flex animation)
        vta_path = os.path.join(compile_dir, f"{model_name}_flex.vta")
        if os.path.isfile(vta_path):
            os.remove(vta_path)  # never let a stale VTA from a previous run survive
        self._export_flex_vta(context, armature, compile_dir, model_name)
        log_lines.extend(getattr(self, "_flex_log", []))
        if os.path.isfile(vta_path):
            log_lines.append(f"  VTAエクスポート: {os.path.getsize(vta_path)/1024:.0f} KB")

        # Step 4: Export Proportion Trick SMDs
        log_step(4, total_steps, "Proportion Trick SMD生成")
        log_lines.extend(self._decide_arm_spread(context, armature))
        self._export_proportion_smds(context, armature, compile_dir)
        log_step(4, total_steps, "Proportion Trick SMD生成", "\u2713")

        # Step 5: Material conversion
        log_step(5, total_steps, "マテリアル変換")
        context.scene["vrm2gmod_tex_log"] = "[]"
        try:
            result = bpy.ops.vrm2gmod.material_convert()
            if result != {'FINISHED'}:
                log_step(5, total_steps, "マテリアル変換", "\u26a0 一部エラー")
            else:
                log_step(5, total_steps, "マテリアル変換", "\u2713")
        except Exception as e:
            log_step(5, total_steps, "マテリアル変換", f"\u26a0 {e}")

        import json
        try:
            log_lines.extend(json.loads(context.scene.get("vrm2gmod_tex_log", "[]")))
        except ValueError:
            pass

        # Step 6: Physics model generation / export
        log_step(6, total_steps, "物理モデル生成")
        phys_collection = bpy.data.collections.get("Physics")
        if phys_collection and phys_collection.objects:
            self._export_physics_smd(context, armature, compile_dir)
        else:
            try:
                result = bpy.ops.vrm2gmod.physics_generate()
                if result == {'FINISHED'}:
                    self._export_physics_smd(context, armature, compile_dir)
            except Exception as e:
                log_step(6, total_steps, "物理モデル生成", f"\u26a0 {e}")
        log_step(6, total_steps, "物理モデル生成", "\u2713")

        # Step 7: QC generation
        log_step(7, total_steps, "QCファイル生成")
        qc_path = os.path.join(compile_dir, f"{model_name}.qc")
        if os.path.isfile(qc_path):
            os.remove(qc_path)  # a failed generation must never compile a stale QC
        try:
            result = bpy.ops.vrm2gmod.qc_generate()
            if result != {'FINISHED'}:
                log_step(7, total_steps, "QCファイル生成", "\u26a0 失敗")
            else:
                log_step(7, total_steps, "QCファイル生成", "\u2713")
        except Exception as e:
            log_step(7, total_steps, "QCファイル生成", f"\u26a0 {e}")

        qc_ok = os.path.isfile(qc_path)
        props = context.scene.vrm2gmod

        # Save post-conversion .blend (if enabled)
        if props.save_after_convert:
            blend_path = os.path.join(compile_dir, f"{model_name}.blend")
            try:
                bpy.ops.wm.save_as_mainfile(filepath=blend_path, copy=True)
                log_lines.append(f"  .blend保存(変換後): {blend_path}")
            except Exception as e:
                log_lines.append(f"  .blend保存エラー: {e}")

        # Step 8: Compile with studiomdl (if enabled)
        if props.auto_compile and not qc_ok:
            log_step(8, total_steps, "MDLコンパイル", "✗ スキップ（QC生成に失敗）")
        elif props.auto_compile:
            log_step(8, total_steps, "MDLコンパイル")
            compile_ok = self._compile(context, compile_dir, model_name, models_dir)
            if compile_ok:
                # Verify output files
                file_results = verify_output_files(models_dir, model_name)
                for fname, status, detail in file_results:
                    log_lines.append(f"  {fname}: {status} - {detail}")
                missing = [f for f, s, _ in file_results if s != 'OK']
                if missing:
                    log_step(8, total_steps, "MDLコンパイル", "\u26a0",
                             f"{len(missing)}ファイル問題あり")
                else:
                    log_step(8, total_steps, "MDLコンパイル", "\u2713")
            else:
                log_step(8, total_steps, "MDLコンパイル", "\u2717 失敗")
                from ..utils.studiomdl_compile import extract_error_lines, analyze_errors
                out = getattr(self, "_last_compile_output", "")
                for line in extract_error_lines(out) or out.splitlines()[-10:]:
                    log_lines.append(f"  studiomdl: {line}")
                for hint in analyze_errors(out):
                    log_lines.append(f"  → {hint}")
                log_lines.append(f"  詳細: studiomdl_output_{model_name}.txt")
                self.report({'WARNING'},
                            "MDLコンパイルに失敗しました。"
                            "studiomdl.exeのパスを確認するか、"
                            "Crowbarで手動コンパイルしてください")
        else:
            log_step(8, total_steps, "自動コンパイル", "スキップ")

        # Generate torso model (zombie NPC only, if enabled)
        if (props.model_type == 'NPC'
                and getattr(props, 'generate_torso', False)
                and props.npc_class in (
                    'ZOMBIE', 'ZOMBIE_FAST', 'ZOMBIE_POISON', 'ZOMBINE')):
            from ..utils.torso_split import generate_torso_model
            mesh_obj = find_body_mesh(context, armature)
            if mesh_obj:
                naming_mode = getattr(props, 'material_naming', 'SEQUENTIAL')
                torso_smd = generate_torso_model(
                    armature, mesh_obj, model_name, compile_dir,
                    model_dir=model_subdir, naming_mode=naming_mode)
                if torso_smd:
                    log_lines.append(
                        f"  トルソモデル生成: {model_name}_torso.smd")
                    # Compile torso if auto_compile is on
                    if props.auto_compile:
                        torso_name = f"{model_name}_torso"
                        torso_models = os.path.join(
                            output_base, "models", model_subdir,
                            model_name)
                        torso_ok = self._compile(
                            context, compile_dir, torso_name,
                            torso_models, output_subdir_name=model_name)
                        if torso_ok:
                            log_lines.append(
                                "  トルソMDLコンパイル: OK")
                        else:
                            log_lines.append(
                                "  トルソMDLコンパイル: 失敗")
                else:
                    log_lines.append("  トルソモデル生成: スキップ（上半身頂点なし）")

        # Generate Lua
        self._generate_lua(context, output_base, model_name)

        # Copy to GMod addons (if enabled)
        if props.copy_to_gmod:
            self._copy_to_gmod(context, output_base, model_name)

        # Run post-conversion diagnostics
        self._run_diagnostics(context, armature, model_name)

        # Diagnostics into the log too (they were UI-only before)
        for d in getattr(props, 'diagnostic_items', []):
            log_lines.append(f"  診断[{d.level}] {d.message}")

        # Write conversion log
        self._write_log(compile_dir, log_lines, start_time)

        return {'FINISHED'}

    def _write_log(self, compile_dir, log_lines, start_time):
        """Write conversion log to a text file."""
        try:
            elapsed = time.time() - start_time
            log_path = os.path.join(compile_dir, "conversion_log.txt")
            with open(log_path, 'w', encoding='utf-8') as f:
                f.write("=== VRM2GmodPlayermodel Conversion Log ===\n")
                f.write(f"Date: {time.strftime('%Y-%m-%d %H:%M:%S')}\n")
                f.write(f"Elapsed: {elapsed:.1f}s\n\n")
                for line in log_lines:
                    f.write(line + "\n")
        except Exception:
            pass  # Log writing failure is non-critical

    def _run_diagnostics(self, context, armature, model_name):
        """Run post-conversion diagnostics and store results."""
        try:
            from ..utils.conversion_diagnostics import run_diagnostics

            props = context.scene.vrm2gmod
            body_type = getattr(props, 'body_type', 'MALE')
            body = find_body_mesh(context, armature)
            mesh_objects = [body] if body else []

            diag_results = run_diagnostics(
                armature, mesh_objects, model_name, body_type)

            # Store results in scene property for UI display
            if hasattr(props, 'diagnostic_items'):
                props.diagnostic_items.clear()
                for item in diag_results:
                    d = props.diagnostic_items.add()
                    d.level = item['level']
                    d.message = item['message']

            # Report summary
            errors = sum(1 for r in diag_results if r['level'] == 'ERROR')
            warnings = sum(1 for r in diag_results if r['level'] == 'WARNING')
            if errors > 0:
                self.report({'WARNING'},
                            f"診断レポート: {errors}個のエラー, "
                            f"{warnings}個の警告")
            elif warnings > 0:
                self.report({'INFO'},
                            f"診断レポート: {warnings}個の警告")
            else:
                self.report({'INFO'}, "診断レポート: 問題なし")

            # P4 Phase1: bone length ratio diagnostics (Proportion Trick sanity).
            # Flags bones whose VRM/male_07 length is outside [50%, 200%].
            try:
                from ..utils.smd_export import compute_bone_length_ratios
                for name, vrm_len, m07_len, ratio in \
                        compute_bone_length_ratios(armature):
                    if ratio < 0.5 or ratio > 2.0:
                        self.report(
                            {'WARNING'},
                            f"骨長比異常 {name}: VRM/male_07 = "
                            f"{ratio * 100:.0f}% ({vrm_len:.1f}/{m07_len:.1f} SU)")
            except Exception as e:
                self.report({'WARNING'}, f"骨長比診断エラー（続行）: {e}")

        except Exception as e:
            self.report({'WARNING'}, f"診断レポートエラー（続行）: {e}")


# -------------------------------------------------------------- Full convert

class VRM2GMOD_OT_ConvertFull(_ConvertMixin, Operator):
    bl_idname = "vrm2gmod.convert_full"
    bl_label = "VRM → GMod 変換"
    bl_description = "VRM/.blendモデルをGModプレイヤーモデルにワンクリック変換"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        # ABAUTO mode: just need meshes (no armature required)
        props = context.scene.vrm2gmod
        if props.model_type == 'ABAUTO':
            return any(obj.type == 'MESH' for obj in context.scene.objects)
        return find_armature(context) is not None

    def execute(self, context):
        if resolve_pipeline(context, reexport=False) == 'V020':
            return _run_legacy(self, context, "convert_full")
        context.scene[PIPELINE_KEY] = 'CURRENT'
        props = context.scene.vrm2gmod
        model_type = props.model_type
        is_abauto = (model_type == 'ABAUTO')

        armature = find_armature(context)
        if not armature and not is_abauto:
            self.report({'ERROR'}, "アーマチュアが見つかりません")
            return {'CANCELLED'}

        model_name = sanitize_name(props.model_name) or "my_model"
        self._start_time = time.time()
        self._pre_log = [f"モデル名: {model_name} / 種別: {model_type} / "
                         f"Blender {bpy.app.version_string} / "
                         f"アドオン {_addon_version()} / 処理方式: 新方式"]
        self._pre_log += _unity_import_log(context)
        self._pre_log.append("[入力] " + _scene_stats(context))

        # ── Step 0: Disable VRM/VRC/MMD special materials ──
        # MToon etc. wrap textures in group nodes that Source Engine
        # export cannot access.  Converting to Principled BSDF makes
        # base textures directly available.
        converted_mats = disable_vrm_mtoon_materials()
        if converted_mats:
            self.report(
                {'INFO'},
                f"VRM/VRCマテリアル変換: {len(converted_mats)}個を"
                f"Principled BSDFに変換 ({', '.join(converted_mats[:3])}"
                f"{'...' if len(converted_mats) > 3 else ''})")
        self._pre_log.append(f"[0] 特殊マテリアル→Principled: {len(converted_mats)}個")

        # ── Step 0.5: Unity package textures (idempotent re-apply) ──
        if context.scene.get("vrm2gmod_unity"):
            from ..utils.unity_material import apply_unity_textures_from_scene
            linked, warns = apply_unity_textures_from_scene(context)
            self._pre_log.append(f"[0.5] Unityテクスチャ再接続: {len(linked)}件")
            self._pre_log += [f"  ⚠ {w}" for w in warns]

        # Validate output path
        output_base = bpy.path.abspath(props.output_path)
        if not output_base:
            output_base = os.path.join(
                os.path.dirname(bpy.data.filepath or os.getcwd()),
                "vrm2gmod_output")

        compile_dir = os.path.join(output_base, "compile")

        # Determine model subdirectory based on model_type
        if model_type == 'NPC':
            npc_cfg = NPC_CLASS_CONFIG.get(props.npc_class, {})
            model_subdir = npc_cfg.get("model_dir", "npc")
        else:
            model_subdir = "player"

        models_dir = os.path.join(
            output_base, "models", model_subdir, model_name)
        materials_dir = os.path.join(
            output_base, "materials", "models", model_subdir, model_name)
        os.makedirs(compile_dir, exist_ok=True)
        os.makedirs(models_dir, exist_ok=True)
        os.makedirs(materials_dir, exist_ok=True)

        # Save pre-conversion .blend (original state, before any modifications)
        if props.save_before_convert:
            before_path = os.path.join(
                compile_dir, f"{model_name}_original.blend")
            try:
                bpy.ops.wm.save_as_mainfile(
                    filepath=before_path, copy=True)
            except Exception:
                pass  # Non-critical — don't block conversion

        if is_abauto:
            # ── 超アバウトモード: auto_rig → mesh_prepare → export ──
            self.report({'INFO'}, "Step 1/8: 超アバウト リグ生成...")
            result = bpy.ops.vrm2gmod.auto_rig()
            if result != {'FINISHED'}:
                self.report({'ERROR'}, "超アバウトリグ生成に失敗しました")
                return {'CANCELLED'}

            # Step 2: Mesh preparation
            self.report({'INFO'}, "Step 2/8: メッシュ準備...")
            result = bpy.ops.vrm2gmod.mesh_prepare()
            if result != {'FINISHED'}:
                self.report({'ERROR'}, "メッシュ準備に失敗しました")
                return {'CANCELLED'}

            # Refresh references
            context.view_layer.update()
            armature = find_armature(context)
            if not armature:
                self.report({'ERROR'}, "リグ生成後にアーマチュアが見つかりません")
                return {'CANCELLED'}

            # Skip A-pose (non-humanoid has no VRM pose to fix)
            self.report({'INFO'}, "Step 2.5: A-pose変換 → スキップ（超アバウト）")

        else:
            # ── Standard mode: bone_remap → mesh_prepare → A-pose ──
            if not armature:
                self.report({'ERROR'}, "アーマチュアが見つかりません")
                return {'CANCELLED'}

            # Step 1: Bone remapping
            self.report({'INFO'}, "Step 1/8: ボーンリマッピング...")
            from ..utils.bone_utils import get_unity_humanoid_mapping
            src = ("Unity humanoid" if get_unity_humanoid_mapping(armature)
                   else "VRM/パターン推測")
            result = bpy.ops.vrm2gmod.bone_remap()
            if result != {'FINISHED'}:
                self.report({'ERROR'}, "ボーンリマッピングに失敗しました")
                self._pre_log.append(f"[1] ボーンリマップ ✗ 失敗 (対応元: {src})")
                self._write_log(compile_dir, self._pre_log, self._start_time)
                return {'CANCELLED'}
            self._pre_log.append(f"[1] ボーンリマップ ✓ (対応元: {src}) "
                                 + _bone_stats(find_armature(context)))

            # Step 2: Mesh preparation
            self.report({'INFO'}, "Step 2/8: メッシュ準備...")
            result = bpy.ops.vrm2gmod.mesh_prepare()
            if result != {'FINISHED'}:
                self.report({'ERROR'}, "メッシュ準備に失敗しました")
                self._pre_log.append("[2] メッシュ準備 ✗ 失敗")
                self._write_log(compile_dir, self._pre_log, self._start_time)
                return {'CANCELLED'}
            self._pre_log.append("[2] メッシュ準備 ✓ " + _scene_stats(context))

            # Refresh references after mesh_prepare
            context.view_layer.update()
            armature = find_armature(context)
            if not armature:
                self.report({'ERROR'},
                            "メッシュ準備後にアーマチュアが見つかりません")
                return {'CANCELLED'}

            # Step 2.5: A-pose conversion
            self.report({'INFO'}, "Step 2.5: A-pose変換...")
            mesh_obj = find_body_mesh(context, armature)

            try:
                if mesh_obj:
                    apply_a_pose(armature, mesh_obj)
                    self.report({'INFO'}, "A-pose変換完了")
                else:
                    self.report({'WARNING'},
                                "A-pose変換: メッシュが見つかりません（スキップ）")
            except Exception as e:
                self.report({'WARNING'},
                            f"A-pose変換エラー（続行）: {str(e)}")

        # Find mesh for shape key check
        mesh_obj = find_body_mesh(context, armature)

        # Auto-enable flex export if model has shape keys
        if (mesh_obj and not props.export_flex
                and mesh_obj.data.shape_keys
                and len(mesh_obj.data.shape_keys.key_blocks) > 1):
            props.export_flex = True
            self.report({'INFO'},
                        f"Shape Keys検出 → 表情エクスポートを自動有効化 "
                        f"({len(mesh_obj.data.shape_keys.key_blocks) - 1}個)")

        # Steps 3-8 + Lua + Gmod copy
        result = self._run_export_pipeline(
            context, armature, output_base, compile_dir, models_dir, model_name)

        if result == {'FINISHED'}:
            self.report({'INFO'}, f"変換完了！出力先: {output_base}")
        return result


# ---------------------------------------------------------------- Re-export

class VRM2GMOD_OT_ReExport(_ConvertMixin, Operator):
    bl_idname = "vrm2gmod.re_export"
    bl_label = "修正済みモデル再出力"
    bl_description = (
        "変換済み.blendを手動修正後、SMD・マテリアル・コンパイルのみ再実行"
        "（ボーンリマップ・メッシュ準備・A-pose変換はスキップ）"
    )
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        """Only enable when the scene contains a converted armature."""
        armature = find_armature(context)
        if armature is None:
            return False
        # Check for ValveBiped.Bip01_Pelvis — proof that bone_remap ran
        return "ValveBiped.Bip01_Pelvis" in armature.data.bones

    def execute(self, context):
        armature = find_armature(context)
        if not armature:
            self.report({'ERROR'}, "アーマチュアが見つかりません")
            return {'CANCELLED'}

        if "ValveBiped.Bip01_Pelvis" not in armature.data.bones:
            self.report({'ERROR'},
                        "ValveBipedボーンが見つかりません。"
                        "変換済み.blendファイルで使用してください")
            return {'CANCELLED'}

        if resolve_pipeline(context, reexport=True) == 'V020':
            return _run_legacy(self, context, "re_export")
        context.scene[PIPELINE_KEY] = 'CURRENT'
        props = context.scene.vrm2gmod
        model_name = sanitize_name(props.model_name) or "my_model"

        # A playermodel needs real limbs. A .blend saved mid-way (kachua:
        # 7 ValveBiped bones, no arms/legs) compiles but explodes in game.
        if props.model_type in ('PLAYERMODEL', 'NPC'):
            limbs = ("L_UpperArm", "R_UpperArm", "L_Forearm", "R_Forearm",
                     "L_Thigh", "R_Thigh", "L_Calf", "R_Calf")
            missing = [b for b in limbs
                       if f"ValveBiped.Bip01_{b}" not in armature.data.bones]
            if missing:
                self.report({'ERROR'},
                            "手足のボーンが足りないため再出力を中止しました"
                            f"（{', '.join(missing)}）。この.blendは変換途中の"
                            "保存か、人型でないモデルです（超アバウトなら種別をABAUTOに）")
                return {'CANCELLED'}

        output_base = bpy.path.abspath(props.output_path)
        if not output_base:
            output_base = self._detect_output_base(model_name)

        compile_dir = os.path.join(output_base, "compile")

        if props.model_type == 'NPC':
            npc_cfg = NPC_CLASS_CONFIG.get(props.npc_class, {})
            model_subdir = npc_cfg.get("model_dir", "npc")
        else:
            model_subdir = "player"

        models_dir = os.path.join(
            output_base, "models", model_subdir, model_name)
        materials_dir = os.path.join(
            output_base, "materials", "models", model_subdir, model_name)
        os.makedirs(compile_dir, exist_ok=True)
        os.makedirs(models_dir, exist_ok=True)
        os.makedirs(materials_dir, exist_ok=True)

        self.report({'INFO'},
                    f"再出力開始 出力先: {output_base}")
        self._start_time = time.time()
        self._pre_log = [
            f"モデル名: {model_name} / 種別: {props.model_type} / "
            f"Blender {bpy.app.version_string} / アドオン {_addon_version()} / 処理方式: 新方式",
            f"入力経路: 変換済み.blendの再出力 {bpy.data.filepath or '(未保存)'}",
            "  (ボーンリマップ・メッシュ準備・A-pose変換はスキップ。腕の開き補正・Flex選択は再計算)",
            "[入力] " + _scene_stats(context) + " / " + _bone_stats(armature),
        ]

        result = self._run_export_pipeline(
            context, armature, output_base, compile_dir, models_dir, model_name)

        if result == {'FINISHED'}:
            self.report({'INFO'}, f"再出力完了！出力先: {output_base}")
        return result

    def _detect_output_base(self, model_name):
        """Detect output_base from the current .blend file location.

        If the .blend is inside a compile/ directory (saved during conversion),
        use the parent of compile/ as output_base. Otherwise fall back to
        creating a vrm2gmod_output directory next to the .blend.
        """
        blend_path = bpy.data.filepath
        if not blend_path:
            return os.path.join(os.getcwd(), "vrm2gmod_output")

        blend_dir = os.path.dirname(blend_path)
        dir_name = os.path.basename(blend_dir)

        # If .blend is inside a "compile" folder, output_base is one level up
        if dir_name.lower() == "compile":
            parent = os.path.dirname(blend_dir)
            if parent:
                self.report({'INFO'},
                            f"compile/内の.blendから出力先を検出: {parent}")
                return parent

        return os.path.join(blend_dir, "vrm2gmod_output")


classes = (VRM2GMOD_OT_ConvertFull, VRM2GMOD_OT_ReExport)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)

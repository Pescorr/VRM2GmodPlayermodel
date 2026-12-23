"""Command-line entry point: one command, one model, one JSON report.

    blender --background --factory-startup --python <addon>/cli.py -- \
        --input <model> [--output DIR] [--name NAME] [--body auto|male|female] \
        [--type playermodel|npc|abauto] [--arm-spread auto|off|DEG] \
        [--gmod DIR] [--report PATH] [--overwrite] [--no-compile]

--input accepts:
  .unitypackage           VRChat package (FBX inside is used, .mat textures linked)
  .vrm                    VRM 0.x / 1.0 (needs the "VRM Add-on for Blender")
  .fbx / .glb / .gltf     generic humanoid
  .blend                  pre-conversion scene, or a converted one (ValveBiped) → re-export

Default output: <GarrysMod>/garrysmod/addons/vrm2gmod_<name>/ (refuses to touch an
existing folder unless --overwrite). The report (JSON) is written to
<output>/compile/conversion_report.json and its path is printed last as
"VRM2GMOD_REPORT=<path>". Exit code: 0 compiled, 1 conversion failed,
2 bad arguments / environment.

Uses exactly the same operators as the Blender UI, so CLI and GUI results match.
"""

import argparse
import json
import os
import re
import sys
import time
import traceback

import bpy

ADDON_DIR = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.basename(ADDON_DIR)
EXIT_OK, EXIT_FAIL, EXIT_ENV = 0, 1, 2
_FEMALE_HINT = re.compile(r"(breast|bust|oppai|nipple|mune|胸|おっぱい|bra\b|skirt)", re.IGNORECASE)


def _argv():
    return sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []


def _parse():
    p = argparse.ArgumentParser(prog="vrm2gmod", description=__doc__.split("\n\n")[0])
    p.add_argument("--input", required=True)
    p.add_argument("--output", default="")
    p.add_argument("--name", default="")
    p.add_argument("--body", default="auto", choices=["auto", "male", "female"])
    p.add_argument("--type", default="playermodel", choices=["playermodel", "npc", "abauto"])
    p.add_argument("--arm-spread", default="",
                   help="typea | typeb | off | <degrees>. Default: the mode recorded in a "
                        "converted .blend (re-export keeps its look), else typea")
    p.add_argument("--pipeline", default="auto", choices=["auto", "v020", "current"],
                   help="auto: new conversions use the current pipeline, re-exports use the "
                        "one that made the .blend (v0.2.0 for older files); v020: the frozen "
                        "v0.2.0 code; current: the current code")
    p.add_argument("--texture-max", type=int, default=None,
                   help="longest texture edge in px; 0 = keep original size (only shrunk "
                        "above Source's 4096 limit or when conversion fails). Default: 0, "
                        "but the v0.2.0 pipeline keeps what the .blend recorded")
    p.add_argument("--texture-dir", default="",
                   help="folder searched (recursively, by file name) for images whose "
                        "file is missing, e.g. the avatar's original Texture folder")
    p.add_argument("--gmod", default="", help="GarrysMod folder or studiomdl.exe path")
    p.add_argument("--fbx", default="", help="with .unitypackage: use this FBX instead of the packaged one")
    p.add_argument("--report", default="")
    p.add_argument("--overwrite", action="store_true")
    p.add_argument("--no-compile", action="store_true")
    return p.parse_args(_argv())


def _fail(report, code, message, report_path=None):
    report["status"] = "error"
    report["error"] = message
    _write_report(report, report_path)
    print(f"VRM2GMOD_ERROR={message}")
    sys.exit(code)


def _write_report(report, path):
    if not path:
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    print(f"VRM2GMOD_REPORT={path}")


def _op_exists(op) -> bool:
    """hasattr(bpy.ops.x, 'y') is always True; ask for the RNA type instead."""
    try:
        op.get_rna_type()
        return True
    except (KeyError, AttributeError, RuntimeError):
        return False


def _enable_addons(report):
    import addon_utils
    parent = os.path.dirname(ADDON_DIR)
    if parent not in sys.path:
        sys.path.insert(0, parent)
    mod = addon_utils.enable(PKG, default_set=True, persistent=True)
    if mod is None or not _op_exists(bpy.ops.vrm2gmod.convert_full):
        raise RuntimeError(f"addon '{PKG}' could not be enabled from {ADDON_DIR}")
    report["addon"] = {"package": PKG, "path": ADDON_DIR,
                       "version": ".".join(str(v) for v in addon_utils.module_bl_info(mod).get("version", ()))}


def _enable_vrm_importer():
    """VRM import lives in a separate add-on (saturday06/VRM-Addon-for-Blender)."""
    if _op_exists(bpy.ops.import_scene.vrm):
        return True
    import addon_utils
    names = ["bl_ext.blender_org.vrm", "bl_ext.user_default.vrm", "io_scene_vrm",
             "VRM_Addon_for_Blender-release"]
    names += [m.__name__ for m in addon_utils.modules() if "vrm" in m.__name__.lower()
              and m.__name__ != PKG and "gmod" not in m.__name__.lower()]
    for name in names:
        try:
            addon_utils.enable(name, default_set=True)
        except Exception:
            pass
        if _op_exists(bpy.ops.import_scene.vrm):
            return True
    return False


def _is_converted(scene) -> bool:
    arm = next((o for o in scene.objects if o.type == 'ARMATURE'), None)
    return bool(arm and "ValveBiped.Bip01_Pelvis" in arm.data.bones)


def _existing_mdl(input_path):
    """For <addon>/compile/x.blend: the addon's compiled MDL → (name, is_female)."""
    folder = os.path.dirname(os.path.abspath(input_path))
    if os.path.basename(folder).lower() != "compile":
        return None
    models = os.path.join(os.path.dirname(folder), "models")
    for root, _dirs, files in os.walk(models):
        for fn in sorted(files):
            if fn.endswith(".mdl") and not fn.endswith("_torso.mdl"):
                with open(os.path.join(root, fn), "rb") as f:
                    data = f.read()
                return os.path.splitext(fn)[0], (b"female_shared" in data or b"f_anm" in data)
    return None


def _guess_body(scene, input_path) -> tuple[str, str]:
    """(MALE|FEMALE, reason). Existing compiled MDL wins, else name heuristics."""
    existing = _existing_mdl(input_path)
    if existing:
        return ("FEMALE" if existing[1] else "MALE"), f"既存MDL {existing[0]}.mdl のincludemodel"
    hits = []
    for obj in scene.objects:
        if obj.type == 'ARMATURE':
            hits += [b.name for b in obj.data.bones if _FEMALE_HINT.search(b.name)]
        elif obj.type == 'MESH':
            if _FEMALE_HINT.search(obj.name):
                hits.append(obj.name)
            if obj.data.shape_keys:
                hits += [k.name for k in obj.data.shape_keys.key_blocks if _FEMALE_HINT.search(k.name)]
    if hits:
        return "FEMALE", "名前ヒント: " + ", ".join(sorted(set(hits))[:6])
    return "MALE", "女性を示す名前が見つからないため既定値"


def _same_name_addons(addons, output, name):
    """Other addons that already ship models/player/<name>/ (GMod would clash)."""
    found = []
    if not addons or not os.path.isdir(addons):
        return found
    out_norm = os.path.normcase(os.path.abspath(output))
    for entry in os.listdir(addons):
        path = os.path.join(addons, entry)
        if os.path.normcase(os.path.abspath(path)) == out_norm:
            continue
        if os.path.isdir(os.path.join(path, "models", "player", name)):
            found.append(path)
    return found


def _relink_missing_images(texture_dir):
    """Point images that are neither packed nor on disk at a same-named file
    under ``texture_dir``. Returns ``["image -> path", ...]``."""
    if not texture_dir or not os.path.isdir(texture_dir):
        return []
    by_name = {}
    for root, _d, fs in os.walk(texture_dir):
        for f in fs:
            by_name.setdefault(f.lower(), os.path.join(root, f))
    done = []
    for im in bpy.data.images:
        if im.source != 'FILE' or im.packed_file or not im.filepath:
            continue
        if os.path.isfile(bpy.path.abspath(im.filepath)):
            continue
        hit = by_name.get(os.path.basename(bpy.path.abspath(im.filepath)).lower())
        if hit:
            im.filepath = hit
            im.reload()
            done.append(f"{im.name} -> {hit}")
    return done


def _sanitize(name: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9_]", "_", name).strip("_").lower()
    return s or "my_model"


def _collect(report, output):
    compile_dir = os.path.join(output, "compile")
    log_path = os.path.join(compile_dir, "conversion_log.txt")
    text = ""
    if os.path.isfile(log_path):
        with open(log_path, encoding="utf-8", errors="replace") as f:
            text = f.read()
    report["log"] = log_path if text else None
    report["compiled"] = "MDLコンパイル ✓" in text
    report["studiomdl_errors"] = re.findall(r"studiomdl: (.+)", text)
    m = re.search(r"腕の開き補正: ([^\n]+)", text)
    report["arm_spread"] = m.group(1).strip() if m else None
    m = re.search(r"Flex選択: ([^\n]+)", text)
    report["flex"] = m.group(1).strip() if m else None
    report["warnings"] = [ln.strip() for ln in text.splitlines()
                          if "⚠" in ln or "診断[ERROR]" in ln][:30]
    # Things an agent must pass on to the user even when they are not errors
    report["notices"] = [ln.strip() for ln in text.splitlines()
                         if any(k in ln for k in ("Flex名ローマ字化", "ギミックとして除外",
                                                  "まばたき: None", "テクスチャ接続:"))][:20]
    name = report["model_name"]
    files = {}
    for sub in ("models", "materials", "lua"):
        base = os.path.join(output, sub)
        for root, _d, fs in os.walk(base):
            for fn in fs:
                rel = os.path.relpath(os.path.join(root, fn), output)
                files[rel.replace("\\", "/")] = os.path.getsize(os.path.join(root, fn))
    report["files"] = files
    mdl = [k for k in files if k.endswith(f"/{name}.mdl")]
    report["mdl"] = os.path.normpath(os.path.join(output, mdl[0])) if mdl else None
    report["gmod_model_path"] = mdl[0].split("models/", 1)[-1] if mdl else None


def main():
    t0 = time.time()
    args = _parse()
    report = {"status": "running", "input": os.path.abspath(args.input),
              "blender": bpy.app.version_string, "args": vars(args)}
    if not os.path.isfile(args.input):
        _fail(report, EXIT_ENV, f"入力ファイルがありません: {args.input}")

    from_blend = args.input.lower().endswith(".blend")
    if not from_blend:
        bpy.ops.wm.read_factory_settings(use_empty=True)
    try:
        _enable_addons(report)
    except Exception as e:
        _fail(report, EXIT_ENV, f"アドオンを有効化できません: {e}")

    from importlib import import_module
    gp = import_module(f"{PKG}.utils.gmod_paths")
    gmod = gp.find_gmod_dir(args.gmod or args.output)
    studiomdl = gp.studiomdl_path(gmod)
    report["gmod_dir"] = gmod
    report["studiomdl"] = studiomdl
    if not args.no_compile and not studiomdl:
        _fail(report, EXIT_ENV, "studiomdl.exe が見つかりません（--gmod で GarrysMod フォルダを指定）")

    # ---- name / output first (the unitypackage importer caches under output)
    existing = _existing_mdl(args.input)
    stem = os.path.splitext(os.path.basename(args.input))[0]
    stem = re.sub(r"_original$", "", stem)
    name = _sanitize(args.name or (existing[0] if existing else stem))
    report["model_name"] = name
    addons = gp.addons_dir(gmod)
    output = os.path.abspath(args.output) if args.output else (
        os.path.join(addons, f"vrm2gmod_{name}") if addons else os.path.abspath(f"vrm2gmod_{name}"))
    report["output"] = output
    report_path = args.report or os.path.join(output, "compile", "conversion_report.json")
    if os.path.isdir(os.path.join(output, "models")) and not args.overwrite:
        _fail(report, EXIT_ENV, f"出力先に既にモデルがあります（上書きは --overwrite）: {output}", report_path)
    report["conflicts"] = _same_name_addons(addons, output, name)

    # ---- load the input
    ext = os.path.splitext(args.input)[1].lower()
    scene = bpy.context.scene
    if ext == ".unitypackage":
        scene.vrm2gmod.output_path = output + os.sep
    try:
        if ext == ".blend":
            bpy.ops.wm.open_mainfile(filepath=os.path.abspath(args.input), load_ui=False)
            scene = bpy.context.scene
            route = "reexport" if _is_converted(scene) else "convert"
        elif ext == ".unitypackage":
            r = bpy.ops.vrm2gmod.import_unitypackage(
                filepath=os.path.abspath(args.input), fbx_path=os.path.abspath(args.fbx) if args.fbx else "")
            if r != {'FINISHED'}:
                raise RuntimeError("unitypackage の読み込みに失敗")
            route = "convert"
        elif ext == ".vrm":
            if not _enable_vrm_importer():
                _fail(report, EXIT_ENV, "VRM の読み込みには VRM Add-on for Blender が必要です"
                                        "（https://extensions.blender.org/add-ons/vrm/）")
            bpy.ops.import_scene.vrm(filepath=os.path.abspath(args.input))
            route = "convert"
        elif ext == ".fbx":
            bpy.ops.import_scene.fbx(filepath=os.path.abspath(args.input), use_anim=False)
            route = "convert"
        elif ext in (".glb", ".gltf"):
            bpy.ops.import_scene.gltf(filepath=os.path.abspath(args.input))
            route = "convert"
        else:
            _fail(report, EXIT_ENV, f"未対応の入力形式: {ext}")
    except SystemExit:
        raise
    except Exception as e:
        report["traceback"] = traceback.format_exc()
        _fail(report, EXIT_FAIL, f"読み込みエラー: {e}")
    report["route"] = route
    report["relinked_images"] = _relink_missing_images(args.texture_dir)

    # ---- settings
    props = scene.vrm2gmod
    if args.body == "auto":
        body, why = _guess_body(scene, args.input)
    else:
        body, why = args.body.upper(), "指定"
    report["body_type"] = body
    report["body_reason"] = why

    props.model_name = name
    props.output_path = output + os.sep
    props.body_type = body
    props.model_type = {"playermodel": 'PLAYERMODEL', "npc": 'NPC', "abauto": 'ABAUTO'}[args.type]
    props.auto_compile = not args.no_compile
    props.copy_to_gmod = False
    props.save_before_convert = route == "convert"
    props.save_after_convert = True
    props.pipeline_version = {"auto": 'AUTO', "v020": 'V020', "current": 'CURRENT'}[args.pipeline]
    import importlib
    pipeline = importlib.import_module(f"{PKG}.operators.convert_full").resolve_pipeline(
        bpy.context, reexport=route == "reexport")
    report["pipeline"] = pipeline
    legacy = pipeline == 'V020'
    if args.texture_max is not None:
        props.texture_max_size = max(0, args.texture_max)
    elif not legacy:
        props.texture_max_size = 0  # overrides 1024 saved in old .blend files
    if legacy and args.arm_spread.strip():
        report.setdefault("cli_notes", []).append("--arm-spread は従来方式 (v0.2.0) では使われません")
    choice = args.arm_spread.strip().lower()
    if choice in ("", "keep"):
        pass  # .blend: whatever it recorded (old "AUTO" loads as TYPE_A); others: TYPE_A default
    elif choice in ("typea", "type_a", "a", "auto"):
        props.arm_spread_mode = 'TYPE_A'
    elif choice in ("typeb", "type_b", "b"):
        props.arm_spread_mode = 'TYPE_B'
    elif choice == "off":
        props.arm_spread_mode = 'OFF'
    else:
        try:
            props.arm_spread_deg = float(choice)
        except ValueError:
            _fail(report, EXIT_ENV, f"--arm-spread の値が不正です: {args.arm_spread}", report_path)
        props.arm_spread_mode = 'MANUAL'
    report["arm_spread_mode"] = props.arm_spread_mode
    if studiomdl:
        prefs = bpy.context.preferences.addons[PKG].preferences
        prefs.studiomdl_path = studiomdl
        if addons:
            prefs.gmod_addons_path = addons
    arm = next((o for o in scene.objects if o.type == 'ARMATURE'), None)
    if arm is not None:
        bpy.context.view_layer.objects.active = arm
    if not (legacy and route == "reexport"):  # v0.2.0 re-export: keep the .blend's setting
        props.export_flex = any(o.type == 'MESH' and o.data.shape_keys
                                and len(o.data.shape_keys.key_blocks) > 1 for o in scene.objects)

    # ---- convert (same operators as the UI)
    os.makedirs(output, exist_ok=True)
    try:
        op = bpy.ops.vrm2gmod.re_export if route == "reexport" else bpy.ops.vrm2gmod.convert_full
        result = op()
        report["operator_result"] = sorted(result)
    except Exception as e:
        report["traceback"] = traceback.format_exc()
        report["operator_result"] = [f"ERROR {e}"]

    _collect(report, output)
    report["elapsed_sec"] = round(time.time() - t0, 1)
    ok = report["compiled"] or (args.no_compile and report.get("operator_result") == ["FINISHED"])
    report["status"] = "ok" if ok else "failed"
    _write_report(report, report_path)
    sys.exit(EXIT_OK if ok else EXIT_FAIL)


if __name__ == "__main__":
    try:
        main()
    except SystemExit as e:
        # Blender ignores the script's exit code unless we exit the process.
        sys.stdout.flush()
        os._exit(e.code if isinstance(e.code, int) else EXIT_FAIL)

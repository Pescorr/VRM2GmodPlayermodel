import os
import bpy
from bpy.types import Panel, PropertyGroup, Operator
from bpy.props import (StringProperty, EnumProperty, BoolProperty,
                       FloatProperty, IntProperty, CollectionProperty)

from ..data.flex_mapping import FLEX_TARGET_ITEMS
from ..preferences import get_preferences
from ..utils.material_names import sanitize_name


# ---------------------------------------------------------------------------
# Update callbacks
# ---------------------------------------------------------------------------

def _on_output_path_changed(self, context):
    """Auto-fill model_name from the last folder in output_path.

    Only triggers when model_name is still 'my_model' (default) or empty.
    Example: output_path = '.../addons/kani/' → model_name = 'kani'
    """
    if self.model_name and self.model_name != "my_model":
        return

    path = bpy.path.abspath(self.output_path) if self.output_path else ""
    if not path:
        return

    # Strip trailing separators and get the last folder name
    path = path.rstrip('/\\')
    folder = os.path.basename(path)
    if not folder:
        return

    safe = sanitize_name(folder)
    # Avoid overwriting with fallback default or empty
    if safe and safe not in ("material", "my_model"):
        self.model_name = safe


class VRM2GMOD_FlexItem(PropertyGroup):
    """Shape Key -> flex export item."""
    name: StringProperty(
        name="Shape Key",
        description="Blender shape key name",
    )
    flex_target: EnumProperty(
        name="Flex Target",
        description="GMod上でのflex表情ターゲット",
        items=FLEX_TARGET_ITEMS,
        default='NONE',
    )
    custom_flex_name: StringProperty(
        name="Custom Name",
        description="カスタムflex名（flex_target=CUSTOMの場合）",
        default="",
    )
    is_standard: BoolProperty(
        name="VRM Standard",
        description="Matches a known VRM expression preset",
        default=False,
    )


class VRM2GMOD_MaterialItem(PropertyGroup):
    """Per-material texture status, override path, and VMT shader properties."""
    blender_name: StringProperty(
        name="Material",
        description="Blender material name",
    )
    safe_name: StringProperty(
        name="Safe Name",
        description="Source Engine safe material name",
    )
    status: EnumProperty(
        name="Status",
        items=[
            ('OK', "OK", "Texture found and available"),
            ('MISSING', "不明", "Texture referenced but unavailable"),
            ('SOLID', "単色", "Solid-color fallback generated"),
            ('OVERRIDE', "手動", "User-specified texture file"),
        ],
        default='OK',
    )
    override_texture: StringProperty(
        name="テクスチャ",
        description="手動テクスチャファイルパス（PNG/JPG/TGA）",
        subtype='FILE_PATH',
    )
    base_color_r: FloatProperty(default=0.8, min=0.0, max=1.0)
    base_color_g: FloatProperty(default=0.8, min=0.0, max=1.0)
    base_color_b: FloatProperty(default=0.8, min=0.0, max=1.0)
    base_color_a: FloatProperty(default=1.0, min=0.0, max=1.0)

    # ── VMT Advanced Properties (Phase 2) ──

    shader: EnumProperty(
        name="シェーダー",
        description="Source Engineシェーダータイプ",
        items=[
            ('VertexLitGeneric', "VertexLitGeneric",
             "標準モデルシェーダー（推奨）"),
            ('UnlitGeneric', "UnlitGeneric",
             "ライティング無効（常に明るい）"),
        ],
        default='VertexLitGeneric',
    )

    # Specular / Phong
    use_phong: BoolProperty(
        name="Phong",
        description="スペキュラ/光沢を有効にする",
        default=True,
    )
    phong_boost: FloatProperty(
        name="Phong Boost",
        description="スペキュラの強さ (0=なし, 20=最大)",
        default=1.5, min=0.0, max=20.0, step=10, precision=1,
    )
    phong_exponent: bpy.props.IntProperty(
        name="Phong Exponent",
        description="スペキュラの鋭さ (低い=広い光沢, 高い=ピンポイント)",
        default=25, min=1, max=255,
    )

    # Environment map (reflection)
    use_envmap: BoolProperty(
        name="Envmap",
        description="環境マップ反射を有効にする",
        default=False,
    )
    envmap_tint: bpy.props.FloatVectorProperty(
        name="Envmap Tint",
        description="反射の色と強さ",
        subtype='COLOR', size=3,
        default=(0.3, 0.3, 0.3), min=0.0, max=1.0,
    )

    # Self-illumination
    use_selfillum: BoolProperty(
        name="Selfillum",
        description="自発光を有効にする",
        default=False,
    )
    selfillum_tint: bpy.props.FloatVectorProperty(
        name="Selfillum Tint",
        description="自発光の色",
        subtype='COLOR', size=3,
        default=(1.0, 1.0, 1.0), min=0.0, max=1.0,
    )

    # Rim light
    use_rimlight: BoolProperty(
        name="Rimlight",
        description="リムライト（輪郭光）を有効にする",
        default=False,
    )
    rimlight_exponent: FloatProperty(
        name="Rimlight Exponent",
        description="リムライトの鋭さ (1=広い, 50=細い)",
        default=5.0, min=1.0, max=50.0, step=50, precision=1,
    )
    rimlight_boost: FloatProperty(
        name="Rimlight Boost",
        description="リムライトの強さ",
        default=1.0, min=0.0, max=10.0, step=10, precision=1,
    )

    # Half-lambert
    use_halflambert: BoolProperty(
        name="Half Lambert",
        description="Half Lambertディフューズ（トゥーン風の柔らかい影）",
        default=True,
    )

    # Color tint
    use_color2: BoolProperty(
        name="Color Tint",
        description="マテリアル全体にカラーティントを適用",
        default=False,
    )
    color2: bpy.props.FloatVectorProperty(
        name="Color2",
        description="マテリアル全体のカラーティント",
        subtype='COLOR', size=3,
        default=(1.0, 1.0, 1.0), min=0.0, max=1.0,
    )


class VRM2GMOD_DiagnosticItem(PropertyGroup):
    """Single diagnostic result entry."""
    level: EnumProperty(
        name="Level",
        items=[
            ('ERROR', "Error", "Critical issue"),
            ('WARNING', "Warning", "Non-critical issue"),
            ('INFO', "Info", "Informational"),
        ],
        default='INFO',
    )
    message: StringProperty(name="Message", default="")


class VRM2GmodProperties(PropertyGroup):
    model_name: StringProperty(
        name="モデル名",
        description="GMod内でのモデル名（英数字とアンダースコアのみ）",
        default="my_model",
    )

    model_type: EnumProperty(
        name="モデルタイプ",
        description="出力するGModモデルの種類",
        items=[
            ('PLAYERMODEL', "プレイヤーモデル", "GMod プレイヤーモデル（HL2アニメーション使用）"),
            ('NPC', "NPC (Experimental)", "GMod NPC（市民・コンバイン・メトロポリス・ゾンビ系）"),
            ('ABAUTO', "超アバウト (Experimental)", "非ヒューマノイド対応（ボーン無し3Dモデルを自動でPlayermodel化）"),
        ],
        default='PLAYERMODEL',
    )

    body_type: EnumProperty(
        name="体型",
        description="アニメーションと物理モデルの基準体型",
        items=[
            ('MALE', "Male", "男性体型（HL2 male アニメーション使用）"),
            ('FEMALE', "Female", "女性体型（HL2 female アニメーション使用）"),
        ],
        default='MALE',
    )

    npc_class: EnumProperty(
        name="NPC種別",
        description="変換先のNPCクラス（アニメーションセットが変わる）",
        items=[
            ('CITIZEN', "市民NPC", "npc_citizen — 味方NPC、武器持ち可能"),
            ('COMBINE', "コンバイン兵", "npc_combine_s — 敵コンバイン兵"),
            ('METROPOLICE', "メトロポリス", "npc_metropolice — メトロポリス警察"),
            ('ZOMBIE', "ゾンビ（クラシック）", "npc_zombie — 標準ゾンビ"),
            ('ZOMBIE_FAST', "ゾンビ（ファスト）", "npc_fastzombie — 高速ゾンビ"),
            ('ZOMBIE_POISON', "ゾンビ（ポイズン）", "npc_poisonzombie — 毒ゾンビ"),
            ('ZOMBINE', "ゾンバイン", "npc_zombine — コンバイン兵ゾンビ"),
        ],
        default='ZOMBIE',
    )

    generate_torso: BoolProperty(
        name="トルソモデル生成",
        description="上半身のみのトルソモデルも追加生成（ゾンビ分割対応）",
        default=False,
    )

    output_path: StringProperty(
        name="出力先",
        description="変換結果の出力先フォルダ",
        subtype='DIR_PATH',
        default="",
        update=_on_output_path_changed,
    )

    unitypackage_path: StringProperty(
        name="unitypackage",
        description="VRChat向け配布の.unitypackage（VRMが無いモデル用）",
        subtype='FILE_PATH',
        default="",
    )

    unity_fbx_path: StringProperty(
        name="FBX（任意）",
        description="空ならunitypackage内のFBXを使用",
        subtype='FILE_PATH',
        default="",
    )

    auto_compile: BoolProperty(
        name="自動コンパイル",
        description="studiomdlで自動的にMDLをコンパイルする",
        default=True,
    )

    auto_vtf: BoolProperty(
        name="自動VTF変換",
        description="テクスチャをVTFに自動変換する",
        default=True,
    )

    copy_to_gmod: BoolProperty(
        name="GModにコピー",
        description="コンパイル後にGMod addonsフォルダに自動コピーする",
        default=False,
    )

    target_height_cm: bpy.props.FloatProperty(
        name="目標身長 (cm)",
        description=(
            "GMod内での目標身長をcmで指定。"
            "0 = モデルの元の身長をそのまま使用。"
            "HL2標準プレイヤーモデルは約183cm"
        ),
        default=0.0,
        min=0.0,
        max=300.0,
        step=500,  # 5cm刻み
        precision=0,
        subtype='NONE',
    )

    abauto_rig_mode: bpy.props.EnumProperty(
        name="リグモード",
        description="超アバウトモードのリグ生成方式",
        items=[
            ('RIGID', "リジッド（1骨）",
             "全頂点をPelvisに割当。変形なし。箱/ボール/ミームに最適"),
            ('SEMI_AUTO', "セミオート（高さベース）",
             "高さベースで自動ウェイト。歩行がそれっぽく動く"),
            ('MANUAL', "手動",
             "空のスケルトンを作成。ウェイトペイントで手動割当"),
        ],
        default='RIGID',
    )

    finger_mode: bpy.props.EnumProperty(
        name="指ウェイト",
        description="指ボーンのウェイト処理方式",
        items=[
            ('SIMPLE', "簡略（1関節）",
             "各指を1関節に統合。変形防止。デフォルト推奨"),
            ('DETAILED', "詳細（3関節）",
             "各指3関節。品質最高だが変形リスクあり"),
            ('FROZEN', "固定（パー）",
             "指を常に開いた状態で固定"),
        ],
        default='SIMPLE',
    )

    # Explicit numbers keep old .blend files valid: they stored AUTO as 0,
    # which now loads as TYPE_A (the same algorithm).
    arm_spread_mode: bpy.props.EnumProperty(
        name="腕の開き補正",
        description="GMod のアニメで腕が体に埋まるのを防ぐため、全アニメの上腕を外側へ開く",
        items=[
            ('TYPE_A', "TYPE A（自動・頂点）",
             "腕の頂点で胴体へのめり込みを測る。2026-12-11 に GMod で確認した方式（固定・推奨）", 0),
            ('TYPE_B', "TYPE B（自動・表面）",
             "腕の表面の点で測る。ローポリの腕も正しく測れる新方式（試験中）", 3),
            ('MANUAL', "手動", "下の角度をそのまま使う", 1),
            ('OFF', "なし", "補正しない（従来の動作）", 2),
        ],
        default='TYPE_A',
    )

    pipeline_version: bpy.props.EnumProperty(
        name="処理方式",
        description="変換に使う処理の版",
        items=[
            ('AUTO', "自動",
             "新規の変換は新方式。変換済み.blendの再出力は、その.blendを作った方式"
             "（v0.2.0 以前に作ったものは従来方式で、見た目を変えない）", 0),
            ('V020', "従来 (v0.2.0)",
             "公開版 v0.2.0 と同じ処理をそのまま使う（腕の開き補正・新しい表情選択なし）", 1),
            ('CURRENT', "新方式",
             "腕の開き補正・表情の自動選択（96個まで）・Unity読み込みなどを含む現在の処理", 2),
        ],
        default='AUTO',
    )

    arm_spread_deg: FloatProperty(
        name="開き角(°)",
        description="上腕を外側へ開く角度。自動のときは測定結果が入る",
        default=0.0, min=0.0, max=40.0, step=50, precision=1,
    )

    material_naming: bpy.props.EnumProperty(
        name="マテリアル命名",
        description="VMT/VTFのファイル名方式",
        items=[
            ('SEQUENTIAL', "連番 (推奨)",
             "mat_a, mat_b... 衝突なし、Unicode問題なし"),
            ('SANITIZE', "名前ベース (従来)",
             "マテリアル名を英数字化。日本語名で衝突の可能性あり"),
        ],
        default='SEQUENTIAL',
    )

    export_flex: BoolProperty(
        name="表情エクスポート (Flex)",
        description="VRMのShape KeyをSource Engine Flexアニメーションとしてエクスポート",
        default=False,
    )

    # P1: デシメーション（大規模VRM対応）
    use_decimate: BoolProperty(
        name="デシメーション",
        description="大規模メッシュのポリゴン数を削減（Source Engine上限対策。通常モデルはOFF推奨）",
        default=False,
    )

    decimate_ratio: FloatProperty(
        name="デシメ比率",
        description=(
            "残すポリゴンの割合。0.5=半分に削減。"
            "数十万ポリの大規模VRMでは0.05〜0.2が推奨"
        ),
        default=0.5, min=0.01, max=1.0, step=10, precision=3,
    )

    # P2: ウェイト未割当頂点の強制割当
    force_assign_unweighted: BoolProperty(
        name="ウェイト未割当頂点を強制割当",
        description=(
            "全ボーンウェイトが0の頂点を最近傍ValveBiped骨にweight=1.0で割当。"
            "bone_remapのspring骨削除によるウェイト移譲漏れを補完する"
        ),
        default=True,
    )

    # P5: テクスチャ縮小
    texture_max_size: IntProperty(
        name="テクスチャ最大サイズ(px)",
        description=(
            "長辺がこの値を超えるテクスチャはVTF変換前に縮小。"
            "0 = 縮小しない（既定。Source の上限 4096px を超えるとき、"
            "または変換に失敗したときだけ自動で縮小し、ログに残す）"
        ),
        default=0, min=0, max=8192, step=16,
    )

    save_before_convert: BoolProperty(
        name="変換前blendファイル保存",
        description="変換実行前の元の状態を {model_name}_original.blend として保存",
        default=True,
    )

    save_after_convert: BoolProperty(
        name="変換後blendファイル保存",
        description="変換完了後の状態を {model_name}.blend として保存",
        default=True,
    )

    flex_items: CollectionProperty(
        type=VRM2GMOD_FlexItem,
        name="Flex Items",
        description="Shape Key -> flex export mapping",
    )

    material_items: CollectionProperty(
        type=VRM2GMOD_MaterialItem,
        name="Material Items",
        description="Per-material texture status and override",
    )

    diagnostic_items: CollectionProperty(
        type=VRM2GMOD_DiagnosticItem,
        name="Diagnostic Items",
        description="Post-conversion diagnostic results",
    )

    active_material_advanced_index: bpy.props.IntProperty(
        name="Active Material Index",
        description="マテリアル詳細設定パネルで選択中のマテリアル",
        default=0, min=0,
    )


class VRM2GMOD_OT_AutoDetectPaths(Operator):
    """出力先パスからstudiomdl.exeとGMod addonsフォルダを自動検出"""
    bl_idname = "vrm2gmod.auto_detect_paths"
    bl_label = "パス自動検出"
    bl_description = "出力先パスからstudiomdl.exeとGMod addonsフォルダを自動検出"

    def execute(self, context):
        props = context.scene.vrm2gmod
        output = bpy.path.abspath(props.output_path)

        if not output:
            self.report({'WARNING'}, "出力先を先に設定してください")
            return {'CANCELLED'}

        try:
            prefs = get_preferences(context)
        except (KeyError, AttributeError):
            self.report({'ERROR'}, "アドオン設定にアクセスできません")
            return {'CANCELLED'}

        found = 0

        # Auto-detect studiomdl.exe
        path = os.path.normpath(output)
        while path and path != os.path.dirname(path):
            candidate = os.path.join(path, "bin", "studiomdl.exe")
            if os.path.isfile(candidate):
                prefs.studiomdl_path = candidate
                found += 1
                break
            path = os.path.dirname(path)

        # Auto-detect GMod addons folder
        path = os.path.normpath(output)
        while path and path != os.path.dirname(path):
            candidate = os.path.join(path, "garrysmod", "addons")
            if os.path.isdir(candidate):
                prefs.gmod_addons_path = candidate
                found += 1
                break
            path = os.path.dirname(path)

        if found > 0:
            self.report({'INFO'}, f"{found}個のパスを自動検出しました")
        else:
            self.report({'WARNING'},
                        "自動検出できませんでした。手動で設定してください")

        return {'FINISHED'}


class VRM2GMOD_PT_MainPanel(Panel):
    bl_label = "VRM2GMod"
    bl_idname = "VRM2GMOD_PT_main"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "VRM2GMod"

    def draw(self, context):
        layout = self.layout
        props = context.scene.vrm2gmod
        model_type = props.model_type

        # Model type selector (always at top)
        layout.prop(props, "model_type")

        # Header — text varies by model_type
        box = layout.box()
        if model_type == 'NPC':
            header_text = "VRM/.blend → GMod NPC 変換"
        elif model_type == 'ABAUTO':
            header_text = "非ヒューマノイド → GMod 変換（超アバウト）"
        else:
            header_text = "VRM/.blend → GMod Playermodel 変換"
        box.label(text=header_text, icon='ARMATURE_DATA')

        # VRChat package import (no VRM needed)
        if model_type in ('PLAYERMODEL', 'NPC'):
            ubox = layout.box()
            ubox.label(text="VRChat配布 (FBX/unitypackage) から読み込み", icon='IMPORT')
            ubox.prop(props, "unitypackage_path")
            ubox.prop(props, "unity_fbx_path")
            ubox.operator("vrm2gmod.import_unitypackage",
                          text="Unityパッケージから読み込み", icon='PACKAGE')
            ubox.operator("vrm2gmod.relink_textures", icon='FILE_FOLDER')

        # Model settings
        layout.label(text="モデル設定", icon='MESH_DATA')
        layout.prop(props, "model_name")

        # npc_class: NPC only
        if model_type == 'NPC':
            layout.prop(props, "npc_class")

        # body_type: PLAYERMODEL, NPC (citizen only), ABAUTO
        # Hide for zombie/combine/police NPCs (male skeleton only)
        if model_type == 'NPC':
            from ..data.bone_mapping import NPC_CLASS_CONFIG
            npc_cfg = NPC_CLASS_CONFIG.get(props.npc_class, {})
            if npc_cfg.get("body_type_selectable", False):
                layout.prop(props, "body_type")
        elif model_type in ('PLAYERMODEL', 'ABAUTO'):
            layout.prop(props, "body_type")

        layout.prop(props, "output_path")

        # Options
        layout.separator()
        layout.label(text="オプション", icon='PREFERENCES')

        # abauto_rig_mode: ABAUTO only
        if model_type == 'ABAUTO':
            layout.prop(props, "abauto_rig_mode")

        # target_height_cm: PLAYERMODEL, NPC, ABAUTO
        if model_type in ('PLAYERMODEL', 'NPC', 'ABAUTO'):
            row = layout.row(align=True)
            row.prop(props, "target_height_cm")
            if props.target_height_cm == 0:
                row.label(text="(元の身長)", icon='INFO')
            else:
                source_units = props.target_height_cm / 100 * 39.37
                row.label(text=f"({source_units:.0f} SU)", icon='ARROW_LEFTRIGHT')

        # P1/P2: decimate + force assign (all mesh-convert modes)
        if model_type in ('PLAYERMODEL', 'NPC', 'ABAUTO'):
            layout.prop(props, "use_decimate")
            if props.use_decimate:
                row = layout.row(align=True)
                row.prop(props, "decimate_ratio")
            layout.prop(props, "force_assign_unweighted")

        # finger_mode: PLAYERMODEL, NPC
        if model_type in ('PLAYERMODEL', 'NPC'):
            layout.prop(props, "finger_mode")
            layout.prop(props, "pipeline_version")
            row = layout.row(align=True)
            row.enabled = props.pipeline_version != 'V020'  # v0.2.0 has no arm spread
            row.prop(props, "arm_spread_mode")
            sub = row.row(align=True)
            sub.enabled = props.arm_spread_mode == 'MANUAL'
            sub.prop(props, "arm_spread_deg")

        layout.prop(props, "material_naming")
        layout.prop(props, "auto_vtf")

        # P5: texture max size (shown when auto_vtf is enabled)
        if props.auto_vtf:
            row = layout.row(align=True)
            row.prop(props, "texture_max_size")
            if props.texture_max_size == 0:
                row.label(text="(無効)", icon='INFO')

        # export_flex: PLAYERMODEL, NPC
        if model_type in ('PLAYERMODEL', 'NPC'):
            layout.prop(props, "export_flex")

        # generate_torso: NPC zombie types only
        if model_type == 'NPC' and props.npc_class in (
                'ZOMBIE', 'ZOMBIE_FAST', 'ZOMBIE_POISON', 'ZOMBINE'):
            layout.prop(props, "generate_torso")

        layout.prop(props, "save_before_convert")
        layout.prop(props, "save_after_convert")
        layout.prop(props, "auto_compile")
        layout.prop(props, "copy_to_gmod")

        # Convert button
        layout.separator()
        row = layout.row(align=True)
        row.scale_y = 2.0
        row.operator("vrm2gmod.convert_full", text="変換開始", icon='EXPORT')

        # Re-export button (only active for converted .blend files)
        row = layout.row(align=True)
        row.scale_y = 1.5
        row.operator("vrm2gmod.re_export",
                      text="修正済み再出力", icon='FILE_REFRESH')

        # Individual step operators (model_type conditional)
        layout.separator()
        box = layout.box()
        box.label(text="個別ステップ", icon='TOOL_SETTINGS')
        col = box.column(align=True)

        step = 1

        # Step: マテリアル再設定 (all modes)
        col.operator("vrm2gmod.material_setup",
                      text=f"{step}. マテリアル再設定", icon='SHADING_RENDERED')
        step += 1

        if model_type == 'ABAUTO':
            # 超アバウト: 自動リグ生成
            col.operator("vrm2gmod.auto_rig",
                          text=f"{step}. 自動リグ生成", icon='ARMATURE_DATA')
            step += 1
        else:
            # 通常: ボーンリマップ
            col.operator("vrm2gmod.bone_remap",
                          text=f"{step}. ボーンリマップ", icon='BONE_DATA')
            step += 1

        # Step: メッシュ準備 (all modes)
        col.operator("vrm2gmod.mesh_prepare",
                      text=f"{step}. メッシュ準備", icon='MESH_DATA')
        step += 1

        if model_type != 'ABAUTO':
            # Step: A-ポーズ変換 (skip for ABAUTO)
            col.operator("vrm2gmod.apply_a_pose",
                          text=f"{step}. A-ポーズ変換", icon='POSE_HLT')
            step += 1

        # Step: テクスチャスキャン (all modes)
        col.operator("vrm2gmod.texture_scan",
                      text=f"{step}. テクスチャスキャン", icon='VIEWZOOM')
        step += 1

        # Step: マテリアル変換 (all modes)
        col.operator("vrm2gmod.material_convert",
                      text=f"{step}. マテリアル変換", icon='MATERIAL')
        step += 1

        # Step: SMDエクスポート (all modes)
        col.operator("vrm2gmod.smd_export",
                      text=f"{step}. SMDエクスポート", icon='EXPORT')
        step += 1

        # Step: 物理モデル生成 (all modes)
        col.operator("vrm2gmod.physics_generate",
                      text=f"{step}. 物理モデル生成", icon='PHYSICS')
        step += 1

        # Step: QC生成 (all modes)
        col.operator("vrm2gmod.qc_generate",
                      text=f"{step}. QC生成", icon='FILE_TEXT')


classes = (
    VRM2GMOD_FlexItem,
    VRM2GMOD_MaterialItem,
    VRM2GMOD_DiagnosticItem,
    VRM2GmodProperties,
    VRM2GMOD_OT_AutoDetectPaths,
    VRM2GMOD_PT_MainPanel,
)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)
    bpy.types.Scene.vrm2gmod = bpy.props.PointerProperty(
        type=VRM2GmodProperties)


def unregister():
    del bpy.types.Scene.vrm2gmod
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)

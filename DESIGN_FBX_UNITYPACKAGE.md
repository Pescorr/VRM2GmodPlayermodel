# 設計書: FBX＋.unitypackage 入力経路（VRM を経由しない変換）

- 状態: 設計のみ（未実装）
- 対象: VRM2GmodPlayermodel（`R:\AI\VRM2GmodPlayermodel`）
- 検証素材: Thalion（サリオン）CC0 — `M:\VRCHAT\サリオン1.0.0\Thalion.fbx` / `Thalion.unitypackage`
- 調査方法: unitypackage を tar で一時ディレクトリに展開し、`.meta` / `.mat` / `.anim` / `.prefab` を標準ライブラリだけで読んだ。FBX はバイナリ（FBX 7400）を Python で直接パースして読んだ。Blender は起動していない。

---

## 0. 背景と、Thalion で実際に分かったこと

VRC 向けの CC0 アバターは、VRM ではなく FBX と unitypackage だけで配布されることが多い。現在の経路（ユーザーが FBX を手動でインポートしてから `vrm2gmod.convert_full` を実行）で Thalion を変換すると、次の3つが起きる。

| 症状 | 実データで確かめた原因 |
|---|---|
| MDL コンパイルが `Too many flex controllers, max 96` で失敗する | 直近の失敗出力 `GarrysMod\garrysmod\addons\[player]desime\compile\player_desime.qc` には `flex` 行が **130**、`flexcontroller` 行も **130** ある。中身は `mouth`×2、`eye`×2、`happy`×2 が重複し、区切り用のダミー（`-----mouth`→`mouth`、`-----MMD`→`mmd` など）まで flex になっている |
| 顔・頭・体系のマテリアル5つにテクスチャがつながらない | FBX 内の Video（埋め込みテクスチャの参照）は6つ（`acc.png` `boots.png` `hair.png` `jacket.png` `shirt.png` `skirt.png`）しかない。`マテリアル`〜`マテリアル.004`（Body / Eyes and Mouth / Face Accessories / Underwear / Face Skin）は FBX 側でテクスチャを参照していない。正しい対応は unitypackage 内の `.mat` にしか書かれていない |
| `conversion_log.txt` に `[8/8] MDLコンパイル ✗ 失敗` としか残らない | `convert_full.py` の `_compile()`（185〜241行）は studiomdl の出力を `self.report()` にだけ流し（239行 `log[-2000:]`）、`log_lines` に入れていない |

FBX の中身（パーサで確かめた値）:

- Model(Mesh) は15個: `Body`（シェイプキー151）、`Body Base`（19）、`Shirt`（4）、`Underwear Top`／`Underwear Bottom`（各3）、`Jacket`／`Necktie`／`Skirt`（各2）、ほかはシェイプキーなし
- 結合したあとのシェイプキーの和集合は **171個**（Body 151 ＋ Body Base 19 ＋ `nipple_on`）。依頼にあった「171個」と一致する
- 実際の QC の130個は、**Body の151個から、名前が全部日本語や記号で英数字が残らない21個を除いた数**と一致する。Body Base 由来の `breast_Big` や `Shrink_*` などは QC に入っていない。原因は次のどちらかで、実装のときに確かめる必要がある
  - (a) `_export_flex_vta()` が `flex_items` が空のときにしか再検出しない（`convert_full.py:79`）ので、結合前に検出した古い `flex_items` が残っていた
  - (b) 結合のときに、アクティブでないメッシュのシェイプキーが引き継がれなかった
- LimbNode は253本、Material は13個

---

## 1. unitypackage の読み方

### 1.1 形式

unitypackage は gzip で圧縮した tar。トップレベルに GUID（小文字の16進32桁）のディレクトリが並び、それぞれに次の3つが入っている。

```
<GUID>/pathname     … 1行目が "Assets/…" の UTF-8 パス（2行目以降に余計な行が付くことがあるので、1行目だけ使う）
<GUID>/asset.meta   … Unity YAML（importer 設定）
<GUID>/asset        … 実体（フォルダの場合は無い）
```

Thalion の実データ:

- エントリ数 104（`.png` 17、`.anim` 50、`.mat` 14、`.controller` 8、`.asset` 11、`.prefab` 2、`.shader` 1、`.fbx` 1）
- `pathname` は UTF-8 で日本語を含む。例: `085fb84daf3449a48b1d3d174c85f0c4` → `Assets/kani_language/Thalion/System/Menu/ギミック.asset`
- FBX は `dc5fedf70628e7045aac0965550b3a33` → `Assets/kani_language/Thalion/FBX/Thalion.fbx`（9,115,276 バイト）。配布 zip の外にある `Thalion.fbx` は 9,116,476 バイトで、**バイト単位では別のファイル**（→ 5.2 で扱う）

### 1.2 新規 `utils/unitypackage.py`（標準ライブラリのみ: `tarfile`, `re`, `json`, `os`）

```python
GUID_RE = re.compile(r"^[0-9a-f]{32}$")

class UnityPackage:
    """Read-only index over a .unitypackage (tar.gz). Never calls extractall."""
    def __init__(self, path, max_text_bytes=8 * 1024 * 1024): ...
    # guid -> {"pathname": str, "meta": str|None, "asset_member": TarInfo|None, "size": int}
    entries: dict[str, dict]
    def find_by_ext(self, ext) -> list[str]
    def find_by_pathname(self, pathname) -> str | None
    def read_text(self, guid) -> str          # .mat / .anim / .prefab / .meta（UTF-8）
    def extract_asset(self, guid, dest_dir) -> str   # png / fbx をファイルに書き出す
```

読み方:

1. `tarfile.open(path, "r:gz")` で開き、**1回目の走査**でメンバー名を `GUID/種類` に分ける。`pathname` と `asset.meta` はその場で読んでメモリに置く（小さい。Thalion の FBX の `.meta` でも2,648行）。`asset` は `TarInfo` だけ覚えておく
2. GUID ディレクトリ名は `GUID_RE` で確かめ、合わないものや `..`・絶対パスを含むメンバーは無視する（パストラバーサル対策）。`extractall` は使わない
3. テキストの asset（`.mat` `.anim` `.prefab` `.controller`）は、必要になったときに `tar.extractfile(member).read().decode("utf-8")` で読む。gzip のストリームはランダムアクセスが遅いので、**使う GUID を先に集め、2回目の走査でまとめて読む**（Thalion は16MBなので、2回走査しても1秒もかからない）
4. png や fbx は `extract_asset()` で、`compile/unity_src/<GUID><拡張子>` に **GUID を使った ASCII 名** で書き出す（日本語パスが studiomdl や VTF の処理に流れ込まないようにするため）。サイズの上限（たとえば1ファイル 256MB）を超えるものは書き出さない

### 1.3 YAML の簡易パース（PyYAML は使わない）

Unity YAML は `--- !u!21 &2100000` のようなタグ付きの複数文書で、一般の YAML パーサではそもそも読めない。そこで、**必要なキーだけを行単位で取り出す専用関数**を `utils/unity_yaml.py` に置く。

| 関数 | 取り出すもの | 方法 |
|---|---|---|
| `parse_external_objects(meta)` | `{FBXのマテリアル名: .matのGUID}` | `externalObjects:` 以下で `type: UnityEngine:Material` → `name:` → `second: {fileID: …, guid: X` の順に読む |
| `parse_human(meta)` | `[(boneName, humanName)]` | `humanDescription:` → `human:` 以下の `- boneName: A` と、その次の `humanName: B` |
| `parse_mat_texture(mat, prop="_MainTex")` | テクスチャの GUID（無ければ None） | `- _MainTex:` の次の行の `m_Texture: {fileID: N, guid: X, type: 3}`。`fileID: 0` なら未設定 |
| `parse_anim_blendshapes(anim)` | `[(path, shapeName)]` | `attribute: blendShape.<name>` と、その次の `path: <renderer>` |
| `parse_vrc_descriptor(prefab)` | viseme の名前15個と、まぶたのインデックス | `VisemeBlendShapes:` 以下の `- name`、`lipSync:`、`eyelidsBlendshapes: <16進>` |

スカラー値をデコードするときの注意:

- **ダブルクォートの文字列は `\uXXXX` エスケープ付きで出てくる**。Thalion の `.meta` には `name: "\u30DE\u30C6\u30EA\u30A2\u30EB.001"` とあり、これは `マテリアル.001`。`"` で始まる値は `json.loads(value)` でデコードする（標準ライブラリで正しく戻せる）
- シングルクォートの値は `value[1:-1].replace("''", "'")`
- `eyelidsBlendshapes` は int32 リトルエンディアンの16進文字列。Thalion は `22000000ffffffffffffffff` → `[34, -1, -1]`（34 = Body の34番目のシェイプキー = `eye_close`。0始まりで、Basis は数えない）

### 1.4 単体テスト（Blender なしで動く）

`tests/test_unitypackage.py` を新しく作り、素の `python -I` で実行できるようにする（`bpy` を import しない）。Thalion で確かめる期待値は次のとおり。

- `len(entries) == 104`
- `parse_external_objects` の件数は17。`"マテリアル.004" → bca9749ab6f551547aa3d7f02794c4ed`
- `parse_human` は53組
- `parse_anim_blendshapes` で集めた一意の名前は34個

---

## 2. マテリアルの解決

### 2.1 解決の連鎖（Thalion で確かめたもの）

```
Blender のマテリアル名（= FBX のマテリアル名）
  → FBX .meta externalObjects → .mat の GUID
  → .mat 内の _MainTex の guid → pathname（png）
  → extract_asset() → bpy.data.images.load() → Principled BSDF の Base Color につなぐ
```

| FBX のマテリアル名 | .mat（GUID） | _MainTex → png | FBX 内のテクスチャ |
|---|---|---|---|
| `マテリアル` | Body.mat（92798f6f…） | `Texture/Body.png` | **なし** |
| `マテリアル.001` | Eyes and Mouth.mat（10d82de1…） | `Texture/face.png` | **なし** |
| `マテリアル.002` | Face Accessories.mat（ac89e007…） | `Texture/faceacc.png` | **なし** |
| `マテリアル.003` | Underwear.mat（b6f498da…） | `Texture/skirt.png` | **なし** |
| `マテリアル.004` | Face Skin.mat（bca9749a…） | `Texture/head.png` | **なし** |
| `マテリアル.005` | Boots.mat（ad875e71…） | `Texture/boots.png` | boots.png |
| `マテリアル.006` | Halo.mat（78175ede…） | `Texture/acc.png` | （afk メッシュ） |
| `Hair` | Hair.mat | `Texture/hair.png` | hair.png |
| `acc` | Halo.mat | `Texture/acc.png` | acc.png |
| `jacket` / `nectie` / `shirt` / `skirt` | Jacket / Necktie / Shirt / Skirt.mat | jacket / acc / shirt / skirt.png | あり |
| （`Body and Halter`, `boots`, `tripo_mat_2b5d6326`） | externalObjects にはあるが、この FBX のマテリアルではない | — | — |

- 太字の5つが、報告された「つながらない5マテリアル」にあたる。.mat 経由ならすべて png まで解決できる
- .mat のシェーダー GUID: `efa77a80ca0344749b4f19fdd5891cbe`（11個）、`3b4aa19949601f046a20ca8bdaee929f`（Eyes and Mouth）、`3c79b10c7e0b2784aaa4c2f8dd17d55e`（Face Accessories）、`00795bf598b44dc4e9bd363348e77085`（Hair FakeShadow）。いずれも lilToon のバリアントと思われるが、シェーダー本体はパッケージに入っていないので確かめられない。**シェーダーの種類では分岐させず、`_MainTex` だけを見る**
- `Hair FakeShadow.mat` は `_MainTex` が未設定（`fileID: 0`）。prefab の override（`m_Materials.Array.data[1]`）でしか使われないので、FBX のマテリアルとしては出てこない（＝対象外）

### 2.2 名前照合の注意

- Blender は、同名のマテリアルが .blend に既にあると、インポート時に `.001` を付けてリネームする。Thalion は元の名前が `マテリアル.001` 形式なので、**サフィックスを取って照合する方式は使えない**（取り違える）
  → インポートの前後で `set(bpy.data.materials)` の差分をとり、**新しく作られたマテリアルだけ**を対象にする。照合は「完全一致 → 一致しなければ警告」とし、推測では埋めない
- フォールバックの順: ① .mat → png（パッケージ内）、② FBX と同じフォルダの `Texture/<pngのbasename>`（Thalion には `M:\VRCHAT\サリオン1.0.0\Texture\head.png` などがある）、③ 解決できなければ警告し、既存の単色フォールバック（`material_convert.py:172〜196`）に任せる

### 2.3 変更する場所

- **新規 `utils/unity_material.py`**: `apply_unity_textures(new_materials, pkg, fbx_meta, fallback_dir) -> (linked: list, warnings: list)`
  - 対象マテリアルの node tree の中で Principled BSDF を探し（無ければ作り）、`Base Color` に TEX_IMAGE ノードをつなぐ。既に画像がつながっているときは上書きせず、パッケージ側の png と basename が違う場合だけ警告する
  - Alpha は今回は扱わない（`material_convert._detect_alpha_mode` に任せる）
- **`operators/convert_full.py` Step 0（597〜603行）の直後**に Step 0.5 を足す: シーンに Unity 情報（5.1 の `vrm2gmod_unity`）があれば `apply_unity_textures` を呼ぶ。`disable_vrm_mtoon_materials()` のあとに置くのは、Principled に統一されてからつなぐため
- 既存の `material_convert.py:205〜213` は Principled の `Base Color` からテクスチャを拾うので、**変更は要らない**
- 警告の形式（conversion_log に残す。5.3 参照）:
  ```
  [0.5] Unityマテリアル解決 ✓ (13個中 13個接続)
    マテリアル.004 → Face Skin.mat → head.png
  [0.5] Unityマテリアル解決 ⚠ 未接続: 'Foo'（externalObjects に無い）
  ```

---

## 3. ボーンの対応付け（humanDescription.human）

### 3.1 Thalion の実データ（53本）

- 体幹・四肢・目（23本）は `boneName == humanName`: `Hips, Spine, Chest, Neck, Head, Left/RightShoulder, Left/RightUpperArm, Left/RightLowerArm, Left/RightHand, Left/RightUpperLeg, Left/RightLowerLeg, Left/RightFoot, Left/RightToes, Left/RightEye`
- 指（30本）は名前が違う: `Thumb Proximal.L` → `Left Thumb Proximal`、`Little Distal.R` → `Right Little Distal` など
- `UpperChest` と `Jaw` は無い。`.meta` 内は `avatarSetup: 1`、`animationType: 3`（Humanoid）

**今のパターン推測（`bone_utils._guess_vrm_bones`）では指の30本が拾えない**。`_unity_mecanim_patterns()`（`bone_utils.py:489〜562`）の指の項目は `LeftThumb1` 形式だけで、`Thumb Proximal.L` 形式はどのパターンセットにも無い（grep で確認済み）。humanDescription を使えば、53本すべてが名前を推測せずに決まる。

### 3.2 humanName → 内部キーの変換

アドオンの内部キーは VRM 0.x 風の camelCase（`data/bone_mapping.py` の `VRM_TO_VALVEBIPED`。指は `leftThumbProximal / Intermediate / Distal`）。Unity の humanName と同じ体系なので、**機械的に変換できる**。

```python
def unity_human_to_key(human_name: str) -> str:
    # "Left Thumb Proximal" -> "leftThumbProximal", "LeftUpperLeg" -> "leftUpperLeg", "Jaw" -> "jaw"
    s = human_name.replace(" ", "")
    return s[0].lower() + s[1:]
```

- 注意: VRM 1.0 の `thumbMetacarpal / Proximal / Distal` とは1段ずれている。ただし内部キーは VRM0 体系なので、ずらす必要はない（`bone_mapping.py:44〜46` を参照）
- 変換したキーが `VRM_TO_VALVEBIPED` に無い場合（たとえば将来出てくる `LeftUpperLeg` 以外の綴り）は、警告してから捨てる

### 3.3 変更する場所

- **新規 `utils/unity_humanoid.py`**: `build_mapping_from_human(pairs, armature) -> dict[key, blender_bone_name]`
  - boneName が `armature.data.bones` に無いときは、Blender の FBX インポーターがリネームした可能性（63文字で切り詰め、`.001` 付与）を考えて、`_strip_blender_suffix`（`bone_utils.py:296`）を逆向きに使って1回だけ照合する
  - 結果は JSON にして `armature.data["vrm2gmod_unity_human"]` に保存する（.blend に残るので、再出力（ReExport）や再変換でも使える）
- **`utils/bone_utils.py:get_vrm_humanoid_mapping()`（18〜51行）**: Step 1（30〜39行）の `vrm_addon_extension` を見る分岐の**前に**、`armature.data.get("vrm2gmod_unity_human")` があればそれを `vrm_mapping` の初期値にする。stale の除去（37〜39行）と、Step 2 のパターン推測での補完は、今のまま共通で使う
- **`operators/bone_remap.py:59〜66`**: 今は「`vrm_addon_extension` が無い → パターン推測だという WARNING」を出している。ここに Unity の分岐を足し、`Unity humanoidマッピング検出: 53ボーン` という INFO にする

---

## 4. 表情（flex）を96個以内に収める

### 4.1 今のパイプラインの問題（コードと実データ）

1. `mesh_prepare._clean_shape_keys()`（`mesh_prepare.py:237〜243`）がシェイプキー名から `_` を消す。そのため .anim の `blendShape.eye_close_R` と、メッシュ上の `eyecloseR` が直接は一致しない
2. `flex_mapping.auto_assign_all()`（`flex_mapping.py:210〜228`）は、名前を変換できないもの以外をすべて CUSTOM で有効にし、**上限も優先度も見ない**
3. `sanitize_flex_name()`（147〜160行）は記号を `_` にしてから両端を削るので、`-----eye` と `eye_><` がどちらも `eye` に、`-----mouth` と `mouth_^` がどちらも `mouth` になる。`JAPANESE_TO_FLEX` では `笑い` と `にこり` がどちらも `happy` になる。**重複を取り除く処理がどこにも無い**
4. `qc_generate._generate_qc()`（`qc_generate.py:79〜129`）と `smd_export.write_flex_vta()`（`smd_export.py:386〜396`）が、`flex_items` からそれぞれ別にリストを作っている。VTA の側だけが「メッシュに実在するか」で絞り込むので、件数がずれる可能性がある
5. `flex_detect.py:101〜104` と `flex_detect.py:162〜165` は96個を超えても警告するだけ

今のロジックを Thalion の171個にそのまま当てた机上シミュレーション（`flex_mapping.py` を直接 import した）: 有効150、一意147、重複は `mouth` `eye` `happy`。どちらにしても96を大きく超える。

### 4.2 優先度の付け方（新規 `utils/flex_select.py`）

入力: 結合後のメッシュの `key_blocks`、Unity からの手がかり（viseme / まぶた / .anim 参照）。出力: `flex_items` の `flex_target` / `custom_flex_name` を書き換える（落としたものは `'NONE'` にする）。

| 優先度 | 対象 | Thalion での中身 |
|---|---|---|
| 0 | VRC の viseme（`VisemeBlendShapes` の 10:aa, 11:E, 12:ih, 13:oh, 14:ou）と、まぶた（`eyelidsBlendshapes[0]`）→ 標準の flex 名 | `aa←mouth_a`, `ee←mouth_e`, `ih←mouth_i`, `oh←mouth_o`, `ou←mouth_u`, `blink←eye_close`（6個）。sil は `-----mouth`（区切り）なので除く |
| 1 | `.anim` の `blendShape.*` が参照しているもの（FX レイヤーで実際に使われている表情） | 34種類のうち、優先度0と重なる `mouth_o` を除いた33個（`eye_><`, `eye_anger`, `eye_close_R`, … `option_tear`, `breast_Big`）。参照の内訳: path `Body` 1,320件、`Body Base`／`Jacket`／`Necktie`／`Shirt` 各2件（`Bust Size.anim` の `breast_Big`） |
| 2 | 既存の `get_flex_target()` で標準名になるもの（MMD 名など） | `笑い→happy`, `ウィンク→blink_right`, `ウィンク右→blink_left`, `なごみ→relaxed`, `びっくり→surprised`, `真面目→neutral`, `困る→sad`, `怒り→angry`（8個） |
| 3 | 残り（FBX 内の並び順） | 88個 |
| 除外 | 区切り（`^-{2,}`）、英数字が残らない名前、flex 名の重複 | 区切り8個（`-----mouth` `-----eye` `-----eyebrow` `-----option----` `-----Face` `-----MMD` `-----body` `-----Shrink`）、英数字が残らない21個（`じと目` `星目` `ん` `▲` `ω` など）、重複7個（`まばたき`→blink、`あいうえお`→aa〜oh、`にこり`→happy。どれも上位の優先度が先に取っている） |

Thalion での結果（同じシミュレーションで確かめた）: 候補135個 → 上位96個を採用（優先度0: 6、1: 33、2: 8、3: 49）。**39個を間引いて警告**する。間引かれるのは `eyebrow_up_L/R`, `eyebrow_down_L/R`, `eyebrow_sharp`, `eye_option_del/dark`, `option_*2` 系, `face_*` 系, `breast_Flat`, `body_loli`, `bote`, `bote2`, `Shrink_*`（12個）, `nipple_on` など。FX で使われる表情と口パクはすべて残る。

### 4.3 名前の照合と重複の取り除き

- **照合キー**: `.anim`／viseme の名前と `key_blocks` の名前を、どちらも `name.replace("_", "")` に正規化して比べる（`_clean_shape_keys` のあとでも合うようにするため）。Thalion では、正規化して衝突する組み合わせは無いことを確かめた（例: `mouth_:I`→`mouth:I` と `mouth_i`→`mouthi` は別のキーになる）
- **まぶたのインデックス**は、結合前の `Body` の並び順に対する番号なので、**FBX をインポートした直後（結合前）に名前へ変換して保存する**（5.1）。結合後に番号で引いてはいけない
- **flex 名を決める**:
  1. 標準名（優先度0・2）はそのまま
  2. CUSTOM は **アンダースコアを消す前の元の名前**に `sanitize_flex_name` をかける（`eye_close_R` → `eye_close_r`。今の QC の `eyecloser` より読みやすい）
  3. 記号だけが落ちて意味が消える名前（`eye_><`→`eye`、`mouth_^`→`mouth`）は、記号の置き換え表（`> → gt`, `< → lt`, `^ → hat`, `: → ""`, `8 → 8` など）を先に通して `eye_gtlt` / `mouth_hat` にする
  4. それでもぶつかる場合は、後から来た方に `_2`, `_3` を付ける
- **上限**: `GMOD_FLEX_LIMIT = 96`（`flex_mapping.py:104`）を使う。超えた分は優先度が低い順、同じ優先度なら並び順の後ろから落とす。落とした名前は conversion_log に全部書き出す

### 4.4 変更する場所

- **新規 `utils/flex_select.py`**: `select_flex(flex_items, key_blocks, hints, limit=96) -> report`（重複の取り除き、上限、優先度。bpy への依存は `flex_items` を書き換える部分だけ）
- **`operators/convert_full.py:_export_flex_vta()`（72〜130行）**: `flex_items` が空かどうかに関係なく、**Unity の手がかりがあるときは毎回 `detect_shape_keys` を実行し直してから** `select_flex()` を呼ぶ（4.1 の (a) の stale 対策）。手がかりが無い（VRM 経路の）ときも、`auto_assign_all` のあとに `select_flex(hints=None)` を通して、重複の取り除きと上限だけはかける
- **`operators/qc_generate.py:79〜90`**: 防御として、`flex_names` を順序を保ったまま重複除去し、96個で打ち切る。打ち切ったら `self.report({'WARNING'})` を出す。`write_flex_vta` も同じ関数（`flex_select.enabled_pairs(flex_items, key_blocks)`）でリストを作り、**QC と VTA の並びを1か所で決める**ようにする（`smd_export.py:386〜419` の収集処理を置き換える）
- **`ui/panel_flex.py`**: 優先度（viseme / anim / 標準 / その他）を小さなラベルで表示し、96個を超えているときは赤字で件数を表示する（任意）

---

## 5. 既存のパイプラインのどこに差し込むか

### 5.1 新しいオペレーター `operators/import_unity.py`

`VRM2GMOD_OT_ImportUnityPackage`（`vrm2gmod.import_unitypackage`）

1. 入力: `unitypackage_path`（必須）、`fbx_path`（任意）
2. `UnityPackage` を開き、`.fbx` の GUID を見つける（複数あるときは、Humanoid の `.meta`（`animationType: 3`）を持つものを優先し、ほかは選択肢として出す）
3. FBX を決める: `fbx_path` が空なら、**パッケージ内の FBX** を `compile/unity_src/<guid>.fbx` に書き出してそれを使う（`.meta` と確実に対応する）。外部の FBX が指定されたときは、インポートしたあとに「FBX のマテリアル名の集合 ⊆ externalObjects の名前」と「humanDescription の boneName がすべて存在するか」を確かめ、ずれていれば警告する（Thalion の外部 FBX とパッケージ内の FBX はサイズが 1,200 バイト違う）
4. インポートする前に `bpy.data.materials` と `bpy.data.objects` の集合を記録し、`bpy.ops.import_scene.fbx(filepath=…)` を実行する（GPU は使わない。`globalScale 0.5813903` は Unity 側の設定なので無視する。身長は `mesh_prepare._scale_model` が合わせる）
5. 結合前の時点で次の手がかりを集め、`scene["vrm2gmod_unity"]` に JSON で保存する
   ```json
   {"package": "...Thalion.unitypackage", "fbx_guid": "dc5fedf7...",
    "materials": {"マテリアル.004": {"mat": "Face Skin", "tex_guid": "00bed1b1...", "png": "Texture/head.png"}, ...},
    "visemes": {"aa": "mouth_a", "ee": "mouth_e", "ih": "mouth_i", "oh": "mouth_o", "ou": "mouth_u"},
    "eyelids": {"blink": "eye_close"},
    "anim_shapes": ["eye_><", "eye_anger", ...],
    "warnings": []}
   ```
   humanDescription は `armature.data["vrm2gmod_unity_human"]` に保存する（3.3）
6. マテリアルの解決（2章）は、インポートした直後にここで1回実行する（ユーザーがインポートした段階で色を確認できるようにするため）。ConvertFull の Step 0.5 は、手がかりが残っていればもう一度実行する（冪等）

あわせて変える場所:

- `__init__.py`: `operators.import_unity` を register / unregister に加える
- `ui/panel_main.py` のプロパティクラス（`output_path` 253行付近）に `unitypackage_path: StringProperty(subtype='FILE_PATH')` と `unity_fbx_path: StringProperty(subtype='FILE_PATH')` を足す。`ui/panel_paths.py` に「Unityパッケージから読み込み」ボタンを置く
- `batch_convert.py` に `--unitypackage` 引数を足す（後回しでよい）

### 5.2 `operators/convert_full.py` での差し込み位置

```
execute()
  Step 0   disable_vrm_mtoon_materials()                  … 597〜603行（そのまま）
  Step 0.5 [新] Unity の手がかりがあればマテリアル解決          … 603行の直後
  save_before_convert                                      … 630〜637行
  Step 1   bpy.ops.vrm2gmod.bone_remap()                   … 672行（内部で get_vrm_humanoid_mapping が Unity マップを使う）
  Step 2   bpy.ops.vrm2gmod.mesh_prepare()                 … 679行（そのまま。_clean_shape_keys は 4.3 の正規化で吸収する）
  Step 2.5 apply_a_pose                                    … 703〜712行
  flex 自動有効化                                           … 725〜731行（そのまま）
  _run_export_pipeline()
    Step 3.5 _export_flex_vta()  [変更] 再検出 → select_flex()  … 72〜130行
    Step 7   qc_generate          [変更] 重複除去と96個上限の防御 … qc_generate.py:79〜90
    Step 8   _compile()           [変更] ERROR 行をログへ        … 6章
```

### 5.3 conversion_log に Step 0〜2.5 も残す

今の `log_lines` は `_run_export_pipeline()` の中（336行）で作られるので、Step 0〜2.5 の結果がログに残らない。

- `execute()` の先頭で `self._pre_log = []` を作り、Step 0.5 と Step 1 の結果（Unity マップ53本、マテリアル13個のうち何個つながったか、警告）をそこに積む
- `_run_export_pipeline()` の 336行で `log_lines = list(getattr(self, "_pre_log", []))` として引き継ぐ
- flex の選択結果も `log_lines` に入れる。Thalion なら次のようになる想定
  ```
    Flex選択: 候補135 → 採用96 (viseme 6 / anim 33 / 標準 8 / その他 49)
    Flex間引き(39): eyebrow_up_L, eyebrow_up_R, ..., nipple_on
    Flex除外: 区切り8, 名前変換不可21, 重複7
  ```

---

## 6. studiomdl の `ERROR:` 行を conversion_log.txt に残す

### 6.1 今の状態

- `utils/studiomdl_compile.py:compile_model()`（53〜111行）は `(success, output)` を返す。失敗したときは `_analyze_errors()` の日本語ヒントを `output` に足している（97〜104行）
- `operators/convert_full.py:_compile()`（185〜241行）は `output` を `self.report({'WARNING'}, …log[-2000:])` に出すだけで、戻り値は `success` だけ。そのため `_run_export_pipeline()` の Step 8（435〜440行）は `✗ 失敗` としか書けない
- `_ERROR_PATTERNS`（11〜34行）に flex 上限のパターンが無い

### 6.2 改修案

**`utils/studiomdl_compile.py`**

```python
_ERROR_LINE_RE = re.compile(r"^\s*(ERROR|Error)\s*:?(.*)$")

def extract_error_lines(output: str, limit: int = 20) -> list[str]:
    """Return studiomdl 'ERROR:' lines (deduplicated, in order)."""
    seen, lines = set(), []
    for raw in output.splitlines():
        if _ERROR_LINE_RE.match(raw) and raw.strip() not in seen:
            seen.add(raw.strip())
            lines.append(raw.strip())
            if len(lines) >= limit:
                break
    return lines
```

- `_ERROR_PATTERNS` に次を足す:
  `(r"too many flex controllers", "flexコントローラーが上限(96)を超えています。表情パネルで有効なShape Keyを減らしてください")`
- `compile_model()` の戻り値は互換性のため `(success, output)` のままにする。呼ぶ側が `extract_error_lines(output)` を使う
- `ERROR:` 行が無く、出力の最後の数行にしか情報が無いことがあるので、`extract_error_lines` が空なら `output.splitlines()[-10:]` を代わりに使う

**`operators/convert_full.py`**

- `_compile()` は、239行の `report` の前に `self._last_compile_output = log` を入れる。戻り値の形は変えない（torso のコンパイル 472行でも同じ方法が使える）
- `_run_export_pipeline()` の Step 8 の失敗分岐（435〜440行）に次を足す
  ```python
  out = getattr(self, "_last_compile_output", "")
  for line in extract_error_lines(out) or out.splitlines()[-10:]:
      log_lines.append(f"  studiomdl: {line}")
  for hint in _analyze_errors(out):        # 公開名 analyze_errors にリネームして import
      log_lines.append(f"  → {hint}")
  ```
- 出力の全文は `compile/studiomdl_output.txt` に保存し、conversion_log の末尾に `  詳細: studiomdl_output.txt` と書く（`_write_log` と同じく、書けなくても止めない）
- torso のコンパイルが失敗したとき（479行）も、同じ処理で `studiomdl(torso):` という接頭辞を付けて書く

Thalion で想定される conversion_log の出力:

```
[8/8] MDLコンパイル ✗ 失敗
  studiomdl: ERROR: Too many flex controllers, max 96
  → flexコントローラーが上限(96)を超えています。表情パネルで有効なShape Keyを減らしてください
  詳細: studiomdl_output.txt
```

（4章を実装すれば、このエラー自体はもう出なくなる。6章は、それ以外の失敗の原因を追えるようにするためのもの）

---

## 7. 実装の順序と確認方法

1. **6章**（ログの改修）。小さくて独立しているので、ほかの作業の確認にもすぐ使える
2. **1章**の `utils/unitypackage.py` / `utils/unity_yaml.py` と、`tests/test_unitypackage.py`（Blender 不要。1.4 の期待値で確かめる）
3. **4章**の `utils/flex_select.py`。シェイプキー名のリストを入力にした純粋関数として書き、Thalion で「候補135 → 96、優先度0〜2の47個がすべて残る」ことをテストで確かめる
4. **3章**のボーン対応（`get_vrm_humanoid_mapping` の分岐を1つ足す）
5. **2章・5章**のオペレーターと UI。最後に Blender で Thalion を通しで変換する（GPU が空いているときに実行する）

受け入れ条件（Thalion）:

- 5マテリアル（`マテリアル`〜`.004`）が Body / face / faceacc / skirt / head の png につながり、VMT が単色にならない
- `bone_remap` が「Unity humanoid マッピング 53本」で動き、指の30本が ValveBiped の Finger 系にリネームされる
- QC の `flexcontroller` が96個以下で重複が無い。`aa ee ih oh ou blink` と .anim 参照の33個が含まれる
- MDL のコンパイルが成功する。失敗したときは conversion_log に `studiomdl: ERROR: …` 行が残る

## 付録: 調査に使ったもの

- unitypackage の展開先（読み取り専用の調査用で、リポジトリの外）: スクラッチパッドの `thalion_pkg/`
- 調査用のスクリプト（リポジトリの外）: `list_pkg.py`（pathname の一覧）、`analyze.py`（meta / mat / anim / prefab と FBX バイナリの解析）、`sim_flex.py`（今のロジックの再現）、`sim_select.py`（4章の優先度選択の机上シミュレーション）

# 04. GMod プレイヤーモデルの技術情報

変換を改良・診断する AI のための背景知識。CLI を使うだけなら読まなくてよい。

## 出力されるアドオンの構成

```
<addons>/vrm2gmod_<name>/
 ├─ models/player/<name>/<name>.mdl  .vvd  .dx90.vtx  .dx80.vtx  .phy   （.sw.vtx は出ないことがある）
 ├─ materials/models/player/<name>/<name>_a.vmt  _a.vtf ...   （マテリアルは連番名）
 ├─ lua/autorun/<name>_playermodel.lua                       （一覧への登録）
 └─ compile/   ← GMod は読まない。再変換の材料（.qc .smd .vta .blend ログ）
      └─ unity_src/   unitypackage から取り出した FBX とテクスチャ（GUID 名）。再変換で使うので消さない
```

登録用 Lua の中身:
```lua
player_manager.AddValidModel("<name>", "models/player/<name>/<name>.mdl")
list.Set("PlayerOptionsModel", "<name>", "models/player/<name>/<name>.mdl")
if SERVER then util.PrecacheModel("models/player/<name>/<name>.mdl") end
```

**ファイルの優先順位**: GMod は `garrysmod/models/...` に直接置かれたファイルを、addons の中身より優先する。studiomdl は一度そこに書き出すので、アドオンは書き出し後にアドオン側へ**移動**している（コピーだと、同名の別アドオンを上書きして見える）。

## 変換の流れ（`vrm2gmod.convert_full`）

| 段階 | 内容 |
|---|---|
| 0 | MToon / lilToon / MMD の特殊なマテリアルを Principled BSDF に変換。Unity 経由なら .mat のテクスチャを接続し直す |
| 1 ボーンリマップ | 人型の骨を ValveBiped 名に付け替える。対応元の優先順位: Unity humanoid（.meta）→ VRM の humanoid → 名前のパターン推測。揺れもの（髪・スカート・PhysBone）の骨は消し、ウェイトを親に移す |
| 2 メッシュ準備 | 骨に付いたメッシュを1つに結合、ウェイトを1頂点3ボーン以内に、三角形化、Source の単位（1m = 39.37 unit）へ拡大 |
| 2.5 A ポーズ | 腕の向きを male_07（HL2 の市民）と同じ A ポーズにして、メッシュに焼き込む |
| 3 SMD / VTA | 本体の SMD と、表情（flex）用の VTA を書き出す |
| 4 Proportion Trick | `reference.smd`（male_07 の骨格）と `proportions.smd`（このモデルの骨格）を書き出す。腕の開き補正もここ |
| 5 マテリアル | テクスチャを VTF（非圧縮 BGRA8888）に変換し、VMT（VertexLitGeneric）を書く。既定は元の解像度のまま（上限 4096px、失敗したときだけ縮小） |
| 6 物理 | 骨ごとの箱で `physics.smd`（ラグドールの当たり判定）を作る |
| 7 QC | `$model`/flex、`$attachment`、`$bonemerge`、`$ikchain`、`$includemodel`（アニメーション）、ヒットボックス、`$collisionjoints` |
| 8 コンパイル | `studiomdl.exe -game <garrysmod> -nop4 <name>.qc` |

変換済み .blend の再出力（`vrm2gmod.re_export`）は 3〜8 だけを行う。

## 処理方式（`pipeline_version`）

- `legacy_v020/` に、公開版 v0.2.0 の変換処理（operators / utils / data）を**そのまま**入れてある。`tools/make_legacy.py` が `dist/VRM2GmodPlayermodel-v0.2.0.zip` から生成する（手で編集しない）。オペレーター名だけ `vrm2gmod_legacy.*` に変えてある
- `vrm2gmod.convert_full` / `re_export` は、最初に方式を決め、従来方式なら `vrm2gmod_legacy.*` に丸ごと任せる
- `AUTO`（既定）: 新規の変換は新方式。再出力は、シーンの `vrm2gmod_pipeline`（変換時に記録）に従う。記録がなければ v0.2.0 以前の .blend とみなして従来方式。ただし 2026-12-11〜12 に新方式で再出力した .blend（記録の導入前）は、腕の開き角が保存されているので新方式
- 理由: 完成済みのモデルを再出力したとき、腕の補正や表情の選び直しが勝手にかかって見た目が変わった（chaba、K-033）。配布するツールとして「完成済みの .blend の再出力は、作ったときと同じ結果」を既定にする

## ValveBiped とアニメーション

- GMod のプレイヤーモデルは**自分のアニメーションを持たない**。`$includemodel "humans/female_shared.mdl"`（女性）や `m_anm.mdl` 系（男性）で、ゲーム内のアニメーションを借りる
- 借りたアニメーションは **ValveBiped の骨名**（`ValveBiped.Bip01_Pelvis`, `..._L_UpperArm` など）に対して書かれている。骨名が合わないと動かない
- 最低限必要な骨: Pelvis, Spine 系, Neck1, Head1, 左右の Clavicle / UpperArm / Forearm / Hand / Thigh / Calf / Foot。指は Finger0〜4（各3関節）

## Proportion Trick

- HL2 のアニメーションは male_07 の体型用。そのまま使うと、手足の長さが違うモデルで破綻する
- `$animation a_proportions "proportions" subtract a_reference 0` と `$sequence proportions ... predelta autoplay` で、「このモデルの骨格 − male_07 の骨格」の差分を、全アニメーションに常に足す
- 差分に**回転**を入れると、全アニメーションの関節の角度が変わる。これを使って、上腕を骨のローカル Z 軸まわりに +δ 回すと、全アニメーションで腕が δ だけ外に開く（左右とも同じ符号。ローカル Y 軸だと腕が前に回ってしまい失敗）

## 腕の開き補正（`utils/arm_clearance.py`）

- 原因: アニメーションは細身の male_07 と同じ角度で腕を下ろすので、チビ体型・大きい袖・ジャケットだと腕が胴体に埋まる
- 測定: Blender 内で腕を水平から 80° 下ろし、腕の測定点が胴体の面より内側にある割合を、開き角 2.5° ごとに数える（肩の付け根は除く）
- 採用: めり込み率が 3% 以下、または「最小値＋2ポイント以内」になる最初の角度に 2.5° 足す（上限 25°）
- 方式（`arm_spread_mode`）
  | 方式 | 測定点 | 位置づけ |
  |---|---|---|
  | `TYPE_A`（既定） | 腕の頂点 | **固定**。2026-12-11 に GMod で確認した約20体はこの方式。挙動を変えてはいけない（改良は新しい TYPE として足す） |
  | `TYPE_B` | 腕の表面に面積比例でばらまいた点 | ローポリの腕を正しく測れる。試験中 |
  | `MANUAL` | — | 角度を直接指定 |
  | `OFF` | — | 補正なし |
- 変換済み .blend には方式と角度が保存される。再出力ではそれを引き継ぐので、見た目が変わらない
- 実績: Thalion 22.5°、Akane 15°、ローブの Lulu 10°、Luming 25°、usaginikuv2 20° など。GMod 内で、走る・武器を持つ動作で埋まらないことを確認済み
- 既知の限界: 腕が長く体が細いモデル（nanairo）は、実際のアニメで手が太ももに届くため、TYPE_A では小さく出る（5°）→ `MANUAL` で 12.5° 程度を指定する

## 表情（flex）

- **flex コントローラーは最大 96 個**。超えると studiomdl が `Too many flex controllers, max 96` で止まる
- 同じ名前の flex が2つあっても止まらないが、表情がおかしくなる
- 選び方（`utils/flex_select.py`）: ① VRC の口パク・まばたき（`aa ee ih oh ou blink`）→ ② アバターの FX アニメが実際に動かす表情 → ③ 標準名（happy, angry, MMD 名など）→ ④ その他。同じ順位では、顔の表情を体型調整（Shrink, breast, bote など）より先に、名前順に。区切り用のダミー（`-----mouth`, `-MMD-`）は除外
- flex 名は ASCII だけ。日本語名はかなをローマ字に、記号を単語にする（`じと目`→`jito_ce60`、`にっこり`→`nikkori`、`ω`→`w`）。漢字だけの名前は `jp_<4桁の16進>`（元の名前から決まるので、毎回同じになる）
- 手で選んだ表情が保存されている .blend では、それを尊重する

## unitypackage から取り出す情報（`utils/unity_hints.py`）

| 情報 | 場所 |
|---|---|
| マテリアル → テクスチャ | FBX の `.meta` の `externalObjects`（FBX のマテリアル名 → .mat の GUID）→ .mat の `_MainTex` の GUID → png |
| ボーン対応 | FBX の `.meta` の `humanDescription.human`（boneName ↔ humanName）。`Left Thumb Proximal` → `leftThumbProximal` |
| 口パク・まばたき | prefab の VRC Avatar Descriptor（`VisemeBlendShapes`, `eyelidsBlendshapes` = 16進の int32） |
| 使われている表情 | `.anim` の `blendShape.<名前>` のカーブのうち、値が 0 より大きいもの |
| ギミック | `.anim` の `m_IsActive` で ON/OFF されるオブジェクトのうち、アーマチュアに付いていないもの（AFK 看板など）は除外。付いているもの（着せ替え服）は残す |

## Source エンジンの主な制限

| 項目 | 上限 / 注意 |
|---|---|
| flex コントローラー | 96 |
| ボーン | 128 |
| 1モデルの頂点 | 約 65535（超えると `too many verts`） |
| マテリアル名・パス | ASCII。日本語のパスは避ける（このアドオンは連番名にしている） |
| テクスチャ | VTF。2 のべき乗が望ましい |

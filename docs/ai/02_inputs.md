# 02. 入力ファイルの見分け方と選び方

利用者が「◎◎ のモデル」と言ったとき、まずそのモデルのフォルダ（または配布 ZIP の展開先）を調べ、次の優先順位で入力を1つ選ぶ。

## 優先順位

| 順位 | 入力 | 理由 |
|---|---|---|
| 1 | 利用者が以前この変換で作った `.../addons/<x>/compile/<name>.blend` | 変換済みなら再出力になり、前回の手作業（表情の選択など）を引き継ぐ。形状は前回と一致する |
| 2 | `.unitypackage`（VRChat 向け配布物） | FBX＋マテリアル（.mat）＋Humanoid のボーン対応＋口パク・まばたき＋表情アニメが入っている。FBX 単体より結果が良い |
| 3 | `.vrm` | ボーン対応と表情が規格で決まっている。要 VRM アドオン |
| 4 | `.blend`（作者が配布した編集用） | 中身次第。ボーンが人型なら変換できる |
| 5 | `.fbx` / `.glb` | テクスチャがつながらない・表情の手がかりが無いことがある。最後の手段 |
| — | `.pmx` / `.pmd`（MMD） | **非対応**。同じフォルダに他の形式があればそちらを使う。PMX しか無い場合は、利用者に MMD 用アドオン（mmd_tools）で .blend にしてもらってから入力にする |

### 例外: VRChat 用ではない unitypackage
unitypackage には VRChat 用（VRC Avatar Descriptor 付き）と、UniVRM / Cluster など別用途のものがある。VRChat 用でないパッケージでは、口パク・まばたきの情報が取れない。
- 見分け方: 変換後の `report.warnings` に「VRC Avatar Descriptor付きのprefabが見つかりません」が出る（ログには `まばたき: None`）。事前に知りたければ `tar -tzf x.unitypackage` の pathname に `UniGLTF` `VRM` があり、`VRCSDK` 系が無い
- 対処: **同じフォルダに `.vrm` があれば、`.vrm` でも変換して結果を比べる**（別の `--output` と `--name` で）。`report.flex` の「viseme/まばたき」の数が多い方を利用者に勧める

## VRChat 向け配布物の典型的な構成

```
<モデル名>_v1.0.zip
 ├─ <モデル名>.unitypackage      ← これを --input に使う
 ├─ FBX/ <モデル名>.fbx           （Blender 編集用。unitypackage 内の FBX とバイト単位で違うことがある）
 ├─ Texture/ または TEX/ *.png
 ├─ blend/ *.blend               （無いことも多い）
 ├─ VRM/ *.vrm                   （あれば候補3）
 └─ README.txt / 利用規約         ← 必ず読む（06_rules.md）
```
- README・利用規約が無い配布物もある（例: ずんだもんのように、規約が公式サイトにあるキャラクター）。その場合は「規約ファイルが見つからなかった」ことと、確認すべき場所（配布ページ・公式サイト）を利用者に伝える

- unitypackage が複数あるときは、本体（モデル名が付いた大きいもの）を選ぶ。「texture更新パッチ」「kisekae menu patch」のような小さい追加パッチは入力にしない
- 1つの unitypackage に FBX が複数ある（PC / Quest / Fall 版など）場合は、CLI が「Humanoid → Quest 系でない → サイズ最大」の順で自動で選ぶ。違う FBX を使いたいときは `--fbx` で指定する
- ZIP は、専用の空フォルダに展開してから使う

## 判別のヒント

| 見分けたいこと | 方法 |
|---|---|
| unitypackage の中身 | gzip の tar。`tar -tzf x.unitypackage` で `<GUID>/pathname` が並ぶ。pathname の1行目が `Assets/...` のパス |
| .blend が変換済みか | ボーン名が `ValveBiped.Bip01_Pelvis` などになっていれば変換済み（CLI が自動で判別する） |
| VRM のバージョン | CLI では区別不要（VRM アドオンが両方読む） |
| 人型でない（動物・乗り物・小物） | `--type abauto` を使う（超アバウトモード: ボーンを自動で作る） |

## 体型（`--body`）

- `auto`（既定）: 既存の MDL があればそれに合わせる。無ければ骨・シェイプキー・メッシュの名前に `breast` `bust` `oppai` `nipple` `胸` `skirt` などがあれば `female`
- 推定の理由は `report.body_reason` に出る。外れていたら `--body male|female` で指定し直す
- `female` は GMod の女性用アニメーション（`female_shared.mdl` など）を使う。見た目の性別と合っていないと、歩き方や仕草が不自然になる

## 名前（`--name`）

- GMod 内のモデルパスは `models/player/<name>/<name>.mdl`。**同じ name のモデルが2つあると GMod で衝突する**
- 既定は入力ファイル名（再出力では既存の MDL 名）。`report.conflicts` に同名の既存アドオンが出たら、新しい名前を付けるか利用者に聞く

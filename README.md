# VRM2GmodPlayermodel

**VRM/VRCモデルや3DモデルをGarry's Modプレイヤーモデル・NPCに変換するBlenderアドオン**

*Convert VRM/VRC and 3D models to Garry's Mod playermodels & NPCs with one click.*

<!-- TODO: スクリーンショット/デモGIFをここに追加 -->
<!-- ![Demo](docs/demo.gif) -->

---

## [日本語](#日本語) | [English](#english)

---

## 日本語

### 特徴

- **ワンクリック変換** — VRMモデルをインポートしてボタン一つでGModプレイヤーモデルに
- **3つの出力モード**
  - **プレイヤーモデル** — 標準のGModプレイヤーモデル変換（HL2アニメーション＋Proportion Trick対応）
  - **NPC (Experimental)** — 市民（男/女）・コンバイン兵・メトロポリス・ゾンビ系4種のNPC変換（スポーンメニュー登録Lua・ゾンビ用トルソ分割対応）
  - **超アバウト (Experimental)** — 非ヒューマノイド・ボーン無し3Dモデルに自動でValveBiped骨格を付けてプレイヤーモデル化（RIGID / SEMI_AUTO / MANUAL）
- **特殊シェーダー自動解除** — VRM MToon / lilToon / MMDマテリアルを自動でPrincipled BSDFへ変換しテクスチャ抽出を安定化
- **高度なVMTマテリアル設定** — マテリアル別のVMTパラメーター編集＆プリセット、テクスチャ自動検出→近傍検索→単色フォールバック、VTF変換前の自動リサイズ（最大サイズ指定）
- **大規模VRM向け安定化オプション** — デシメーション（ポリゴン削減・デフォルトOFF）、未割当頂点の最近傍ボーン強制割当、`studiomdl` タイムアウト設定、骨長比異常診断
- **表情（Flex）対応** — VRMの表情シェイプキーを自動検出し、GModのFlex表情システムに変換（96+コントローラー対応）
- **物理モデル自動生成** — 17個のコリジョンボックスを自動設定
- **変換後診断＆コンパイルエラー解説** — ボーン完全性・階層・プロポーション・ウェイトの自動検証と、`studiomdl` エラーの日本語解説
- **7パネル分割UI＆個別ステップ実行** — メイン / パス設定 / ウェイトペイント / 表情 / マテリアル / マテリアル詳細 / 診断の各サブパネルと単体オペレーター
- **バッチ変換** — コマンドラインから複数モデル一括変換

### 動作環境

- **Blender** 4.2以上（4.5 / 5.0 / 5.1 対応・Extension形式およびレガシーアドオン形式両対応）
- **Garry's Mod**（`studiomdl.exe` が必要）
- **VRM Extension for Blender**（VRMインポート用）
- **VTFCmd.exe**（オプション — なくても内蔵Pure Python VTFライターで動作）

### インストール

#### Blender 4.2+ アドオン / Extension インストール（推奨）

1. [Releases](../../releases) から最新の `VRM2GmodPlayermodel-vX.X.X.zip` をダウンロード
2. Blender → 編集 → プリファレンス → アドオン（またはエクステンション）→ 「ディスクからインストール...」
3. ダウンロードした `.zip` を選択
4. 一覧で「VRM to GMod Playermodel」を有効化

#### 手動インストール

1. このリポジトリをダウンロード
2. `VRM2GmodPlayermodel` フォルダを以下にコピー：
   - Windows: `%APPDATA%\Blender Foundation\Blender\<version>\scripts\addons\`
3. Blenderのプリファレンスでアドオンを有効化

### 初期設定

アドオン設定（プリファレンス → アドオン → VRM to GMod Playermodel）またはサイドバーの「パス設定」サブパネルで以下を設定：

| 設定 | 説明 | 例 |
|------|------|----|
| studiomdl.exe パス | Valveのモデルコンパイラ | `...\GarrysMod\bin\studiomdl.exe` |
| MDLコンパイルタイムアウト(秒) | 大規模モデル向けの待機上限（デフォルト 600秒） | `600` |
| VTFCmd.exe パス | テクスチャ変換（オプション） | `...\VTFCmd\VTFCmd.exe` |
| GMod addons フォルダ | アドオン出力先 | `...\GarrysMod\garrysmod\addons\` |
| デフォルト出力先 | 作業ファイル出力先 | 任意のフォルダ |

### 使い方

1. VRMモデルをBlenderにインポート（ファイル → インポート → VRM）
2. サイドバー（Nキー）→ **VRM2GMod** タブを開く
3. モデルタイプ（デフォルト: プレイヤーモデル）、モデル名、出力先を設定
4. **「変換開始」** ボタンをクリック
5. 完了！GModで使えるモデルとLua登録ファイルが生成されます

### パイプライン概要

```
VRM Import → Material Setup (MToon解除) → Bone Remap (or Auto-Rig)
  → Mesh Prepare → A-Pose → SMD/VTA Export → Proportion Trick
  → Material Convert (VMT/VTF) → Physics Generate → QC Generate
  → studiomdl Compile → Lua Generate
```

### バッチ変換（CLI）

```bash
blender --background --python batch_convert.py -- --input model.vrm --output ./out --model-name mymodel
```

---

## English

### Features

- **One-Click Conversion** — Import a VRM model and convert to a GMod playermodel with a single button
- **3 Output Modes**
  - **Playermodel** — Standard GMod playermodel conversion (HL2 animations + Proportion Trick)
  - **NPC (Experimental)** — Convert to GMod NPCs (Citizen Male/Female, Combine Soldier, Metropolice, 4 Zombie classes) with automatic NPC spawn-menu Lua and optional zombie torso dismemberment model
  - **Ultra-About / 超アバウト (Experimental)** — Auto-rig non-humanoid or unrigged 3D meshes into playable GMod playermodels (`RIGID` / `SEMI_AUTO` / `MANUAL`)
- **Automatic Special Shader Conversion** — Automatically converts VRM MToon, lilToon, and MMD shaders to Principled BSDF for reliable texture extraction
- **Advanced VMT Material Settings** — Per-material parametric VMT configuration & presets, 3-tier texture fallback (auto-detect → nearby search → solid color), and automatic texture downscaling before VTF conversion
- **Large VRM Stabilization** — Optional polygon decimation (OFF by default), automatic unweighted vertex fallback assignment, configurable `studiomdl` timeout, and Proportion Trick bone-length ratio diagnostics
- **Facial Expressions (Flex)** — Auto-detects VRM shape keys and converts them to GMod's Flex system (96+ controllers)
- **Auto Physics Generation** — 17 collision boxes auto-configured
- **Post-Conversion Diagnostics** — Automatic validation of bones, hierarchy, proportions, and weights, plus readable `studiomdl` error diagnostics
- **Modular 7-Panel UI & Individual Step Operators** — Dedicated sub-panels for Main, Paths, Weight Paint, Flex, Material, Advanced Material, and Diagnostics
- **Batch Conversion** — Convert multiple models via command line

### Requirements

- **Blender** 4.2+ (4.5 / 5.0 / 5.1 supported, both Extension and Legacy Add-on install)
- **Garry's Mod** (`studiomdl.exe` required)
- **VRM Extension for Blender** (for VRM import)
- **VTFCmd.exe** (optional — built-in pure Python VTF writer available)

### Installation

#### Blender 4.2+ Add-on / Extension Install (Recommended)

1. Download the latest `VRM2GmodPlayermodel-vX.X.X.zip` from [Releases](../../releases)
2. Blender → Edit → Preferences → Add-ons (or Get Extensions) → "Install from Disk..."
3. Select the downloaded `.zip`
4. Enable "VRM to GMod Playermodel" in the add-on list

#### Manual Installation

1. Download this repository
2. Copy the `VRM2GmodPlayermodel` folder to:
   - Windows: `%APPDATA%\Blender Foundation\Blender\<version>\scripts\addons\`
3. Enable the add-on in Blender Preferences

### Setup

Configure in Add-on Preferences (Preferences → Add-ons → VRM to GMod Playermodel) or the sidebar "Path Settings" sub-panel:

| Setting | Description | Example |
|---------|-------------|---------|
| studiomdl.exe Path | Valve's model compiler | `...\GarrysMod\bin\studiomdl.exe` |
| MDL Compile Timeout (s) | Timeout limit for large models (default 600s) | `600` |
| VTFCmd.exe Path | Texture converter (optional) | `...\VTFCmd\VTFCmd.exe` |
| GMod addons Folder | Addon output directory | `...\GarrysMod\garrysmod\addons\` |
| Default Output Path | Working file output | Any folder |

### Usage

1. Import a VRM model in Blender (File → Import → VRM)
2. Open the sidebar (N key) → **VRM2GMod** tab
3. Choose model type (default: Playermodel), model name, and output path
4. Click **"Convert"**
5. Done! A GMod-ready model and Lua registration script are generated

### Pipeline Overview

```
VRM Import → Material Setup (Disable MToon) → Bone Remap (or Auto-Rig)
  → Mesh Prepare → A-Pose → SMD/VTA Export → Proportion Trick
  → Material Convert (VMT/VTF) → Physics Generate → QC Generate
  → studiomdl Compile → Lua Generate
```

### Batch Conversion (CLI)

```bash
blender --background --python batch_convert.py -- --input model.vrm --output ./out --model-name mymodel
```

---

## Supported Input Formats

| Format | Extension | Notes |
|--------|-----------|-------|
| VRM 0.x / 1.0 | `.vrm` | Via Blender VRM Extension |
| VRChat Avatar | `.blend` | Pre-rigged `.blend` files |
| Non-humanoid / Unrigged 3D Model | `.blend`, `.fbx`, `.obj`, etc. | Via Ultra-About (Experimental) mode |
| Existing GMod Model | `.blend` | Re-export / repair mode |

## Troubleshooting

### studiomdl.exe が見つからない
Garry's Mod の `bin` フォルダ内にあります。Steam → GarrysMod → プロパティ → ローカルファイル → 参照で確認できます。

### テクスチャが真っ白になる
MToon 等の特殊シェーダーが使われている場合、変換時に自動解除されます。それでも解決しない場合はマテリアルパネルで手動テクスチャを設定してください。

### ポリゴン数が多すぎてコンパイルに失敗・タイムアウトする
オプションの「デシメーション」をON（大規模VRMでは比率 0.05〜0.2 推奨）にし、プリファレンスの「MDLコンパイルタイムアウト」を増やしてください。

### モデルが小さすぎる/大きすぎる
VRM2GModパネルの「目標身長 (cm)」を調整してください。デフォルト（0）はモデルの元の身長を使用します。

## 注意事項 / Disclaimer

**このツールはすべてのVRMモデルの変換を保証するものではありません。**
VRMモデルは制作者によってボーン構造・シェイプキー・マテリアル構成が大きく異なるため、
すべてのモデルに対応することは技術的に不可能です。
変換がうまくいかない場合もあります。ご了承ください。

また、**モデルの権利は元の制作者に帰属します。**
変換・使用にあたっては、各モデルの利用規約を必ず確認してください。
本ツールはモデルの無断利用を推奨・助長するものではありません。
**他の方が制作したモデルを、制作者の許容範囲を超える形でSteam Workshop等にアップロードする行為はおやめください。**

**This tool does not guarantee successful conversion of all VRM models.**
VRM models vary widely in bone structure, shape keys, and material setup depending on the creator,
making universal compatibility technically impossible.
Conversion may fail for some models. We appreciate your understanding.

**Model rights belong to their original creators.**
Please check each model's terms of use before converting or using them.
This tool does not encourage or facilitate unauthorized use of models.
**Do not upload models created by others to Steam Workshop or similar platforms beyond what the original creator permits.**

## Contributing

不具合の報告や機能リクエストは [Issues](../../issues) へお気軽にどうぞ。
ただし、**特定モデルの変換失敗については個別対応が難しい場合があります。**
プルリクエストは歓迎です。

Bug reports and feature requests are welcome via [Issues](../../issues).
However, **we may not be able to address conversion failures for specific models individually.**
Pull requests are appreciated.

## License

[MIT License](LICENSE) - Copyright (c) 2026 Pescorr

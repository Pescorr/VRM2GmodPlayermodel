# AGENTS.md — AI エージェント向けの入口

> **English summary for agents:** This repository is a Blender add-on that converts humanoid avatars
> (VRChat `.unitypackage`, `.vrm`, `.fbx`, `.glb`, `.blend`) into Garry's Mod playermodels (studiomdl-compiled MDL addons).
> To convert a model, run **one command** (`cli.py`, see below) and read the JSON report it prints.
> Do not overwrite existing addons, do not redistribute models, and verify results using the report.
> Detailed docs are in `docs/ai/` (Japanese, but commands and keys are in English).

このファイルは、利用者から「このアドオンを使って ◎◎ のモデルを GMod で使えるようにして」と頼まれた AI が、最初に読むためのものです。

## 最短手順（これだけで変換できる）

1. **必要なもの**を確かめる → [docs/ai/01_setup.md](docs/ai/01_setup.md)
   - Windows、Blender 4.2 以上（確認済み 4.5 LTS）、Steam 版 Garry's Mod（`bin/studiomdl.exe` を使う）
   - VRM を変換するときだけ、別のアドオン「VRM Add-on for Blender」
2. **入力ファイルを決める** → [docs/ai/02_inputs.md](docs/ai/02_inputs.md)
   - VRChat 向けの配布物なら、FBX よりも `.unitypackage` を優先する（テクスチャ・表情・ボーン対応の情報が入っている）
3. **1コマンドで変換する** → [docs/ai/cli.md](docs/ai/cli.md)
   ```
   blender --background --factory-startup --python <このリポジトリ>/cli.py -- --input "<モデル>"
   ```
   - インストールしなくても、リポジトリのフォルダから直接動く
   - 出力は既定で `<GarrysMod>/garrysmod/addons/vrm2gmod_<name>/`（このフォルダがそのまま GMod のアドオンになる）
4. **結果を確かめる** → [docs/ai/03_verify.md](docs/ai/03_verify.md)
   - 標準出力の最後の `VRM2GMOD_REPORT=<path>` の JSON を読む。`status == "ok"` かつ `compiled == true` なら成功
   - 失敗したら `studiomdl_errors` と `log` を読み、[docs/ai/05_troubleshooting.md](docs/ai/05_troubleshooting.md) を引く
5. **利用者に伝える**: GMod（Sandbox）を起動 → C キーのコンテキストメニュー → 「Player Model」で `report.model_name` を選ぶ

## 守ること（詳しくは [docs/ai/06_rules.md](docs/ai/06_rules.md)）

- **既存のアドオンを上書きしない。** CLI は既にモデルがある出力先では止まる（終了コード 2）。`--overwrite` は利用者が明示したときだけ使う
- **ファイルを削除しない。** 不要な出力の削除は利用者に任せる
- **モデルを再配布しない。** Workshop へのアップロードや共有は、モデルの利用規約を利用者が確かめてから、利用者自身が行う
- **`report.conflicts` が空でないとき**は、同じモデル名の別アドオンがあり GMod で衝突する。`--name` を変えるか、利用者に確認する
- 推測で成功と言わない。成否は JSON とログで確かめる

## 資料の一覧

| ファイル | 内容 |
|---|---|
| [docs/ai/01_setup.md](docs/ai/01_setup.md) | 環境の確認、Blender・アドオン・VRM アドオンの導入 |
| [docs/ai/02_inputs.md](docs/ai/02_inputs.md) | 入力ファイルの見分け方と選び方（VRChat 配布物の典型的な構成） |
| [docs/ai/cli.md](docs/ai/cli.md) | CLI の全オプション、レポートの項目、終了コード |
| [docs/ai/03_verify.md](docs/ai/03_verify.md) | 成功の確かめ方（レポート、ログ、HLMV、GMod） |
| [docs/ai/04_gmod_tech.md](docs/ai/04_gmod_tech.md) | GMod プレイヤーモデルの技術情報（ValveBiped、Proportion Trick、flex 上限など） |
| [docs/ai/05_troubleshooting.md](docs/ai/05_troubleshooting.md) | 症状 → 原因 → 対処 |
| [docs/ai/06_rules.md](docs/ai/06_rules.md) | 安全・権利・利用者の環境に関するルール |

## このリポジトリを改造する AI へ

- 変換の本体は Blender のオペレーター（`operators/convert_full.py` の `vrm2gmod.convert_full` / `vrm2gmod.re_export`、`operators/import_unity.py`）。CLI と GUI は同じオペレーターを呼ぶので、片方だけに処理を足さない
- 開発用の実験記録とノウハウは `experiments/`（`KNOWLEDGE.md`、`MODELS.md`、`runs/`）。配布 ZIP には入らない
- 変更後は `python tools/sync_addon.py` で、利用者の Blender の拡張フォルダへ同期する（上書きする前にバックアップされる）

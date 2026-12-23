# VRM2GmodPlayermodel CLI（AI・自動化向け）

1コマンドで1体のモデルを Garry's Mod のプレイヤーモデル（MDL アドオン）に変換し、結果を JSON で返す。
GUI の「変換開始」「修正済み再出力」「Unityパッケージから読み込み」と同じオペレーターを呼ぶので、GUI と CLI で結果は同じになる。

## コマンド

```
blender --background --factory-startup --python <アドオンのフォルダ>/cli.py -- --input <モデル> [オプション]
```

- `<アドオンのフォルダ>`: `cli.py` があるフォルダ。ZIP からインストールした場合は `%APPDATA%\Blender Foundation\Blender\<ver>\extensions\user_default\vrm2gmod_playermodel\`
- `--factory-startup` を付けると、利用者の Blender 設定や他のアドオンに影響されない。アドオンは cli.py が自分で有効化する

## オプション

| オプション | 既定 | 内容 |
|---|---|---|
| `--input` | 必須 | `.unitypackage` / `.vrm` / `.fbx` / `.glb` `.gltf` / `.blend` |
| `--output` | `<GMod>/garrysmod/addons/vrm2gmod_<name>/` | 出力するアドオンのフォルダ（このフォルダ自体が GMod のアドオンになる） |
| `--name` | 入力ファイル名（再出力では既存の MDL 名） | モデル名（英数字と `_` に変換される） |
| `--body` | `auto` | `auto` / `male` / `female`。auto: 既存 MDL → 骨・シェイプキー・メッシュ名（breast, bust など）から推定 |
| `--type` | `playermodel` | `playermodel` / `npc` / `abauto`（人型でないモデル） |
| `--pipeline` | `auto` | 処理方式。`auto`: 新規の変換は新方式、変換済み .blend の再出力は、その .blend を作った方式（記録がない古い .blend は従来方式 v0.2.0 → 完成済みモデルの見た目を変えない）。`v020`: 公開版 v0.2.0 の処理をそのまま使う（腕の補正・新しい表情選択・Unity 対応なし）。`current`: 新方式 |
| `--arm-spread` | 下を参照 | 腕の開き補正。`typea` / `typeb` / `off` / 角度の数値（手動）。省略時: 変換済み .blend ならその .blend に記録された方式と角度を引き継ぐ（見た目を変えないため）。それ以外は `typea` |
| `--texture-max` | `0`（従来方式では .blend の値） | テクスチャの長辺の上限（px）。0 = 元の解像度のまま（Source の上限 4096px を超えるとき、または変換に失敗したときだけ縮小してログに残す）。従来方式で省略すると、.blend に記録された値をそのまま使う（v0.2.0 と同じ結果にするため） |
| `--texture-dir` | — | 画像ファイルが見つからないとき（.blend を移動した等）、このフォルダの中から同じファイル名の画像を探して付け直す（レポートの `relinked_images`）。レポートの `warnings` に `画像が見つからない` / `単色で代用` があれば、元のアバターのテクスチャフォルダを指定してやり直す |
| `--gmod` | 自動検出 | GarrysMod のフォルダ（Steam のレジストリと libraryfolders.vdf から自動で探す） |
| `--fbx` | — | `.unitypackage` のとき、パッケージ内ではなくこの FBX を使う |
| `--report` | `<output>/compile/conversion_report.json` | レポートの出力先 |
| `--overwrite` | なし | 出力先に既にモデルがあるとき上書きする（無ければ終了コード 2 で止まる） |
| `--no-compile` | なし | studiomdl を実行しない（QC/SMD まで） |

## 入力ごとの動き

| 入力 | 処理 |
|---|---|
| `.unitypackage` | パッケージ内の FBX を読み込み、`.mat` からテクスチャを接続し、Humanoid・口パク・まばたき・アニメで使う表情を設定してから変換 |
| `.vrm` | VRM Add-on for Blender（別アドオン）で読み込んで変換。入っていなければ終了コード 2 |
| `.fbx` / `.glb` | そのまま読み込んで変換（テクスチャが FBX に入っていない場合は白くなることがある） |
| `.blend`（ValveBiped の骨あり） | 変換済みとみなし、再出力（骨・メッシュの処理はやり直さず、表情選択・腕の補正・QC・コンパイルをやり直す） |
| `.blend`（それ以外） | 変換前とみなして通常の変換 |

## 結果の読み方

標準出力の最後に、次のどちらかが出る。

```
VRM2GMOD_REPORT=<レポートのパス>
VRM2GMOD_ERROR=<理由>
```

終了コード: `0` コンパイル成功 / `1` 変換・コンパイルの失敗 / `2` 引数や環境の問題（入力が無い、studiomdl が無い、出力先が既にある等）

`conversion_report.json` の主な項目:

| キー | 内容 |
|---|---|
| `status` | `ok` / `failed` / `error` |
| `route` | `convert` / `reexport` |
| `pipeline` | 実際に使った処理方式 `V020` / `CURRENT` |
| `model_name`, `body_type`, `body_reason` | 決めた名前・体型とその理由 |
| `compiled` | MDL コンパイルの成否 |
| `studiomdl_errors` | studiomdl の `ERROR:` 行（失敗の原因はまずここを見る） |
| `arm_spread`, `flex` | 腕の開き補正と表情選択の結果 |
| `warnings` | 間引いた表情、診断のエラーなど |
| `notices` | エラーではないが伝えること（ローマ字化した表情名、除外したギミック、テクスチャ接続数など） |
| `gmod_model_path` | GMod での MDL パス（例 `player/thalion/thalion.mdl`） |
| `conflicts` | `<GarrysMod>/garrysmod/addons/` の中で、同じ `models/player/<name>/` を持つ別のアドオン。**出力先が addons の外でも、addons の中を調べる**（GMod で衝突するので、どちらかを外すか `--name` を変える） |
| `log` | 詳しいログ `conversion_log.txt` のパス |

## 例

```
blender --background --factory-startup --python cli.py -- --input "Thalion.unitypackage"
blender --background --factory-startup --python cli.py -- --input "avatar.vrm" --name my_avatar --body female
blender --background --factory-startup --python cli.py -- --input "<addons>/[PLAYER]x/compile/x.blend" --output "D:/test/x" 
```

## 確認済みの環境（2026-12-11）

Windows 10、Blender 4.5.17 LTS、Garry's Mod（Steam）。

| 入力 | 結果 | 時間 |
|---|---|---|
| Thalion.unitypackage | 成功。FEMALE（Bust 骨から推定）、腕 22.5°、表情 96 | 190秒 |
| VRM_akane.vrm | 成功。FEMALE（Breast 骨から推定）、腕 17.5°、表情 20 | 126秒 |
| 変換済み nanairo.blend | 成功（再出力）。FEMALE（既存 MDL から）、腕 5° | 11秒 |

未確認: `.fbx` 単体、`.glb`、Blender 4.2 / 5.x、Linux。

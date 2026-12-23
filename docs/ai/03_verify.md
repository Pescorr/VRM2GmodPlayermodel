# 03. 成功の確かめ方

段階的に確かめる。上から順に、早くて確実な方法。

## 1. JSON レポート（必須）

`VRM2GMOD_REPORT=<path>` の JSON を読む。

| 確認 | 合格 |
|---|---|
| `status` | `"ok"` |
| `compiled` | `true` |
| `studiomdl_errors` | 空 |
| `files` | `models/player/<name>/<name>.mdl`, `.vvd`, `.dx90.vtx`, `.phy` と `materials/...vtf/.vmt`、`lua/autorun/<name>_playermodel.lua` がある |
| `conflicts` | 空（空でなければ利用者に知らせる） |
| `body_type` / `body_reason` | モデルの見た目と合っている |
| `warnings` | 内容を利用者に要約して伝える（96個を超えて間引いた表情、診断のエラーなど）。意味は [05_troubleshooting.md](05_troubleshooting.md) の「レポートの警告」 |
| `notices` | エラーではないが利用者に伝えること（日本語名の表情をローマ字の flex 名にした一覧、除外したギミック、テクスチャの接続数、まばたきが取れなかった等） |

## 2. conversion_log.txt（失敗したとき・詳しく知りたいとき）

`report.log` のパス。主な行:

| 行 | 意味 |
|---|---|
| `入力経路:` | unitypackage / VRM / 変換済み .blend の再出力 |
| `テクスチャ接続: N/M` | unitypackage の .mat から画像をつないだ数。少なければ白いマテリアルが出る |
| `[1] ボーンリマップ ✓ (対応元: Unity humanoid / VRM/パターン推測)` | ボーン対応の出どころ |
| `Flex選択:` / `⚠ Flex間引き` | 96 個の上限で外した表情（全名前が出る） |
| `腕の開き補正: X°` と `めり込み率` の表 | 腕が体に埋まらないよう開いた角度 |
| `[8/8] MDLコンパイル ✓ / ✗` | ✗ の下に `studiomdl: ERROR: ...` と日本語のヒント |
| `診断[ERROR]` | ボーン欠損など |

studiomdl の全出力は `compile/studiomdl_output_<name>.txt`。

## 3. 見た目（任意・**画面を操作できる AI だけ**）

画面を操作できない AI は、ここと 4 を飛ばし、「見た目と動きは未確認」として利用者に頼む。

- **HLMV**（GMod 付属のモデルビューア）
  ```
  "<GarrysMod>\bin\hlmv.exe" -game "<GarrysMod>\garrysmod" "<出力>\models\player\<name>\<name>.mdl"
  ```
  - Sequence タブで `walk_all`（歩き）、`idle_alert_AR2_*`（銃を構える）を再生して、腕・手が体に埋まらないか、テクスチャが付いているかを見る
  - 画角（FOV）の欄は、クリック → End → BackSpace → 数値 → Enter。Ctrl+A は使わない（表示モードが切り替わる）
  - 画面操作でアプリを前面に出すと、HLMV が二重に起動することがある。うまくいかなければプロセスを終了してコマンドで起動し直す
- **Blender**: `compile/<name>.blend`（変換後）を開くと、GMod に入る直前の状態を見られる。物理ボックス（Physics コレクション）はモデル本体ではない

## 4. GMod の中（最終確認・利用者に頼む）

1. 出力フォルダが `garrysmod/addons/` の下にあることを確かめる（CLI の既定はそうなっている）
2. GMod を起動（起動中なら再起動。プレイヤーモデルの一覧は起動時に読まれる）
3. Sandbox → C キー → Player Model → `<name>` を選ぶ
4. 三人称（コンソール `thirdperson`、要 `sv_cheats 1`）で、歩く・走る・武器を持つ・しゃがむ・死ぬ（ラグドール）を確かめる

## 合格の目安

- 4段階のうち、AI だけで確かめられるのは 1〜2（画面があれば 3 も）
- 利用者には「コンパイル成功・確認した内容・まだ確かめていないこと（GMod 内の見た目など）」を分けて伝える

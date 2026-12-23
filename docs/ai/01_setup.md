# 01. 環境の確認と導入

## 必要なもの

| もの | 必須 | 確かめ方 |
|---|---|---|
| Windows 10/11 | ○ | studiomdl.exe が Windows 用のため。Linux では Wine/Proton が必要（未確認） |
| Blender 4.2 以上 | ○ | `blender --version`。確認済みは 4.5.17 LTS |
| Garry's Mod（Steam） | ○ | `<Steam ライブラリ>/steamapps/common/GarrysMod/bin/studiomdl.exe` があること |
| VRM Add-on for Blender | VRM を変換するときだけ | Blender の拡張機能 `vrm`（https://extensions.blender.org/add-ons/vrm/） |
| VTFCmd | 不要 | テクスチャの VTF 変換は内蔵の書き出し処理で行う |

### Blender の場所を探す
- `blender` がパスに無いとき: `C:\Program Files\Blender Foundation\Blender <ver>\blender.exe`、Steam 版なら `<Steam ライブラリ>\steamapps\common\Blender\blender.exe`
- 見つからなければ利用者に場所を聞く。勝手にインストールしない（[06_rules.md](06_rules.md)）

### Garry's Mod の場所
- CLI が自動で探す（Steam のレジストリ `HKCU\Software\Valve\Steam` → `steamapps\libraryfolders.vdf` の各ライブラリ → `steamapps\common\GarrysMod`）
- 見つからないときは `--gmod "<GarrysMod フォルダ>"` で指定する

## アドオンの導入（3通り）

### A. インストールせずに使う（AI には一番確実）
リポジトリを取得し、`cli.py` を直接指定する。`--factory-startup` で起動するので、利用者の Blender 設定は変わらない。
```
git clone https://github.com/Pescorr/VRM2GmodPlayermodel
blender --background --factory-startup --python VRM2GmodPlayermodel/cli.py -- --input "<モデル>"
```
- フォルダ名は Python のパッケージ名になるので、英数字と `_` だけにする（`VRM2GmodPlayermodel` のままでよい）

### B. 配布 ZIP を Blender の拡張機能として入れる（利用者が GUI でも使う場合）
```
blender --command extension install-file -r user_default -e VRM2GmodPlayermodel-vX.Y.Z.zip
```
- 入る場所: `%APPDATA%\Blender Foundation\Blender\<ver>\extensions\user_default\vrm2gmod_playermodel\`
- そのフォルダの `cli.py` を A と同じように使える
- 利用者の Blender 設定を変える操作なので、実行前に利用者の了承を得る

### C. GUI で入れる
Blender → 編集 → プリファレンス → アドオン → 右上の ∨ → 「ディスクからインストール」→ ZIP を選ぶ。サイドバー（N キー）に「VRM2GMod」タブが出る。

## VRM Add-on for Blender の導入（VRM を変換するときだけ）
```
blender --command extension install -s -e vrm
```
- 「オンラインアクセス」が無効な Blender では失敗する。そのときは利用者に、プリファレンス → 入手 → オンラインアクセスを許可、または GUI で「VRM」を検索して入れてもらう
- CLI は、入っている VRM アドオンを `--factory-startup` でも自動で有効化する

## 動作確認（変換の前に1回）
```
blender --background --factory-startup --python <repo>/cli.py -- --input "<小さいモデル>" --no-compile --output "<一時フォルダ>"
```
`VRM2GMOD_REPORT=` が出て `status: ok` なら、Blender とアドオンは動いている。続けて `--no-compile` を外して試すと、studiomdl まで確かめられる。

## 変換にかかる時間の目安（2026-12、4.5 LTS、一般的なゲーミング PC）
頂点数とシェイプキーの数でほぼ決まる。**30秒〜3分**。10分を超えたら止まっている可能性がある。
| モデル | 時間 |
|---|---|
| 変換済み .blend の再出力（小さいモデル） | 10〜60秒 |
| unitypackage（ずんだもん: 59 シェイプキー） | 約40秒 |
| VRM（Akane: 23 シェイプキー、3万頂点） | 約2分 |
| unitypackage（Thalion: 171 シェイプキー、4.4万頂点） | 約3分 |

## 標準出力について
Blender の標準出力には、アドオンの情報行（`Info:`）や警告（`Warning: 骨長比異常 ...`）が大量に出る。**読むのは最後の `VRM2GMOD_REPORT=` / `VRM2GMOD_ERROR=` の行だけでよい**。詳しい内容は JSON とログにまとまっている。標準出力はファイルに保存しておき、失敗の調査にだけ使う。

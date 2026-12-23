"""studiomdl compiler wrapper with enhanced error diagnostics."""

import os
import re
import subprocess


# ---------------------------------------------------------------------------
# Error pattern → Japanese explanation mapping
# ---------------------------------------------------------------------------
_ERROR_PATTERNS: list[tuple[str, str]] = [
    (r"can't find bone\s+\"?(\w+)\"?",
     "ボーン \"{0}\" が見つかりません。bone_remapが正しく実行されたか確認してください"),
    (r"material\s+\"?([^\"]+)\"?\s+not found",
     "マテリアル \"{0}\" が見つかりません。VMTファイルのパスを確認してください"),
    (r"too many verts",
     "頂点数が上限(65535)を超えています。メッシュを分割するか、Bodygroupを使ってください"),
    (r"too many bones",
     "ボーン数が上限(128)を超えています。不要なボーンを削除してください"),
    (r"error opening",
     "ファイルを開けません。出力先パスに日本語や特殊文字が含まれていないか確認してください"),
    (r"can't load ([\w.]+\.smd)",
     "SMDファイル \"{0}\" を読み込めません。エクスポートが成功したか確認してください"),
    (r"can't load ([\w.]+\.vta)",
     "VTAファイル \"{0}\" を読み込めません。Flex検出とエクスポートを確認してください"),
    (r"frame (\d+).*mdlerror",
     "VTAフレーム {0} でエラー。Shape Key数とskeletonセクションの整合性を確認してください"),
    (r"vertex .* has bad bone index",
     "頂点のボーンインデックスが不正です。ウェイトペイントを確認してください"),
    (r"unknown command",
     "QCファイルに不明なコマンドがあります。QC生成の結果を確認してください"),
    (r"too many flex controllers",
     "flexコントローラーが上限(96)を超えています。表情パネルで有効なShape Keyを減らしてください"),
    (r"error compiling",
     "コンパイルエラーが発生しました。上記のログを確認してください"),
]

_ERROR_LINE_RE = re.compile(r"^\s*(ERROR|Error)\b")


def extract_error_lines(output: str, limit: int = 20) -> list[str]:
    """Return studiomdl 'ERROR:' lines (deduplicated, in order)."""
    seen, lines = set(), []
    for raw in output.splitlines():
        line = raw.strip()
        if _ERROR_LINE_RE.match(line) and line not in seen:
            seen.add(line)
            lines.append(line)
            if len(lines) >= limit:
                break
    return lines


def analyze_errors(output: str) -> list[str]:
    """Public alias used by the conversion log."""
    return _analyze_errors(output)


def _analyze_errors(output: str) -> list[str]:
    """Parse studiomdl output and return Japanese-language error explanations."""
    hints = []
    lower = output.lower()
    for pattern, template in _ERROR_PATTERNS:
        match = re.search(pattern, lower)
        if match:
            groups = match.groups()
            try:
                hint = template.format(*groups)
            except (IndexError, KeyError):
                hint = template
            hints.append(hint)
    return hints


def compile_model(studiomdl_path: str, qc_path: str,
                  game_dir: str = "", timeout: int = 600) -> tuple[bool, str]:
    """Compile a QC file into MDL using studiomdl.exe.

    Args:
        studiomdl_path: Path to studiomdl.exe
        qc_path: Path to the .qc file to compile
        game_dir: Optional game directory for -game parameter
        timeout: Seconds before subprocess is killed (default 600)

    Returns:
        Tuple of (success: bool, output_log: str)
    """
    if not os.path.isfile(studiomdl_path):
        return False, f"studiomdl.exe が見つかりません: {studiomdl_path}"

    if not os.path.isfile(qc_path):
        return False, f"QCファイルが見つかりません: {qc_path}"

    cmd = [studiomdl_path]

    if game_dir:
        cmd.extend(["-game", game_dir])

    # -nop4 disables Perforce integration
    cmd.append("-nop4")
    cmd.append(qc_path)

    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding='utf-8',
            errors='replace',
            timeout=timeout,          # ← 変更（旧: timeout=120）
            cwd=os.path.dirname(qc_path),
        )

        stdout = result.stdout or ""
        stderr = result.stderr or ""
        output = stdout + "\n" + stderr
        success = result.returncode == 0

        if not success:
            hints = _analyze_errors(output)
            if hints:
                output += "\n\n=== VRM2GmodPlayermodel エラー解析 ===\n"
                for i, hint in enumerate(hints, 1):
                    output += f"  [{i}] {hint}\n"
            else:
                output += "\n\n[VRM2GmodPlayermodel] コンパイルに失敗しました。上記のログを確認してください。"

        return success, output

    except FileNotFoundError:
        return False, f"studiomdl.exe を実行できません: {studiomdl_path}"
    except subprocess.TimeoutExpired:
        return False, f"studiomdl タイムアウト（{timeout}秒）"


def verify_output_files(output_dir: str, model_name: str) -> list[tuple[str, str, str]]:
    """Verify that studiomdl produced the expected output files.

    Returns:
        List of (filename, status, detail) tuples.
        status: 'OK', 'MISSING', 'EMPTY'
    """
    expected = [
        (f"{model_name}.mdl", "モデル本体"),
        (f"{model_name}.vvd", "頂点データ"),
        (f"{model_name}.dx90.vtx", "頂点インデックス (DX9)"),
        (f"{model_name}.phy", "物理データ"),
    ]

    results = []
    for filename, desc in expected:
        filepath = os.path.join(output_dir, filename)
        if not os.path.exists(filepath):
            results.append((filename, 'MISSING',
                           f"{desc}が生成されませんでした"))
        elif os.path.getsize(filepath) == 0:
            results.append((filename, 'EMPTY',
                           f"{desc}は生成されましたが空です"))
        else:
            size_kb = os.path.getsize(filepath) / 1024
            results.append((filename, 'OK',
                           f"{desc} ({size_kb:.1f} KB)"))

    return results

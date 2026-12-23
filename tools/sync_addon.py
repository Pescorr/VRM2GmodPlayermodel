#!/usr/bin/env python3
"""
VRM2GmodPlayermodel: 開発正本 (R:\\AI\\VRM2GmodPlayermodel) <-> Blender 同期 & 一致検証ツール

配布対象ファイル定義は build_release.py と完全共有し、
「公開 ZIP の中身 == 自分の Blender に入る中身」を保証する。

Usage:
    python tools/sync_addon.py --check               # 正本 / dist ZIP / Blender の SHA-256 完全一致検証
    python tools/sync_addon.py --dry                 # 同期プレビュー（書き込まない）
    python tools/sync_addon.py                       # Blender 4.5 Extension へ差分同期（上書き前バックアップ付き）
    python tools/sync_addon.py --prune               # 同期 + Blender側の余剰ファイルを _backups へ退避
    python tools/sync_addon.py --from-zip            # dist の公開 ZIP を Blender CLI で本番再現インストール
    python tools/sync_addon.py --version 5.0         # 別 Blender バージョンを対象にする
    python tools/sync_addon.py --legacy              # レガシー形式 (scripts/addons) を対象にする
"""

import argparse
import datetime
import hashlib
import os
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent
if str(PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR))

import build_release  # noqa: E402

ADDON_NAME = build_release.ADDON_NAME
DEFAULT_BLENDER_VERSION = "4.5"
RUNTIME_IGNORE_DIRS = {"__pycache__", ".git", ".claude", "_backups", "_archive"}
RUNTIME_IGNORE_SUFFIXES = (".pyc", ".pyo")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def get_extension_id() -> str:
    manifest = PROJECT_DIR / "blender_manifest.toml"
    text = manifest.read_text(encoding="utf-8")
    match = re.search(r'^id\s*=\s*"(.+?)"', text, re.MULTILINE)
    if not match:
        raise RuntimeError(f"Could not read extension id from {manifest}")
    return match.group(1)


def get_blender_base_dir(version: str) -> Path:
    appdata = os.environ.get("APPDATA")
    if appdata:
        return Path(appdata) / "Blender Foundation" / "Blender" / version
    return Path.home() / "AppData" / "Roaming" / "Blender Foundation" / "Blender" / version


def get_target_dir(version: str, legacy: bool = False) -> Path:
    base = get_blender_base_dir(version)
    if legacy:
        return base / "scripts" / "addons" / ADDON_NAME
    return base / "extensions" / "user_default" / get_extension_id()


def collect_source_files() -> dict[str, Path]:
    """build_release.py と完全同一ルールで正本ファイルを収集"""
    files: dict[str, Path] = {}
    for item in build_release.INCLUDE:
        source = PROJECT_DIR / item
        if source.is_file():
            if not build_release.should_exclude(source):
                rel = source.relative_to(PROJECT_DIR).as_posix()
                files[rel] = source
        elif source.is_dir():
            for root, dirs, filenames in os.walk(source):
                root_path = Path(root)
                dirs[:] = [
                    d for d in dirs
                    if d not in ("__pycache__", ".git", ".claude", "_backups", "_archive")
                ]
                for fname in filenames:
                    fpath = root_path / fname
                    if not build_release.should_exclude(fpath):
                        rel = fpath.relative_to(PROJECT_DIR).as_posix()
                        files[rel] = fpath
    return dict(sorted(files.items()))


def collect_target_files(target_dir: Path) -> dict[str, Path]:
    """Blender 側フォルダの実ファイルを収集（__pycache__ 等は除外）"""
    files: dict[str, Path] = {}
    if not target_dir.exists():
        return files
    for p in target_dir.rglob("*"):
        if not p.is_file():
            continue
        rel_parts = p.relative_to(target_dir).parts
        if any(part in RUNTIME_IGNORE_DIRS for part in rel_parts):
            continue
        if p.name.endswith(RUNTIME_IGNORE_SUFFIXES):
            continue
        rel = p.relative_to(target_dir).as_posix()
        files[rel] = p
    return dict(sorted(files.items()))


def collect_zip_hashes(zip_path: Path) -> dict[str, str]:
    """配布 ZIP 内のファイル SHA-256 を収集"""
    hashes: dict[str, str] = {}
    prefix = f"{ADDON_NAME}/"
    with zipfile.ZipFile(zip_path, "r") as zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            rel = info.filename
            if rel.startswith(prefix):
                rel = rel[len(prefix):]
            hashes[rel] = sha256_bytes(zf.read(info.filename))
    return dict(sorted(hashes.items()))


def find_blender_exe(explicit: str | None = None) -> Path | None:
    if explicit:
        p = Path(explicit)
        return p if p.is_file() else None

    which = shutil.which("blender")
    if which:
        return Path(which)

    candidates = [
        Path(r"G:\SteamLibrary\steamapps\common\Blender\blender.exe"),
        Path(r"C:\Program Files (x86)\Steam\steamapps\common\Blender\blender.exe"),
        Path(r"F:\SteamLibrary\steamapps\common\Blender\blender.exe"),
        Path(r"R:\SteamLibrary\steamapps\common\Blender\blender.exe"),
        Path(r"M:\SteamLibrary\steamapps\common\Blender\blender.exe"),
    ]
    for c in candidates:
        if c.is_file():
            return c
    return None


def get_release_zip_path(version_override: str | None = None) -> Path:
    ver = version_override or build_release.get_version_from_manifest()
    return PROJECT_DIR / "dist" / f"{ADDON_NAME}-v{ver}.zip"


def check_parity(target_dir: Path, zip_path: Path | None = None) -> int:
    """正本 / ZIP / Blender の SHA-256 完全一致を検証（読み取り専用）"""
    src_files = collect_source_files()
    src_hashes = {rel: sha256_file(p) for rel, p in src_files.items()}

    dst_files = collect_target_files(target_dir)
    dst_hashes = {rel: sha256_file(p) for rel, p in dst_files.items()}

    print(f"=== Parity Check ===")
    print(f"Source  : {PROJECT_DIR} ({len(src_hashes)} files)")
    print(f"Blender : {target_dir} ({len(dst_hashes)} files)")

    all_ok = True

    if not target_dir.exists():
        print("  [ERROR] Blender target directory does not exist.")
        all_ok = False
    else:
        missing = sorted(set(src_hashes) - set(dst_hashes))
        extra = sorted(set(dst_hashes) - set(src_hashes))
        diff = sorted(k for k in (set(src_hashes) & set(dst_hashes)) if src_hashes[k] != dst_hashes[k])
        same = len(set(src_hashes) & set(dst_hashes)) - len(diff)

        print(f"\n[Source vs Blender] match={same}, diff={len(diff)}, missing={len(missing)}, extra={len(extra)}")
        for k in missing:
            print(f"  MISSING in Blender : {k}")
        for k in diff:
            print(f"  DIFF               : {k}")
        for k in extra:
            print(f"  EXTRA in Blender   : {k}")
        if missing or diff or extra:
            all_ok = False

    if zip_path is not None:
        print(f"\nRelease ZIP: {zip_path}")
        if not zip_path.exists():
            print("  [WARN] Release ZIP not found (run build_release.py to build).")
        else:
            zip_hashes = collect_zip_hashes(zip_path)
            z_missing = sorted(set(src_hashes) - set(zip_hashes))
            z_extra = sorted(set(zip_hashes) - set(src_hashes))
            z_diff = sorted(k for k in (set(src_hashes) & set(zip_hashes)) if src_hashes[k] != zip_hashes[k])
            z_same = len(set(src_hashes) & set(zip_hashes)) - len(z_diff)
            print(f"[Source vs ZIP]     match={z_same}, diff={len(z_diff)}, missing={len(z_missing)}, extra={len(z_extra)}")
            for k in z_missing:
                print(f"  MISSING in ZIP     : {k}")
            for k in z_diff:
                print(f"  DIFF               : {k}")
            for k in z_extra:
                print(f"  EXTRA in ZIP       : {k}")
            if z_missing or z_diff or z_extra:
                all_ok = False

    print(f"\nResult: {'OK (100% MATCH)' if all_ok else 'DRIFT DETECTED'}")
    return 0 if all_ok else 1


def sync_files(target_dir: Path, dry_run: bool = False, prune: bool = False) -> int:
    """正本 -> Blender フォルダへ差分同期（上書き・退避前に _backups へ退避）"""
    if not target_dir.parent.exists():
        print(f"[ERROR] Parent directory does not exist: {target_dir.parent}")
        return 1

    src_files = collect_source_files()
    dst_files = collect_target_files(target_dir)

    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_root = PROJECT_DIR / "_backups" / "blender_sync" / stamp
    backup_used = False

    copied = 0
    skipped = 0
    backed_up = 0
    pruned = 0

    print(f"=== Sync to Blender ===")
    print(f"Source : {PROJECT_DIR}")
    print(f"Target : {target_dir}")
    if dry_run:
        print("Mode   : DRY RUN (no files modified)")

    for rel, src_path in src_files.items():
        dst_path = target_dir / rel
        if dst_path.exists() and sha256_file(src_path) == sha256_file(dst_path):
            skipped += 1
            continue

        if dst_path.exists():
            bak_path = backup_root / "overwritten" / rel
            if not dry_run:
                bak_path.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(dst_path, bak_path)
                backup_used = True
            backed_up += 1
            action = "UPDATE"
        else:
            action = "ADD"

        if not dry_run:
            dst_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src_path, dst_path)
        copied += 1
        print(f"  {'[DRY] ' if dry_run else ''}{action:6s} {rel}")

    extra = sorted(set(dst_files) - set(src_files))
    if extra:
        if prune:
            for rel in extra:
                dst_path = target_dir / rel
                bak_path = backup_root / "pruned" / rel
                if not dry_run:
                    bak_path.parent.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(dst_path), str(bak_path))
                    backup_used = True
                pruned += 1
                print(f"  {'[DRY] ' if dry_run else ''}PRUNE  {rel} -> _backups")
        else:
            print(f"\n[WARN] {len(extra)} extra file(s) exist in Blender target (use --prune to move them to _backups):")
            for rel in extra:
                print(f"  EXTRA  {rel}")

    if backup_used:
        print(f"\nBackup saved to: {backup_root}")

    print(f"\nSummary: copied={copied}, unchanged={skipped}, backed_up={backed_up}, pruned={pruned}")
    return 0


def install_from_zip(zip_path: Path, blender_exe: Path | None, dry_run: bool = False) -> int:
    """公開 ZIP を Blender CLI の extension install-file で本番再現インストール"""
    if not zip_path.is_file():
        print(f"[ERROR] Release ZIP not found: {zip_path}")
        print("        Run `python build_release.py` first.")
        return 1

    if blender_exe is None:
        print("[ERROR] blender.exe not found. Specify --blender <path>.")
        return 1

    cmd = [
        str(blender_exe),
        "--command", "extension", "install-file",
        "-r", "user_default",
        "-e",
        str(zip_path),
    ]
    print(f"=== Install Release ZIP (Extension mode) ===")
    print(f"ZIP     : {zip_path}")
    print(f"Blender : {blender_exe}")
    print(f"Command : {' '.join(cmd)}")

    if dry_run:
        print("[DRY] Command not executed.")
        return 0

    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.stdout:
        print(proc.stdout.strip())
    if proc.stderr:
        print(proc.stderr.strip())
    if proc.returncode != 0:
        print(f"[ERROR] Blender install-file exited with code {proc.returncode}")
        return proc.returncode

    print("Install complete.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Sync VRM2GmodPlayermodel to Blender and verify parity with release ZIP"
    )
    parser.add_argument(
        "--version",
        default=DEFAULT_BLENDER_VERSION,
        help=f"Target Blender version (default: {DEFAULT_BLENDER_VERSION})",
    )
    parser.add_argument(
        "--legacy",
        action="store_true",
        help="Target legacy scripts/addons directory instead of Extension user_default",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Read-only SHA-256 parity check between repo, release ZIP, and Blender",
    )
    parser.add_argument(
        "--dry",
        action="store_true",
        help="Preview changes without modifying files",
    )
    parser.add_argument(
        "--prune",
        action="store_true",
        help="Move extra files in Blender target to _backups (non-destructive)",
    )
    parser.add_argument(
        "--from-zip",
        action="store_true",
        help="Install release ZIP via `blender --command extension install-file`",
    )
    parser.add_argument(
        "--zip",
        dest="zip_file",
        help="Explicit ZIP path for --from-zip or --check (default: dist/VRM2GmodPlayermodel-v<manifest>.zip)",
    )
    parser.add_argument(
        "--blender",
        help="Path to blender.exe (used with --from-zip)",
    )
    args = parser.parse_args()

    target_dir = get_target_dir(args.version, legacy=args.legacy)
    zip_path = Path(args.zip_file) if args.zip_file else get_release_zip_path()

    if args.check:
        return check_parity(target_dir, zip_path=zip_path)

    if args.from_zip:
        if args.legacy:
            print("[ERROR] --from-zip is for Extension mode (omit --legacy).")
            return 1
        blender_exe = find_blender_exe(args.blender)
        rc = install_from_zip(zip_path, blender_exe, dry_run=args.dry)
        if rc == 0 and not args.dry:
            return check_parity(target_dir, zip_path=zip_path)
        return rc

    rc = sync_files(target_dir, dry_run=args.dry, prune=args.prune)
    if rc == 0 and not args.dry:
        print()
        return check_parity(target_dir, zip_path=zip_path)
    return rc


if __name__ == "__main__":
    raise SystemExit(main())

"""Locate Garry's Mod (studiomdl.exe, garrysmod/addons) without user input.

Order: explicit path → Steam registry + libraryfolders.vdf → common folders.
No bpy dependency (used by the CLI before the addon is configured).
"""

import os
import re
import sys

_GMOD_REL = os.path.join("steamapps", "common", "GarrysMod")


def _steam_root() -> str | None:
    if sys.platform != "win32":
        for p in (os.path.expanduser("~/.steam/steam"), os.path.expanduser("~/.local/share/Steam")):
            if os.path.isdir(p):
                return p
        return None
    try:
        import winreg
        for hive, key in ((winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam"),
                          (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam")):
            try:
                with winreg.OpenKey(hive, key) as k:
                    for value in ("SteamPath", "InstallPath"):
                        try:
                            path = winreg.QueryValueEx(k, value)[0]
                            if path and os.path.isdir(path):
                                return os.path.normpath(path)
                        except OSError:
                            continue
            except OSError:
                continue
    except ImportError:
        pass
    return None


def steam_libraries() -> list[str]:
    root = _steam_root()
    libs = [root] if root else []
    if root:
        vdf = os.path.join(root, "steamapps", "libraryfolders.vdf")
        try:
            with open(vdf, encoding="utf-8", errors="replace") as f:
                for m in re.finditer(r'"path"\s+"([^"]+)"', f.read()):
                    p = os.path.normpath(m.group(1).replace("\\\\", "\\"))
                    if p not in libs:
                        libs.append(p)
        except OSError:
            pass
    return libs


def find_gmod_dir(hint: str = "") -> str | None:
    """Return the GarrysMod install folder (containing bin/ and garrysmod/)."""
    candidates = []
    if hint:
        # Accept GarrysMod/, GarrysMod/garrysmod/, .../addons/..., or bin/studiomdl.exe
        p = os.path.normpath(hint)
        while p and p != os.path.dirname(p):
            candidates.append(p)
            p = os.path.dirname(p)
    candidates += [os.path.join(lib, _GMOD_REL) for lib in steam_libraries()]
    for c in candidates:
        if os.path.isfile(os.path.join(c, "bin", "studiomdl.exe")) and \
                os.path.isdir(os.path.join(c, "garrysmod")):
            return c
    return None


def studiomdl_path(gmod_dir: str | None) -> str | None:
    if not gmod_dir:
        return None
    p = os.path.join(gmod_dir, "bin", "studiomdl.exe")
    return p if os.path.isfile(p) else None


def addons_dir(gmod_dir: str | None) -> str | None:
    if not gmod_dir:
        return None
    p = os.path.join(gmod_dir, "garrysmod", "addons")
    return p if os.path.isdir(p) else None

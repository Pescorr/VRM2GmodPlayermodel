"""Read-only access to .unitypackage files (gzip tar of GUID folders).

Layout::

    <guid>/pathname    first line = "Assets/.../file.ext" (UTF-8)
    <guid>/asset.meta  Unity YAML importer settings
    <guid>/asset       the file itself (absent for folders)

Never calls extractall: member names are validated and assets are written
under ASCII GUID file names so Japanese paths never reach studiomdl/VTF tools.
"""

import os
import re
import tarfile

_GUID_RE = re.compile(r"^[0-9a-f]{32}$")
_TEXT_EXTS = (".mat", ".anim", ".prefab", ".controller", ".asset", ".meta")
MAX_ASSET_BYTES = 256 * 1024 * 1024


class UnityPackage:
    """Index over one .unitypackage. Text assets are read lazily in one pass."""

    def __init__(self, path: str):
        self.path = path
        self.entries: dict[str, dict] = {}
        self._text_cache: dict[str, str] = {}
        with tarfile.open(path, "r:gz") as tar:
            for member in tar:
                parts = member.name.replace("\\", "/").strip("./").split("/")
                if len(parts) != 2 or not _GUID_RE.match(parts[0]):
                    continue
                guid, kind = parts
                entry = self.entries.setdefault(
                    guid, {"pathname": "", "meta": None, "size": 0})
                if kind == "pathname" and member.isfile():
                    raw = tar.extractfile(member).read().decode("utf-8", "replace")
                    entry["pathname"] = raw.splitlines()[0].strip() if raw else ""
                elif kind == "asset.meta" and member.isfile():
                    entry["meta"] = tar.extractfile(member).read().decode(
                        "utf-8", "replace")
                elif kind == "asset" and member.isfile():
                    entry["size"] = member.size
        # Drop folders / entries without a usable path
        self.entries = {g: e for g, e in self.entries.items() if e["pathname"]}

    # ------------------------------------------------------------- lookups
    def find_by_ext(self, ext: str) -> list[str]:
        ext = ext.lower()
        return [g for g, e in self.entries.items()
                if e["pathname"].lower().endswith(ext)]

    def pathname(self, guid: str) -> str:
        entry = self.entries.get(guid)
        return entry["pathname"] if entry else ""

    def meta(self, guid: str) -> str:
        entry = self.entries.get(guid)
        return (entry or {}).get("meta") or ""

    # ------------------------------------------------------------- content
    def read_texts(self, guids) -> dict[str, str]:
        """Read several text assets in a single tar pass (gzip has no seek)."""
        wanted = {g for g in guids if g in self.entries and g not in self._text_cache}
        if wanted:
            with tarfile.open(self.path, "r:gz") as tar:
                for member in tar:
                    parts = member.name.replace("\\", "/").strip("./").split("/")
                    if (len(parts) == 2 and parts[1] == "asset"
                            and parts[0] in wanted and member.isfile()):
                        self._text_cache[parts[0]] = tar.extractfile(
                            member).read().decode("utf-8", "replace")
        return {g: self._text_cache.get(g, "") for g in guids}

    def read_text(self, guid: str) -> str:
        return self.read_texts([guid]).get(guid, "")

    def extract_assets(self, guids, dest_dir: str) -> dict[str, str]:
        """Write binary assets as ``<dest>/<guid><ext>``. Returns guid → path."""
        os.makedirs(dest_dir, exist_ok=True)
        out = {}
        wanted = {g for g in guids if g in self.entries}
        for g in list(wanted):
            ext = os.path.splitext(self.entries[g]["pathname"])[1].lower()
            dest = os.path.join(dest_dir, g + ext)
            if os.path.isfile(dest) and os.path.getsize(dest) == self.entries[g]["size"]:
                out[g] = dest
                wanted.discard(g)
        if wanted:
            with tarfile.open(self.path, "r:gz") as tar:
                for member in tar:
                    parts = member.name.replace("\\", "/").strip("./").split("/")
                    if (len(parts) != 2 or parts[1] != "asset"
                            or parts[0] not in wanted or not member.isfile()):
                        continue
                    if member.size > MAX_ASSET_BYTES:
                        continue
                    g = parts[0]
                    ext = os.path.splitext(self.entries[g]["pathname"])[1].lower()
                    dest = os.path.join(dest_dir, g + ext)
                    with tar.extractfile(member) as src, open(dest, "wb") as dst:
                        while True:
                            chunk = src.read(1 << 20)
                            if not chunk:
                                break
                            dst.write(chunk)
                    out[g] = dest
        return out

    def summary(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for e in self.entries.values():
            ext = os.path.splitext(e["pathname"])[1].lower() or "(none)"
            counts[ext] = counts.get(ext, 0) + 1
        return dict(sorted(counts.items(), key=lambda kv: -kv[1]))

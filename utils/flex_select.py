"""Choose which shape keys become Source flexes (limit, priority, dedup).

studiomdl aborts with "Too many flex controllers, max 96" and silently
misbehaves on duplicate flex names, so every export path runs through
``select_flex`` before the QC/VTA are written.

Priority (lower = kept first):
  0  VRC Avatar Descriptor viseme / eyelid → aa ee ih oh ou blink
  1  driven by the avatar's own FX animations (unitypackage .anim)
  2  recognised standard expression (VRM / MMD / romaji names)
  3  everything else, in mesh order
Excluded: separators ("-----mouth"), names with no ASCII left after
symbol mapping, and flex-name duplicates of a higher-priority entry.
No bpy dependency.
"""

import re

from ..data.flex_mapping import (
    GMOD_FLEX_LIMIT,
    get_flex_target,
    sanitize_flex_name,
)

# "-----mouth" style rulers, and "-clothes" / "-MMD-" / "=eye=" headings
_SEPARATOR_RE = re.compile(r"^\s*(([-=_~＝ー─━・.]){3,}|[-=＝])")
_SYMBOLS = {
    ">": "gt", "<": "lt", "^": "hat", "~": "tilde", "!": "ex", "?": "q",
    "*": "star", "+": "plus", "=": "eq", "@": "at", "&": "and", "%": "pct",
    "#": "hash", "ω": "w", "▲": "tri", "△": "tri", "○": "o", "×": "x",
    "♡": "heart", "☆": "star", "★": "star", "♪": "note",
}

PRIORITY_LABELS = {0: "viseme/まばたき", 1: "アニメ使用", 2: "標準名", 3: "その他"}

# Within one priority, expression-like shapes beat body-shape tweaks, and the
# name breaks ties so the result does not depend on mesh join order.
_FACIAL_RE = re.compile(r"(eye|mouth|brow|cheek|tongue|tear|blush|pupil|lip|teeth|"
                        r"smile|wink|blink|ahoge|jito|anger|sad|happy|surpris|cry)",
                        re.IGNORECASE)
_BODY_RE = re.compile(r"(shrink|breast|bust|bote|belly|nipple|hip|thigh|leg|arm|waist|"
                      r"body|loli|chin|nose|kogao|_off$|^off_|hide)", re.IGNORECASE)


def _facial_rank(name: str) -> int:
    if _FACIAL_RE.search(name):
        return 0
    if _BODY_RE.search(name):
        return 2
    return 1


_KANA = {
    "あ": "a", "い": "i", "う": "u", "え": "e", "お": "o",
    "か": "ka", "き": "ki", "く": "ku", "け": "ke", "こ": "ko",
    "さ": "sa", "し": "shi", "す": "su", "せ": "se", "そ": "so",
    "た": "ta", "ち": "chi", "つ": "tsu", "て": "te", "と": "to",
    "な": "na", "に": "ni", "ぬ": "nu", "ね": "ne", "の": "no",
    "は": "ha", "ひ": "hi", "ふ": "fu", "へ": "he", "ほ": "ho",
    "ま": "ma", "み": "mi", "む": "mu", "め": "me", "も": "mo",
    "や": "ya", "ゆ": "yu", "よ": "yo",
    "ら": "ra", "り": "ri", "る": "ru", "れ": "re", "ろ": "ro",
    "わ": "wa", "を": "wo", "ん": "n",
    "が": "ga", "ぎ": "gi", "ぐ": "gu", "げ": "ge", "ご": "go",
    "ざ": "za", "じ": "ji", "ず": "zu", "ぜ": "ze", "ぞ": "zo",
    "だ": "da", "ぢ": "ji", "づ": "zu", "で": "de", "ど": "do",
    "ば": "ba", "び": "bi", "ぶ": "bu", "べ": "be", "ぼ": "bo",
    "ぱ": "pa", "ぴ": "pi", "ぷ": "pu", "ぺ": "pe", "ぽ": "po",
    "ぁ": "a", "ぃ": "i", "ぅ": "u", "ぇ": "e", "ぉ": "o", "ゔ": "vu",
}
_SMALL_Y = {"ゃ": "ya", "ゅ": "yu", "ょ": "yo"}


def _kata_to_hira(ch: str) -> str:
    code = ord(ch)
    return chr(code - 0x60) if 0x30A1 <= code <= 0x30F6 else ch


def _romanize(name: str) -> str:
    """Kana → romaji, symbols → words, other non-ASCII → dropped + hash.

    Keeps expressions like "じと目" / "ω" instead of excluding them
    (Zundamon lost 30 of 59 shape keys to the old ASCII-only rule).
    """
    import unicodedata
    import zlib
    text = unicodedata.normalize("NFKC", name)
    out, lost, geminate = [], False, False
    chars = [_kata_to_hira(c) for c in text]
    i = 0
    while i < len(chars):
        c = chars[i]
        nxt = chars[i + 1] if i + 1 < len(chars) else ""
        if c in ("っ",):
            geminate = True
        elif c == "ー":
            pass  # long vowel mark: dropped
        elif c in _KANA:
            r = _KANA[c]
            if nxt in _SMALL_Y and r.endswith("i") and len(r) > 1:
                if r in ("shi", "chi", "ji"):
                    r = r[:-1] + _SMALL_Y[nxt][1:]      # しゃ → sha, じょ → jo
                else:
                    r = r[:-1] + _SMALL_Y[nxt]          # きゃ → kya
                i += 1
            if geminate and r[0] not in "aiueon":
                r = r[0] + r
            geminate = False
            out.append(r)
        elif c in _SYMBOLS:
            out.append(f"_{_SYMBOLS[c]}_")
        elif c.isascii():
            out.append(c)
        else:
            lost = True
            out.append("_")
        i += 1
    base = sanitize_flex_name("".join(out))
    if base == "flex":
        base = ""
    if lost or not base:
        tag = format(zlib.crc32(name.encode("utf-8")) & 0xFFFF, "04x")
        # Only okurigana left (口角上げ → "ge") is misleading: use the hash alone
        base = f"{base}_{tag}" if len(base) > 2 else f"jp_{tag}"
    return base


def norm_key(name: str) -> str:
    """Comparison key tolerant of mesh_prepare's underscore stripping."""
    return name.replace("_", "").replace(" ", "").lower()


def _symbol_name(name: str) -> str:
    out = []
    for ch in name:
        mapped = _SYMBOLS.get(ch)
        out.append(f"_{mapped}_" if mapped else ch)
    return sanitize_flex_name("".join(out))


def _has_ascii(name: str) -> bool:
    return re.search(r"[A-Za-z0-9]", name) is not None


def select_flex(shape_names, original_names=None, hints=None,
                limit: int = GMOD_FLEX_LIMIT) -> dict:
    """Return a selection plan for the given shape key names (Basis excluded).

    Parameters
    ----------
    shape_names : list[str]
        Current shape key names, in mesh order.
    original_names : dict[str, str] | None
        current name → name before mesh_prepare stripped underscores.
    hints : dict | None
        ``{"visemes": {flex: shape}, "blink": shape|None, "anim_shapes": [...]}``
    """
    original_names = original_names or {}
    hints = hints or {}
    viseme_by_key = {norm_key(shape): flex
                     for flex, shape in (hints.get("visemes") or {}).items() if shape}
    blink = hints.get("blink")
    if blink:
        viseme_by_key.setdefault(norm_key(blink), "blink")
    anim_keys = {norm_key(s) for s in hints.get("anim_shapes") or []}

    entries = []
    romanized = []
    excluded = {"separator": [], "no_ascii": [], "duplicate": []}
    for index, name in enumerate(shape_names):
        orig = original_names.get(name, name)
        key = norm_key(name)
        if _SEPARATOR_RE.match(orig):
            excluded["separator"].append(orig)
            continue
        target = viseme_by_key.get(key)
        if target:
            priority = 0
        else:
            std, _ = get_flex_target(name)
            if std == 'NONE' and orig != name:
                std, _ = get_flex_target(orig)
            priority = 1 if key in anim_keys else (2 if std != 'NONE' else 3)
            target = std if std != 'NONE' else None
        if target:
            flex_name, flex_target = target, target
        elif orig.isascii():
            flex_name, flex_target = _symbol_name(orig), 'CUSTOM'
        else:
            flex_name, flex_target = _romanize(orig), 'CUSTOM'
            romanized.append(f"{orig}→{flex_name}")
        entries.append({"shape": name, "original": orig, "index": index,
                        "priority": priority, "flex_target": flex_target,
                        "flex_name": flex_name})

    entries.sort(key=lambda e: (e["priority"], _facial_rank(e["original"]),
                                e["original"].lower()))
    used = set()
    unique = []
    for e in entries:
        fname = e["flex_name"]
        if fname in used:
            if e["flex_target"] != 'CUSTOM':
                # A second shape mapping to the same standard flex: keep the first.
                excluded["duplicate"].append(f"{e['original']}→{fname}")
                continue
            n = 2
            while f"{fname}_{n}" in used:
                n += 1
            fname = f"{fname}_{n}"
            e["flex_name"] = fname
        used.add(fname)
        unique.append(e)

    kept, dropped = unique[:limit], unique[limit:]
    kept.sort(key=lambda e: e["original"].lower())  # QC order independent of join order
    counts = {p: sum(1 for e in kept if e["priority"] == p) for p in PRIORITY_LABELS}
    return {"kept": kept, "dropped": dropped, "excluded": excluded,
            "counts": counts, "candidates": len(unique), "limit": limit,
            "total_shapes": len(shape_names), "romanized": romanized}


def format_report(plan: dict) -> list[str]:
    """Human-readable lines for conversion_log.txt."""
    c = plan["counts"]
    lines = [
        f"  Flex選択: Shape Key {plan['total_shapes']}個 → 候補{plan['candidates']} → "
        f"採用{len(plan['kept'])} (上限{plan['limit']}; "
        + " / ".join(f"{PRIORITY_LABELS[p]} {c[p]}" for p in PRIORITY_LABELS) + ")",
    ]
    ex = plan["excluded"]
    lines.append(f"  Flex除外: 区切り{len(ex['separator'])} / 重複{len(ex['duplicate'])}")
    if plan.get("romanized"):
        lines.append(f"  Flex名ローマ字化({len(plan['romanized'])}): "
                     + ", ".join(plan["romanized"]))
    if ex["duplicate"]:
        lines.append("    重複: " + ", ".join(ex["duplicate"]))
    if plan["dropped"]:
        lines.append(f"  ⚠ Flex間引き({len(plan['dropped'])}): "
                     + ", ".join(e["original"] for e in plan["dropped"]))
    return lines

"""Plain-Python checks for the unitypackage reader (no Blender needed).

    python -I tests/test_unitypackage.py <package.unitypackage> [...]

Prints the collected hints so the result can be pasted into experiment logs.
"""

import importlib.util
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _load(name):
    # Load utils modules without importing the addon package (which needs bpy).
    spec = importlib.util.spec_from_file_location(
        f"vrm2gmod_utils.{name}", os.path.join(ROOT, "utils", f"{name}.py"),
        submodule_search_locations=None)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def main(paths):
    import types
    pkg_ns = types.ModuleType("vrm2gmod_utils")
    pkg_ns.__path__ = [os.path.join(ROOT, "utils")]
    sys.modules["vrm2gmod_utils"] = pkg_ns
    _load("unity_yaml")
    up = _load("unitypackage")
    uh = _load("unity_hints")
    for path in paths:
        pkg = up.UnityPackage(path)
        hints = uh.collect_hints(pkg)
        print("=" * 70)
        print(path)
        for line in hints["log"]:
            print("  " + line)
        for w in hints["warnings"]:
            print("  WARN " + w)
        print("  materials:")
        for name, m in hints["materials"].items():
            print(f"    {name!r} -> {m['mat']} -> {m['png'] or '(no _MainTex)'} [{m['source']}]")
        print("  human sample:", hints["human"][:4], "...")
        print(f"  anim_shapes ({len(hints['anim_shapes'])}):",
              hints["anim_shapes"][:12], "...")
        print("  toggles:", hints["toggles"])
        assert hints["fbx_guid"], "FBX not found"
        assert len(hints["human"]) >= 15, "humanoid map too small"
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

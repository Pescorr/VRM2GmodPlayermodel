"""Measure how far the arms sink into the body in a GMod-like pose and find
the extra UpperArm spread (degrees) that keeps them outside.

Why: proportions.smd keeps male_07 bone rotations, so GMod animations swing
the arms at the same angles as the slim HL2 citizen. Chibi bodies, puffy
sleeves and wide jackets then swallow the arms. An extra rotation about the
UpperArm's local Z in proportions.smd spreads the arms in *every* animation
(verified in HLMV with walk_all, 2026-12-11, Thalion: +Z on both sides).

Method (Blender, after A-pose conversion):
  1. Classify vertices by dominant bone: arm (UpperArm/Forearm/Hand/Finger)
     vs torso (Pelvis/Spine*/Thigh/Calf).
  2. Build a BVH of torso faces at rest.
  3. Lower each UpperArm in the frontal plane to HANG_DEG - spread below
     horizontal and count arm test points that lie behind the nearest torso
     surface (inside the body).
  4. The smallest spread whose penetration ratio ≤ TARGET_RATIO (or within
     PLATEAU_MARGIN of the best achievable ratio) wins, + MARGIN_DEG.

Methods (the arm_spread_mode setting):
  TYPE_A  test points = arm VERTICES. FROZEN: this produced the builds that
          were checked in GMod on 2026-12-11 (Thalion, Akane, Luming,
          usaginikuv2, ...). Do not change its behaviour — add a new type.
  TYPE_B  test points = area-weighted points on the arm SURFACE. Measures
          low-poly arms properly (nanairo 3.7% → 10% at 0°). Experimental.
"""

import math

import bpy
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

# Approximate angle of the upper arm below horizontal in HL2 idle/walk.
HANG_DEG = 80.0
TARGET_RATIO = 0.03  # Akane: 15° gives 2.1% and looks clear in Blender/HLMV
STEP_DEG = 2.5
MAX_SPREAD_DEG = 25.0
MARGIN_DEG = 2.5
SHOULDER_SKIP = 0.5
PLATEAU_MARGIN = 0.02  # within 2 points of the best achievable ratio counts as "clear"

_ARM_KEYS = ("UpperArm", "Forearm", "Hand", "Finger", "Ulna", "Wrist", "Bicep", "Elbow")
_TORSO_KEYS = ("Pelvis", "Spine", "Thigh", "Calf")


def _classify(mesh_obj):
    """vertex index → 'L' / 'R' (arm side) or 'T' (torso) by dominant weight."""
    names = {vg.index: vg.name for vg in mesh_obj.vertex_groups}
    cls = {}
    for v in mesh_obj.data.vertices:
        best, best_w = None, 0.0
        for g in v.groups:
            if g.weight > best_w:
                best, best_w = names.get(g.group), g.weight
        if not best:
            continue
        if any(k in best for k in _ARM_KEYS):
            if "_L_" in best:
                cls[v.index] = 'L'
            elif "_R_" in best:
                cls[v.index] = 'R'
        elif any(k in best for k in _TORSO_KEYS):
            cls[v.index] = 'T'
    return cls


SAMPLES_PER_ARM = 4000


def _surface_samples(polys, rest, side_verts, count=SAMPLES_PER_ARM):
    """Area-weighted barycentric points on faces made only of *side_verts*.

    Returned as ((a, b, c), (wa, wb, wc)) so the same points can be rebuilt
    from any posed vertex positions. Deterministic (fixed seed).
    """
    import random
    rng = random.Random(1234)
    tris, areas = [], []
    for p in polys:
        if len(p) < 3 or not all(v in side_verts for v in p):
            continue
        for k in range(1, len(p) - 1):  # fan triangulation
            a, b, c = p[0], p[k], p[k + 1]
            area = (rest[b] - rest[a]).cross(rest[c] - rest[a]).length * 0.5
            if area > 0:
                tris.append((a, b, c))
                areas.append(area)
    total = sum(areas)
    if not tris or total <= 0:
        return []
    samples = []
    for tri, area in zip(tris, areas):
        n = max(1, round(count * area / total))
        for _ in range(n):
            r1, r2 = rng.random(), rng.random()
            if r1 + r2 > 1.0:
                r1, r2 = 1.0 - r1, 1.0 - r2
            samples.append((tri, (1.0 - r1 - r2, r1, r2)))
    return samples


def _evaluated_coords(mesh_obj):
    depsgraph = bpy.context.evaluated_depsgraph_get()
    eval_obj = mesh_obj.evaluated_get(depsgraph)
    mesh = eval_obj.to_mesh()
    mw = mesh_obj.matrix_world
    coords = [mw @ v.co for v in mesh.vertices]
    polys = [tuple(p.vertices) for p in mesh.polygons]
    eval_obj.to_mesh_clear()
    return coords, polys


def _hang_angles():
    """Test hang angle(s); env VRM2GMOD_ARM_HANG="80,88" overrides (experiments)."""
    import os
    raw = os.environ.get("VRM2GMOD_ARM_HANG", "")
    try:
        vals = [float(v) for v in raw.split(",") if v.strip()]
    except ValueError:
        vals = []
    return vals or [HANG_DEG]


def _pose_arms(armature, spread_deg, hang_deg=None):
    """Rotate both UpperArms (world space, frontal plane) to the test angle."""
    target_below = math.radians((hang_deg or HANG_DEG) - spread_deg)
    for side in ("L", "R"):
        pb = armature.pose.bones.get(f"ValveBiped.Bip01_{side}_UpperArm")
        child = armature.pose.bones.get(f"ValveBiped.Bip01_{side}_Forearm")
        if pb is None or child is None:
            continue
        aw = armature.matrix_world
        head = aw @ pb.head
        d = (aw @ child.head) - head
        if d.length < 1e-6:
            continue
        lateral = 1.0 if d.x >= 0 else -1.0
        target = Vector((lateral * math.cos(target_below), 0.0, -math.sin(target_below)))
        rot_world = d.normalized().rotation_difference(target)
        # pose_bone.matrix is in armature space: conjugate by the object rotation
        q_obj = aw.to_quaternion()
        rot_a = (q_obj.inverted() @ rot_world @ q_obj).to_matrix().to_4x4()
        head_a = pb.head.copy()
        pb.matrix = Matrix.Translation(head_a) @ rot_a @ Matrix.Translation(-head_a) @ pb.matrix
        bpy.context.view_layer.update()


def _reset_pose(armature):
    for pb in armature.pose.bones:
        pb.location = (0, 0, 0)
        pb.rotation_quaternion = (1, 0, 0, 0)
        pb.rotation_euler = (0, 0, 0)
        pb.scale = (1, 1, 1)
    bpy.context.view_layer.update()


def measure(armature, mesh_obj, spreads=None, method="TYPE_A") -> dict:
    """Return {'spread': chosen deg, 'table': [(deg, ratio_L, ratio_R)], ...}.

    method: "TYPE_A" (vertices, frozen) or "TYPE_B" (surface samples).
    """
    if spreads is None:
        n = int(MAX_SPREAD_DEG / STEP_DEG)
        spreads = [i * STEP_DEG for i in range(n + 1)]
    cls = _classify(mesh_obj)
    torso = {i for i, c in cls.items() if c == 'T'}
    _reset_pose(armature)
    rest, polys = _evaluated_coords(mesh_obj)
    # The armpit always touches the body whatever the angle; only judge arm
    # vertices farther than SHOULDER_SKIP × upper-arm length from the shoulder.
    arm_l, arm_r = [], []
    aw = armature.matrix_world
    for side, bucket in (("L", arm_l), ("R", arm_r)):
        ua = armature.data.bones.get(f"ValveBiped.Bip01_{side}_UpperArm")
        fa = armature.data.bones.get(f"ValveBiped.Bip01_{side}_Forearm")
        if ua is None or fa is None:
            continue
        shoulder = aw @ ua.head_local
        skip = ((aw @ fa.head_local) - shoulder).length * SHOULDER_SKIP
        bucket += [i for i, c in cls.items()
                   if c == side and (rest[i] - shoulder).length > skip]
    if not arm_l or not arm_r or not torso:
        return {"spread": 0.0, "table": [], "reason": "腕または胴体の頂点を分類できません"}
    torso_polys = [p for p in polys if all(v in torso for v in p)]
    bvh = BVHTree.FromPolygons(rest, torso_polys)
    height = max(c.z for c in rest) - min(c.z for c in rest)
    max_dist = height * 0.08  # ignore far-away nearest hits

    # Judge points spread over the arm SURFACE (area-weighted), not just its
    # vertices: on low-poly arms (nanairo: 271 verts) a face can pass through
    # the body while every vertex stays outside, so vertex counts read ~0%.
    samples_l = samples_r = []
    if method == "TYPE_B":
        samples_l = _surface_samples(polys, rest, set(arm_l))
        samples_r = _surface_samples(polys, rest, set(arm_r))
    if not samples_l or not samples_r:  # TYPE_A: the vertices themselves
        samples_l = [((i, i, i), (1.0, 0.0, 0.0)) for i in arm_l]
        samples_r = [((i, i, i), (1.0, 0.0, 0.0)) for i in arm_r]

    def ratio(coords, samples):
        inside = 0
        for (a, b, c), (wa, wb, wc) in samples:
            co = coords[a] * wa + coords[b] * wb + coords[c] * wc
            loc, normal, _fi, dist = bvh.find_nearest(co, max_dist)
            if loc is not None and (co - loc).dot(normal) < 0:
                inside += 1
        return inside / len(samples)

    if bpy.context.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')
    table = []
    try:
        hangs = _hang_angles() if method == "TYPE_B" else [HANG_DEG]  # TYPE_A frozen
        for s in spreads:
            # worst case over the tested hang angles
            rl = rr = 0.0
            for hang in hangs:
                _reset_pose(armature)
                _pose_arms(armature, s, hang)
                coords, _ = _evaluated_coords(mesh_obj)
                rl = max(rl, ratio(coords, samples_l))
                rr = max(rr, ratio(coords, samples_r))
            table.append((s, rl, rr))
            if max(rl, rr) == 0.0:
                break  # cannot get better
    finally:
        _reset_pose(armature)
    # Some outfits keep a constant overlap whatever the angle (robe sleeves
    # inside a cloak, Lulu ~12%). Aim for "no longer improving" instead of
    # an absolute 3%, otherwise the search runs into the cap and over-spreads.
    floor = min(max(rl, rr) for _s, rl, rr in table)
    threshold = max(TARGET_RATIO, floor + PLATEAU_MARGIN)
    chosen = next(s for s, rl, rr in table if max(rl, rr) <= threshold)
    if chosen == 0:
        spread = 0.0
        reason = "補正不要"
    else:
        spread = min(chosen + MARGIN_DEG, MAX_SPREAD_DEG)
        if threshold > TARGET_RATIO:
            reason = (f"{chosen:.1f}°で頭打ち(最小{floor*100:.1f}%+{PLATEAU_MARGIN*100:.0f}pt以内; "
                      f"服の重なりなど角度で消えない分) → 余裕{MARGIN_DEG}°")
        else:
            reason = f"{chosen:.1f}°でめり込み{TARGET_RATIO*100:.0f}%以下 → 余裕{MARGIN_DEG}°"
    return {"spread": spread, "table": table, "reason": reason, "method": method,
            "arm_verts": (len(arm_l), len(arm_r)), "torso_faces": len(torso_polys),
            "samples": (len(samples_l), len(samples_r)), "hang_deg": HANG_DEG}


def format_report(result: dict) -> list[str]:
    lines = [f"  腕の開き補正: {result['spread']:.1f}° [{result.get('method', 'TYPE_A')}] "
             f"({result.get('reason', '')}; "
             f"想定の腕の下げ角 {result.get('hang_deg', HANG_DEG):.0f}°)"]
    if result.get("table"):
        cells = ", ".join(f"{s:.1f}°:L{rl*100:.1f}%/R{rr*100:.1f}%"
                          for s, rl, rr in result["table"])
        lines.append(f"    めり込み率(開き角:左/右) {cells}")
    if result.get("arm_verts"):
        sm = result.get("samples") or (0, 0)
        lines.append(f"    測定対象: 腕頂点 L{result['arm_verts'][0]}/R{result['arm_verts'][1]}, "
                     f"表面の測定点 L{sm[0]}/R{sm[1]}, 胴体面 {result['torso_faces']}")
    return lines

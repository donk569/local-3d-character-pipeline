"""阶段三：导入 GLB → 归一化 → 减面 → 测量体型 → 生成骨架 → 蒙皮 → 渲染验收图

用法（Blender 后台）：
    blender -b --python rig.py -- --glb D:/x/model.glb --out D:/x/rig.blend \
        --height 1.8 --faces 80000 --outdir D:/x/preview --metrics D:/x/metrics.json
"""
import bpy
import bmesh
import json
import math
import os
import sys
import traceback
from mathutils import Vector

HERE = os.path.dirname(os.path.abspath(__file__))
# 绑骨/测量脚本默认用仓库内自带的 skill_scripts（可用 CHARPIPE_SCRIPTS 覆盖）
SKILL = os.environ.get("CHARPIPE_SCRIPTS") or os.path.join(HERE, "skill_scripts")
if not os.path.isdir(SKILL):
    SKILL = r"C:\Users\lenovo\.workbuddy\skills\blender-character-pipeline\scripts"
if SKILL not in sys.path:
    sys.path.insert(0, SKILL)

import measure      # noqa: E402
import archetypes   # noqa: E402
import rig_build    # noqa: E402
import weights      # noqa: E402
import fit_rig      # noqa: E402


def argv():
    a = sys.argv
    a = a[a.index("--") + 1:] if "--" in a else []
    d = {}
    i = 0
    while i < len(a):
        if a[i].startswith("--"):
            k = a[i][2:]
            d[k] = a[i + 1] if i + 1 < len(a) and not a[i + 1].startswith("--") else "1"
            i += 2 if i + 1 < len(a) and not a[i + 1].startswith("--") else 1
        else:
            i += 1
    return d


def log(*a):
    print("[rig]", *a, flush=True)


def setup_scene():
    bpy.ops.wm.read_homefile(use_empty=True)


def import_glb(path):
    bpy.ops.import_scene.gltf(filepath=path)
    meshes = [o for o in bpy.context.scene.objects if o.type == "MESH"]
    if not meshes:
        raise RuntimeError("GLB 里没有网格")
    # 合并所有网格
    if len(meshes) > 1:
        bpy.ops.object.select_all(action="DESELECT")
        for o in meshes:
            o.select_set(True)
        bpy.context.view_layer.objects.active = meshes[0]
        bpy.ops.object.join()
    obj = bpy.context.view_layer.objects.active
    obj.name = "Character"
    return obj


def clean_mesh(obj):
    """去掉重叠薄片 / 退化面，AI 网格常见"""
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=0.00015)
    bmesh.ops.dissolve_degenerate(bm, dist=1e-5, edges=bm.edges)
    bm.to_mesh(obj.data)
    bm.free()
    obj.data.update()


def decimate(obj, target):
    n = len(obj.data.polygons)
    if target and n > target:
        mod = obj.modifiers.new("dec", "DECIMATE")
        mod.ratio = target / float(n)
        bpy.context.view_layer.objects.active = obj
        bpy.ops.object.modifier_apply(modifier=mod.name)
        log(f"减面 {n} -> {len(obj.data.polygons)}")
    else:
        log(f"面数 {n}，不减面")


def robust_bounds(obj, pct=0.5):
    """按分位数取包围盒，忽略 AI 网格里的离群碎片"""
    co = [obj.matrix_world @ v.co for v in obj.data.vertices]
    xs = sorted(c.x for c in co)
    ys = sorted(c.y for c in co)
    zs = sorted(c.z for c in co)
    n = len(xs)
    lo = int(n * pct / 100.0)
    hi = max(lo, n - 1 - lo)
    return (Vector((xs[lo], ys[lo], zs[lo])), Vector((xs[hi], ys[hi], zs[hi])))


def normalize(obj, height):
    """缩放到目标身高、水平居中、脚底 z=0、烘焙变换（用分位数抗离群）"""
    obj.location = (0, 0, 0)
    obj.rotation_euler = (0, 0, 0)
    obj.scale = (1, 1, 1)
    bpy.context.view_layer.update()

    mn, mx = robust_bounds(obj)
    h = mx.z - mn.z
    if h <= 0:
        raise RuntimeError("网格高度为 0")
    s = float(height) / h
    obj.scale = (s, s, s)
    bpy.context.view_layer.update()

    mn, mx = robust_bounds(obj)
    cx = (mn.x + mx.x) / 2
    cy = (mn.y + mx.y) / 2
    # 先移到位，再按分位数把脚底压到 0
    obj.location = (-cx, -cy, obj.location.z)
    bpy.context.view_layer.update()
    mn, mx = robust_bounds(obj)
    obj.location.z -= mn.z
    bpy.context.view_layer.update()

    rig_build.bake_transform(obj)
    log(f"归一化：缩放 {s:.3f}，身高 {height}（分位数口径）")



def make_camera_and_lights(center, radius, out_png, angle_deg=35):
    cam_data = bpy.data.cameras.new("Cam")
    cam = bpy.data.objects.new("Cam", cam_data)
    bpy.context.scene.collection.objects.link(cam)
    cam_data.lens = 50
    # 按取景框精确计算距离：传感器 36mm，水平 fov
    half_fov = math.atan(36.0 / (2.0 * cam_data.lens))
    dist = radius / math.tan(half_fov) * 1.12
    a = math.radians(angle_deg)
    cam.location = (center.x + dist * math.sin(a) * 0.85,
                    center.y - dist * math.cos(a) * 0.85,
                    center.z + dist * 0.16)
    direction = center - cam.location
    cam.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
    bpy.context.scene.camera = cam


    sun = bpy.data.objects.new("Sun", bpy.data.lights.new("Sun", "SUN"))
    sun.data.energy = 4.0
    sun.rotation_euler = (math.radians(55), 0, math.radians(35))
    bpy.context.scene.collection.objects.link(sun)

    sun2 = bpy.data.objects.new("Fill", bpy.data.lights.new("Fill", "SUN"))
    sun2.data.energy = 1.5
    sun2.rotation_euler = (math.radians(70), 0, math.radians(-120))
    bpy.context.scene.collection.objects.link(sun2)

    w = bpy.data.worlds.new("W")
    bpy.context.scene.world = w
    w.use_nodes = True
    for n in w.node_tree.nodes:
        if n.type == "BACKGROUND":
            n.inputs[1].default_value = 1.1

    sc = bpy.context.scene
    try:
        sc.render.engine = "BLENDER_EEVEE_NEXT"
    except Exception:
        sc.render.engine = "BLENDER_EEVEE"
    sc.render.resolution_x = 720
    sc.render.resolution_y = 720
    return cam


def render_to(path):
    sc = bpy.context.scene
    os.makedirs(os.path.dirname(path), exist_ok=True)
    sc.render.filepath = path
    bpy.ops.render.render(write_still=True)
    log("渲染", path)


def bbox(objs):
    mn = Vector((1e9, 1e9, 1e9))
    mx = Vector((-1e9, -1e9, -1e9))
    for o in objs:
        if o.type != "MESH":
            continue
        for c in o.bound_box:
            w = o.matrix_world @ Vector(c)
            for i in range(3):
                mn[i] = min(mn[i], w[i])
                mx[i] = max(mx[i], w[i])
    return mn, mx


def main():
    d = argv()
    glb = d["glb"]
    out_blend = d.get("out", os.path.splitext(glb)[0] + "_rig.blend")
    height = float(d.get("height", 1.8))
    target_faces = int(d.get("faces", 80000))
    outdir = d.get("outdir", os.path.join(os.path.dirname(glb), "preview"))
    metrics_path = d.get("metrics", os.path.join(os.path.dirname(glb), "metrics.json"))

    os.makedirs(outdir, exist_ok=True)
    metrics = {"ok": False}

    try:
        setup_scene()
        obj = import_glb(glb)
        clean_mesh(obj)
        decimate(obj, target_faces)
        normalize(obj, height)

        mn, mx = robust_bounds(obj)
        center = (mn + mx) / 2
        radius = max((mx.x - mn.x) / 2, (mx.y - mn.y) / 2, (mx.z - mn.z) / 2) * 1.10
        make_camera_and_lights(center, radius, None)


        render_to(os.path.join(outdir, "01_rest.png"))

        # 测量体型
        m = measure.measure(obj)
        arch, why = measure.guess_archetype(m)
        measure.report(m, arch, why)
        metrics["measure"] = {k: (list(v) if isinstance(v, (tuple, list)) else v)
                              for k, v in m.items() if isinstance(v, (int, float, str, bool, tuple, list))}
        metrics["archetype"] = arch
        metrics["archetype_reason"] = why

        # --probe：只判定体型，不做骨架（用于提前拦掉动物/非人形）
        if d.get("probe"):
            metrics["ok"] = True
            metrics["probe_only"] = True
            with open(metrics_path, "w", encoding="utf-8") as f:
                json.dump(metrics, f, ensure_ascii=False, indent=1)
            log("PROBE_ONLY", arch, why)
            return

        # 骨架
        spec = archetypes.build_spec(m, arch)
        try:
            spec2 = fit_rig.fit_spec(spec, obj)
            fit_ok = True
        except Exception as e:
            log("落点拟合失败，沿用模板:", e)
            spec2 = spec
            fit_ok = False
        metrics["fit_rig_applied"] = fit_ok

        rig = rig_build.build_armature(spec2, name="Rig")
        rig_build.attach_mesh(obj, rig)
        stats = weights.auto_weights(obj, rig, spec2)
        metrics["weights"] = {k: v for k, v in stats.items() if isinstance(v, (int, float, bool, str))}

        feas = measure.feasibility(m, spec2)
        metrics["feasibility"] = {k: (list(v) if isinstance(v, (tuple, list)) else v)
                                  for k, v in feas.items() if isinstance(v, (int, float, str, bool, tuple, list))}

        # X 光：检查骨是否穿出体表
        try:
            check = fit_rig.check_spec(spec2, obj)
            metrics["bone_check"] = {k: (len(v) if isinstance(v, (list, tuple)) else v)
                                     for k, v in check.items() if isinstance(v, (int, float, str, bool, list, tuple))}
        except Exception as e:
            log("骨检查失败:", e)
        try:
            fit_rig.xray_render(spec2, obj, os.path.join(outdir, "02_xray"))
            log("X 光图已出")
        except Exception as e:
            log("X 光渲染失败:", e)

        bpy.ops.wm.save_as_mainfile(filepath=out_blend)
        metrics["ok"] = True
        metrics["blend"] = out_blend
    except Exception as e:
        metrics["error"] = str(e)
        log("ERROR", e)
        traceback.print_exc()
    finally:
        with open(metrics_path, "w", encoding="utf-8") as f:
            json.dump(metrics, f, ensure_ascii=False, indent=2)
        log("指标写入", metrics_path)


main()

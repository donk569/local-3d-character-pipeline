"""阶段四：在绑好的工程上生成走路循环 + 逐帧贴地 + 自检 + 预览 GIF

blender -b 03_rig.blend --python anim.py -- --outdir previews --metrics m.json --blend 04_anim.blend
"""
import json
import math
import os
import sys
import traceback

import bpy
from mathutils import Vector, Quaternion

HERE = os.path.dirname(os.path.abspath(__file__))
# 步态/求解脚本默认用仓库内自带的 skill_scripts（可用 CHARPIPE_SCRIPTS 覆盖）
SKILL = os.environ.get("CHARPIPE_SCRIPTS") or os.path.join(HERE, "skill_scripts")
if not os.path.isdir(SKILL):
    SKILL = r"C:\Users\lenovo\.workbuddy\skills\blender-character-pipeline\scripts"
if SKILL not in sys.path:
    sys.path.insert(0, SKILL)

import pipeline_common as pc  # noqa: E402

N_FRAMES = 36
FPS = 24


def argv():
    a = sys.argv
    a = a[a.index("--") + 1:] if "--" in a else []
    d = {}
    i = 0
    while i < len(a):
        if a[i].startswith("--"):
            d[a[i][2:]] = a[i + 1] if i + 1 < len(a) else "1"
            i += 2
        else:
            i += 1
    return d


def log(*a):
    print("[anim]", *a, flush=True)


def find_objects():
    rig = next((o for o in bpy.data.objects if o.type == "ARMATURE"), None)
    mesh = next((o for o in bpy.data.objects
                 if o.type == "MESH" and any(m.type == "ARMATURE" for m in o.modifiers)), None)
    if not rig or not mesh:
        raise RuntimeError("工程里找不到骨架或已挂骨架的网格")
    return rig, mesh


def mesh_min_z(mesh):
    dg = bpy.context.evaluated_depsgraph_get()
    ev = mesh.evaluated_get(dg)
    m = ev.to_mesh()
    z = min((mesh.matrix_world @ v.co).z for v in m.vertices) if m.vertices else 0.0
    ev.to_mesh_clear()
    return z


def render_frame(path):
    sc = bpy.context.scene
    sc.render.filepath = path
    bpy.ops.render.render(write_still=True)


def main():
    d = argv()
    outdir = d.get("outdir", "anim_preview")
    metrics_path = d.get("metrics", "anim_metrics.json")
    blend_out = d.get("blend", "")
    os.makedirs(outdir, exist_ok=True)
    metrics = {"ok": False}
    try:
        rig, mesh = find_objects()
        if rig.animation_data is None:
            rig.animation_data_create()
        REST3 = {b.name: b.matrix_local.to_3x3() for b in rig.data.bones}

        bpy.context.scene.render.fps = FPS

        mn_z = min((mesh.matrix_world @ v.co).z for v in mesh.data.vertices)
        mx_z = max((mesh.matrix_world @ v.co).z for v in mesh.data.vertices)
        H = mx_z - mn_z
        log(f"身高 {H:.3f}")

        def bone_len(n):
            b = rig.data.bones.get(n)
            return (b.tail_local - b.head_local).length if b else 0.0

        lt, ls = bone_len("thigh.L"), bone_len("shin.L")
        foot = rig.data.bones.get("foot.L")
        if not (lt and ls and foot):
            raise RuntimeError("骨架缺少 thigh/shin/foot，无法做步态")
        leg_len = lt + ls
        stride = min(0.28 * H, leg_len * 0.42)
        lift = min(0.09, H * 0.045)
        arm_stride = stride * 0.40
        log(f"腿长 {leg_len:.3f} 步幅 {stride:.3f} 抬脚 {lift:.3f}")

        ankle_rest = {"L": rig.data.bones["foot.L"].head_local.copy(),
                      "R": rig.data.bones["foot.R"].head_local.copy()}
        wrist_rest = {}
        for s in ("L", "R"):
            hb = rig.data.bones.get(f"hand.{s}")
            wrist_rest[s] = hb.head_local.copy() if hb else Vector((0, 0, 0))

        pc.reset_pose(rig)
        store = {}
        minz = []
        bone_names = [b.name for b in rig.pose.bones]

        for f in range(N_FRAMES + 1):
            q = 2 * math.pi * (f % N_FRAMES) / N_FRAMES
            pc.reset_pose(rig)
            for s, ph in (("L", q), ("R", q + math.pi)):
                base = ankle_rest[s]
                y = base.y + stride * math.sin(ph)
                z = base.z + max(0.0, lift * math.sin(ph))
                try:
                    pc.solve_leg(rig, REST3, s, Vector((base.x, y, z)))
                except Exception as e:
                    if f == 0:
                        log(f"solve_leg 失败，用简化摆动：{e}")
                    pc.set_rot(rig, f"thigh.{s}", rz=math.radians(18) * math.sin(ph))
                try:
                    w = wrist_rest[s]
                    pc.solve_arm(rig, REST3, s, Vector((w.x, w.y - arm_stride * math.sin(ph), w.z)))
                except Exception:
                    pass
                try:
                    pc.set_foot_flat(rig, REST3, s, 0.0)
                except Exception:
                    pass
            try:
                pc.snap_to_ground(rig, REST3, mesh, iters=3)
            except Exception:
                pass
            bpy.context.view_layer.update()
            minz.append(mesh_min_z(mesh))
            pc.record_frame(rig, store, f, bones=bone_names)

        act = pc.write_action(rig, "Walk", store, linear=False)
        if act:
            log(f"动作已写入：{act.name if hasattr(act,'name') else act}")
        sc = bpy.context.scene
        sc.frame_start, sc.frame_end = 0, N_FRAMES

        # 自检
        def ang(a, b):
            return a.rotation_difference(b).angle

        max_jump = 0.0
        for k in range(N_FRAMES):
            a, b = store[k], store[k + 1]
            for bn in a:
                if bn in b:
                    d_ = ang(Quaternion(a[bn][1]), Quaternion(b[bn][1]))
                    max_jump = max(max_jump, math.degrees(d_))
        loop_delta = 0.0
        for bn in store[0]:
            if bn in store[N_FRAMES]:
                loop_delta = max(loop_delta,
                                 math.degrees(ang(Quaternion(store[0][bn][1]),
                                                  Quaternion(store[N_FRAMES][bn][1]))))
        metrics["verify"] = {
            "min_ground_z_mm": round(min(minz) * 1000, 2),
            "max_angle_jump_deg": round(max_jump, 1),
            "loop_seam_deg": round(loop_delta, 2),
            "frames": N_FRAMES,
            "fps": FPS,
            "stride_m": round(stride, 3),
        }
        log(f"自检 最低点 {min(minz)*1000:.1f}mm 最大角跳变 {max_jump:.1f}° 接缝 {loop_delta:.2f}°")

        # 关键帧渲染
        shots = {"frame_mid": N_FRAMES // 4, "frame_quarter": N_FRAMES // 2, "frame_pass": 3 * N_FRAMES // 4}
        frames = []
        for name, fr in shots.items():
            sc.frame_set(fr)
            p = os.path.join(outdir, f"{name}.png")
            render_frame(p)
            frames.append(p)
        # 连续帧做 gif
        seq = []
        for fr in range(0, N_FRAMES, 2):
            sc.frame_set(fr)
            p = os.path.join(outdir, f"seq_{fr:02d}.png")
            sc.render.resolution_percentage = 55
            render_frame(p)
            seq.append(p)
        sc.render.resolution_percentage = 100
        try:
            from PIL import Image
            imgs = [Image.open(p).convert("RGB") for p in seq if os.path.exists(p)]
            if imgs:
                imgs[0].save(os.path.join(outdir, "anim.gif"), save_all=True,
                             append_images=imgs[1:], duration=int(1000 / (FPS / 2)), loop=0)
                log("GIF 已生成")
        except Exception as e:
            log("GIF 失败:", e)

        if blend_out:
            bpy.ops.wm.save_as_mainfile(filepath=blend_out)
            metrics["blend"] = blend_out
        metrics["ok"] = True
    except Exception as e:
        metrics["error"] = str(e)
        log("ERROR", e)
        traceback.print_exc()
    finally:
        with open(metrics_path, "w", encoding="utf-8") as f:
            json.dump(metrics, f, ensure_ascii=False, indent=2)
        log("指标写入", metrics_path)


main()

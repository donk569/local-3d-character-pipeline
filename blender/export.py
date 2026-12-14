"""阶段五：材质归一 + 导出带动画的 GLB + 清单 JSON

blender -b 04_anim.blend --python export.py -- --glb out.glb --manifest m.json --name 角色名 --image 01_image.png
"""
import datetime
import json
import os
import sys
import traceback

import bpy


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
    print("[export]", *a, flush=True)


def normalize_materials():
    """GLB 打包的 metallic/roughness 贴图会让下游渲成铬金属人，统一断开并写死数值"""
    fixed = 0
    for mat in bpy.data.materials:
        if not mat.use_nodes:
            continue
        bsdf = next((n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
        if not bsdf:
            continue
        for sock_name, value in (("Metallic", 0.0), ("Roughness", 0.62)):
            sock = bsdf.inputs.get(sock_name)
            if not sock:
                continue
            for link in list(sock.links):
                mat.node_tree.links.remove(link)
            sock.default_value = value
        fixed += 1
    return fixed


def decimate_meshes(meshes, target):
    """静态模型（没走绑骨）也要吃"面数上限"，否则混元3D 的百万面网格会原样导出成上百 MB，
    后面上色也要按百万顶点逐个采样，慢到以为卡死"""
    total = sum(len(o.data.polygons) for o in meshes)
    if not target or total <= target:
        log(f"面数 {total}，不减面")
        return total
    for o in meshes:
        n = len(o.data.polygons)
        if n < 50:
            continue
        share = max(200, int(target * n / float(total)))
        if n <= share:
            continue
        bpy.ops.object.select_all(action="DESELECT")
        o.select_set(True)
        bpy.context.view_layer.objects.active = o
        mod = o.modifiers.new("dec", "DECIMATE")
        mod.ratio = share / float(n)
        bpy.ops.object.modifier_apply(modifier=mod.name)
    new_total = sum(len(o.data.polygons) for o in meshes)
    log(f"减面 {total} -> {new_total}")
    return new_total


def main():
    d = argv()
    glb = d.get("glb", "final.glb")
    manifest_path = d.get("manifest", "manifest.json")
    name = d.get("name", "character")
    src_img = d.get("image", "")
    m = {"ok": False}
    try:
        # 没有骨骼动画时（动物/非人形只出静态），直接从模型 GLB 起场景
        if d.get("in_glb"):
            bpy.ops.wm.read_homefile(use_empty=True)
            bpy.ops.import_scene.gltf(filepath=d["in_glb"])

        rig = next((o for o in bpy.data.objects if o.type == "ARMATURE"), None)
        meshes = [o for o in bpy.data.objects if o.type == "MESH"]
        if not meshes:
            raise RuntimeError("没有网格")

        fixed = normalize_materials()
        log(f"材质归一 {fixed} 个")

        faces = sum(len(o.data.polygons) for o in meshes)
        if d.get("in_glb"):
            # 只有静态模型需要在这里减面；走绑骨工程的网格已经在 rig.py 里减过
            try:
                faces = decimate_meshes(meshes, int(d.get("faces") or 0))
            except Exception as e:
                log("减面失败，按原网格导出:", e)
        zs = [(o.matrix_world @ v.co).z for o in meshes for v in o.data.vertices]
        if not zs:
            raise RuntimeError("网格没有顶点，无法导出")
        height = round(max(zs) - min(zs), 3)

        bpy.ops.object.select_all(action="DESELECT")
        for o in meshes:
            o.select_set(True)
        if rig:
            rig.select_set(True)
            bpy.context.view_layer.objects.active = rig
        else:
            bpy.context.view_layer.objects.active = meshes[0]   # 静态模型：无骨骼也能导

        kwargs = dict(filepath=glb, export_format="GLB", use_selection=True,
                      export_animations=bool(rig), export_apply=True)
        try:
            kwargs["export_animation_mode"] = "ACTIONS"
            bpy.ops.export_scene.gltf(**kwargs)
        except TypeError:
            kwargs.pop("export_animation_mode", None)
            bpy.ops.export_scene.gltf(**kwargs)

        if not os.path.exists(glb):
            raise RuntimeError("glTF 导出失败")

        has_anim = bool(bpy.data.actions)
        manifest = {
            "character": name,
            "created_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
            "source_image": src_img,
            "generator": "local-hunyuan3d2 + blender-skill",
            "face_count": faces,
            "format": "GLB",
            "has_pbr": True,
            "has_rig": rig is not None,
            "has_anim": has_anim,
            "estimated_height_m": height,
            "known_issues": ["AI 生成的网格拓扑不规整，需重拓扑后再做精细动作",
                             "手掌单骨、无表情骨"],
            "notes": "全本地生成：ComfyUI(Flux) → 混元3D-2 → Blender 绑骨/动画",
        }
        with open(manifest_path, "w", encoding="utf-8") as f:
            json.dump(manifest, f, ensure_ascii=False, indent=2)
        m["ok"] = True
        m["manifest"] = manifest
        log(f"导出完成 {os.path.getsize(glb)/1024/1024:.1f} MB, {faces} 面")
    except Exception as e:
        m["error"] = str(e)
        log("ERROR", e)
        traceback.print_exc()
    finally:
        with open(manifest_path.replace(".json", "_status.json"), "w", encoding="utf-8") as f:
            json.dump(m, f, ensure_ascii=False, indent=2)


main()

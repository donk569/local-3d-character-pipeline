"""修模：体素重建 + 平滑，消掉 AI 生成的乱刺、薄片、自交和破洞

用法：
  blender -b --python blender/remesh.py -- --glb in.glb --out out.glb --height 0.6 --voxels 200
"""
import argparse
import os
import sys

import bpy


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    p = argparse.ArgumentParser()
    p.add_argument("--glb", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--height", type=float, default=1.0, help="模型身高（米），用于估算体素大小")
    p.add_argument("--voxels", type=int, default=200, help="沿身高方向的分辨率，越大越细但越慢")
    p.add_argument("--smooth", type=int, default=3, help="平滑迭代次数")
    return p.parse_args(argv)


def clean_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def import_glb(path):
    bpy.ops.import_scene.gltf(filepath=path)
    meshes = [o for o in bpy.context.scene.objects if o.type == "MESH"]
    if not meshes:
        raise RuntimeError("GLB 里没有网格")
    bpy.ops.object.select_all(action="DESELECT")
    for o in meshes:
        o.select_set(True)
    bpy.context.view_layer.objects.active = meshes[0]
    if len(meshes) > 1:
        bpy.ops.object.join()
    obj = bpy.context.view_layer.objects.active

    # 缩放到目标身高
    co = [obj.matrix_world @ v.co for v in obj.data.vertices]
    zmin = min(c.z for c in co)
    zmax = max(c.z for c in co)
    h = max(zmax - zmin, 1e-6)
    obj.scale = (1, 1, 1)
    s = args.height / h
    obj.scale = (s, s, s)
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    return obj


def main():
    clean_scene()
    obj = import_glb(args.glb)

    before = len(obj.data.polygons)
    voxel = max(args.height / args.voxels, 0.0005)

    print(f"[remesh] 原始 {before} 面，体素 {voxel*1000:.1f}mm，平滑 {args.smooth} 次")
    obj.data.remesh_voxel_size = voxel
    obj.data.remesh_voxel_adaptivity = 0.0
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.voxel_remesh()

    if args.smooth > 0:
        m = obj.modifiers.new("smooth", "SMOOTH")
        m.factor = 0.5
        m.iterations = args.smooth
        bpy.ops.object.modifier_apply(modifier=m.name)

    print(f"[remesh] 重建后 {len(obj.data.polygons)} 面")
    bpy.ops.object.shade_smooth()

    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    bpy.ops.export_scene.gltf(filepath=args.out, export_format="GLB",
                              use_selection=False, export_apply=True)
    print(f"[remesh] OK -> {args.out}")


args = parse_args()
main()

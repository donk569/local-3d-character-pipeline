"""把参考图按正面投影烘成顶点色，给白模上色（零额外模型）

blender -b 04_anim.blend --python vertex_color.py -- --image 01_image.png --glb out.glb
"""
import os
import sys

import bpy
from mathutils import Vector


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
    print("[vcolor]", *a, flush=True)


def load_image_pixels(path):
    img = bpy.data.images.load(path)
    w, h = img.size
    px = list(img.pixels)  # RGBA float, origin bottom-left
    return w, h, px


def sample(px, w, h, u, v):
    """u,v in [0,1]，v 从底部算"""
    x = min(w - 1, max(0, int(u * (w - 1))))
    y = min(h - 1, max(0, int(v * (h - 1))))
    i = (y * w + x) * 4
    return px[i], px[i + 1], px[i + 2], 1.0


def content_bbox(px, w, h, thr=0.94):
    """参考图里"非白背景"的包围盒，用来把模型对齐到真正的主体区域"""
    x0, y0, x1, y1 = w, h, 0, 0
    step = max(1, min(w, h) // 200)
    for y in range(0, h, step):
        for x in range(0, w, step):
            i = (y * w + x) * 4
            r, g, b = px[i], px[i + 1], px[i + 2]
            if (r + g + b) / 3 < thr:
                if x < x0: x0 = x
                if x > x1: x1 = x
                if y < y0: y0 = y
                if y > y1: y1 = y
    if x1 <= x0 or y1 <= y0:
        return 0, 0, w - 1, h - 1
    return x0, y0, x1, y1


def pick_color(px, w, h, u, v, radius=7):
    """在邻域里挑"最不像背景"的像素：白背景上的模型也能取到真实颜色"""
    best, best_score = (1.0, 1.0, 1.0), -1.0
    for dy in range(-radius, radius + 1, 3):
        for dx in range(-radius, radius + 1, 3):
            r, g, b, _ = sample(px, w, h, u + dx / w, v + dy / h)
            lum = (r + g + b) / 3
            sat = max(r, g, b) - min(r, g, b)
            score = (1.0 - lum) * 1.0 + sat * 2.2     # 越暗、越有彩度越可能是主体
            if score > best_score:
                best_score, best = score, (r, g, b)
    return best


def main():
    d = argv()
    img_path = d["image"]
    out_glb = d.get("glb", "colored.glb")
    if d.get("in_glb"):
        bpy.ops.wm.read_homefile(use_empty=True)
        bpy.ops.import_scene.gltf(filepath=d["in_glb"])
    meshes = [o for o in bpy.data.objects if o.type == "MESH"]
    if not meshes:
        raise RuntimeError("没有网格")
    w, h, px = load_image_pixels(img_path)
    bx0, by0, bx1, by1 = content_bbox(px, w, h)
    log(f"参考图 {w}x{h}，主体区域 ({bx0},{by0})-({bx1},{by1})")

    # 只给"最大那一块"上色（避免道具抢空间）
    obj = max(meshes, key=lambda o: len(o.data.vertices))
    co = [obj.matrix_world @ v.co for v in obj.data.vertices]
    xmin, xmax = min(p.x for p in co), max(p.x for p in co)
    zmin, zmax = min(p.z for p in co), max(p.z for p in co)
    span_x = max(1e-6, xmax - xmin)
    span_z = max(1e-6, zmax - zmin)

    # 新建颜色层
    if obj.data.color_attributes:
        obj.data.color_attributes.remove(obj.data.color_attributes[0])
    layer = obj.data.color_attributes.new(name="Col", type="FLOAT_COLOR", domain="POINT")

    verts = obj.data.vertices
    for idx, v in enumerate(verts):
        p = obj.matrix_world @ v.co
        u = (p.x - xmin) / span_x
        # 图像原点在左下，Blender Z 向上，直接用归一化 z
        vv = (p.z - zmin) / span_z
        # 映射到主体包围盒内（而不是整张图），避免踩到白边
        u = bx0 / w + u * (bx1 - bx0) / w
        vv = by0 / h + vv * (by1 - by0) / h
        r, g, b = pick_color(px, w, h, u, vv)
        # 背面（朝 +Y）压暗一点，做出前后区分
        n = (obj.matrix_world.to_3x3() @ v.normal).normalized()
        shade = 1.0 if n.y <= 0.15 else 0.55
        layer.data[idx].color = (r * shade, g * shade, b * shade, 1.0)

    # 材质：用顶点色驱动基础色
    mat_name = "VC_Mat"
    mat = bpy.data.materials.get(mat_name) or bpy.data.materials.new(mat_name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    attr = nt.nodes.new("ShaderNodeVertexColor")
    attr.layer_name = "Col"
    nt.links.new(attr.outputs["Color"], bsdf.inputs["Base Color"])
    bsdf.inputs["Metallic"].default_value = 0.0
    bsdf.inputs["Roughness"].default_value = 0.62
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    obj.data.materials.clear()
    obj.data.materials.append(mat)
    log("顶点色已写入", len(verts), "个顶点")

    # 导出：只导这一块网格 + 骨架/动画
    bpy.ops.object.select_all(action="DESELECT")
    for o in bpy.data.objects:
        if o.type in ("MESH", "ARMATURE"):
            o.select_set(True)
    kw = dict(filepath=out_glb, export_format="GLB", use_selection=True,
              export_animations=True, export_apply=True,
              export_vertex_color="MATERIAL", export_all_vertex_colors=True)
    try:
        bpy.ops.export_scene.gltf(**kw)
    except TypeError:
        # 不同 Blender 版本的顶点色导出参数名不一样，退化到最小集合
        kw.pop("export_vertex_color", None)
        kw.pop("export_all_vertex_colors", None)
        bpy.ops.export_scene.gltf(**kw)
    log("导出", out_glb, f"{os.path.getsize(out_glb)/1024/1024:.1f} MB")


main()

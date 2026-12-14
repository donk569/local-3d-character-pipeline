"""快速渲染一个 GLB 的单视角预览

blender -b --python preview.py -- --glb model.glb --out preview.png
"""
import bpy
import math
import os
import sys
from mathutils import Vector


def argv():
    a = sys.argv
    a = a[a.index("--") + 1:] if "--" in a else []
    d = {}
    i = 0
    while i < len(a):
        if a[i].startswith("--"):
            d[a[i][2:]] = a[i + 1] if i + 1 < len(a) else ""
            i += 2
        else:
            i += 1
    return d


d = argv()
glb = d["glb"]
out = d.get("out", os.path.splitext(glb)[0] + "_preview.png")

bpy.ops.wm.read_homefile(use_empty=True)
bpy.ops.import_scene.gltf(filepath=glb)

objs = [o for o in bpy.context.scene.objects if o.type == "MESH"]
if not objs:
    print("NO_MESH")
    sys.exit(1)

co = [o.matrix_world @ v.co for o in objs for v in o.data.vertices]
xs = sorted(c.x for c in co); ys = sorted(c.y for c in co); zs = sorted(c.z for c in co)
n = len(xs); lo = int(n * 0.005); hi = max(lo, n - 1 - lo)
mn = Vector((xs[lo], ys[lo], zs[lo])); mx = Vector((xs[hi], ys[hi], zs[hi]))
center = (mn + mx) / 2
radius = max((mx.x - mn.x) / 2, (mx.y - mn.y) / 2, (mx.z - mn.z) / 2) * 1.10

cam_data = bpy.data.cameras.new("Cam"); cam_data.lens = 50
cam = bpy.data.objects.new("Cam", cam_data)
bpy.context.scene.collection.objects.link(cam)
half_fov = math.atan(36.0 / (2 * cam_data.lens))
dist = radius / math.tan(half_fov) * 1.12
a = math.radians(35)
cam.location = (center.x + dist * math.sin(a) * 0.85,
                center.y - dist * math.cos(a) * 0.85,
                center.z + dist * 0.16)
cam.rotation_euler = (center - cam.location).to_track_quat("-Z", "Y").to_euler()
bpy.context.scene.camera = cam

sun = bpy.data.objects.new("Sun", bpy.data.lights.new("Sun", "SUN"))
sun.data.energy = 4.0
sun.rotation_euler = (math.radians(55), 0, math.radians(35))
bpy.context.scene.collection.objects.link(sun)
fill = bpy.data.objects.new("Fill", bpy.data.lights.new("Fill", "SUN"))
fill.data.energy = 1.6
fill.rotation_euler = (math.radians(70), 0, math.radians(-120))
bpy.context.scene.collection.objects.link(fill)

w = bpy.data.worlds.new("W"); bpy.context.scene.world = w; w.use_nodes = True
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
sc.render.filepath = out
bpy.ops.render.render(write_still=True)
print("PREVIEW_OK", out)

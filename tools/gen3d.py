"""本地图生 3D：Hunyuan3D-2mini 出形状，可选 Hunyuan3D-2 上贴图。

必须先装好本地环境（见 references/01-modeling.md「本地图生 3D」一节）：
    D:\\ai\\Hunyuan3D-2\\           仓库
    D:\\ai\\Hunyuan3D-2\\.venv\\     python 3.11 + torch cu124
    D:\\ai\\models\\hunyuan3d\\      权重（HF 镜像下载）

用法（用该 venv 的 python 跑，不是 Blender 的）：
    D:\\ai\\Hunyuan3D-2\\.venv\\Scripts\\python.exe gen3d.py 角色.png -o out.glb
    ... gen3d.py 角色.png -o out.glb --texture
    ... gen3d.py 角色.png -o out.glb --res 380 --steps 50 --seed 12345

显存提示：8GB 卡上 shape 用 --res 380 可以；--texture（paint）在 512 会 OOM，
用 --tex-res 256。没有 --texture 时输出无贴图的纯白网格，材质在 Blender 里补。
"""
import argparse
import os
import sys
import time

os.environ.setdefault("HF_ENDPOINT", "https://hf-mirror.com")
os.environ.setdefault("HF_HOME", r"D:\ai\models\hf-cache")

HY3D_ROOT = os.environ.get("HY3D_ROOT", r"D:\ai\Hunyuan3D-2")
if HY3D_ROOT not in sys.path:
    sys.path.insert(0, HY3D_ROOT)

LOCAL_WEIGHTS = os.environ.get("HY3D_WEIGHTS", r"D:\ai\models\hunyuan3d")
SHAPE_REPO = LOCAL_WEIGHTS if os.path.isdir(os.path.join(LOCAL_WEIGHTS, "hunyuan3d-dit-v2-mini")) else "tencent/Hunyuan3D-2mini"
SHAPE_SUBFOLDER = "hunyuan3d-dit-v2-mini"
MV_REPO = LOCAL_WEIGHTS if os.path.isdir(os.path.join(LOCAL_WEIGHTS, "hunyuan3d-dit-v2-mv")) else "tencent/Hunyuan3D-2mv"
MV_SUBFOLDER = "hunyuan3d-dit-v2-mv"
PAINT_REPO = LOCAL_WEIGHTS if os.path.isdir(os.path.join(LOCAL_WEIGHTS, "hunyuan3d-paint-v2-0-turbo")) and os.path.isdir(os.path.join(LOCAL_WEIGHTS, "hunyuan3d-delight-v2-0")) else "tencent/Hunyuan3D-2"


def parse_args():
    p = argparse.ArgumentParser()
    p.add_argument("image", nargs="?", default=None, help="单视图输入")
    p.add_argument("--front", help="三视图：正面")
    p.add_argument("--left", help="三视图：左侧")
    p.add_argument("--back", help="三视图：背面")
    p.add_argument("-o", "--out", default=None, help="输出 .glb 路径，默认与图片同目录同名")
    p.add_argument("--res", type=int, default=380, help="octree_resolution，显存不够降到 256")
    p.add_argument("--steps", type=int, default=50)
    p.add_argument("--seed", type=int, default=12345)
    p.add_argument("--texture", action="store_true", help="额外跑 paint 上贴图（慢，吃显存）")
    p.add_argument("--tex-res", type=int, default=256)
    args = p.parse_args()
    if not args.front and not args.image:
        p.error("需要位置参数 image 或 --front/--left/--back")
    return args


def main():
    args = parse_args()
    import torch
    from PIL import Image

    if not torch.cuda.is_available():
        print("[warn] CUDA 不可用，将在 CPU 上跑（极慢）")

    mv = bool(args.front)
    primary = args.front or args.image
    out = args.out or os.path.splitext(primary)[0] + ".glb"

    def load_image(path):
        img = Image.open(path)
        img = img.convert("RGBA") if img.mode in ("RGBA", "LA", "P") else img.convert("RGB")
        if img.mode == "RGB":
            from hy3dgen.rembg import BackgroundRemover

            return BackgroundRemover()(img)
        return img

    if mv:
        print("[1/3] 去背景（多视图）...")
        image = {}
        for key, path in (("front", args.front), ("left", args.left), ("back", args.back)):
            if path:
                image[key] = load_image(path)
                print(f"      {key}: {path}")
        if "front" not in image:
            raise SystemExit("多视图模式必须给 --front")
    else:
        print("[1/3] 去背景 ...")
        image = load_image(primary)

    from hy3dgen.shapegen import Hunyuan3DDiTFlowMatchingPipeline

    t0 = time.time()
    print(f"[2/3] 生成形状 (res={args.res}, steps={args.steps}, mv={mv}) ...")
    pipe = Hunyuan3DDiTFlowMatchingPipeline.from_pretrained(
        MV_REPO if mv else SHAPE_REPO,
        subfolder=MV_SUBFOLDER if mv else SHAPE_SUBFOLDER,
        variant="fp16",
    )
    mesh = pipe(
        image=image,
        num_inference_steps=args.steps,
        octree_resolution=args.res,
        num_chunks=20000,
        generator=torch.manual_seed(args.seed),
        output_type="trimesh",
    )[0]
    print(f"      形状耗时 {time.time() - t0:.1f}s，面数 {len(mesh.faces)}")
    if torch.cuda.is_available():
        print(
            f"      显存峰值 {torch.cuda.max_memory_allocated() / 2**30:.2f} GiB / "
            f"保留 {torch.cuda.max_memory_reserved() / 2**30:.2f} GiB"
        )

    if args.texture:
        print(f"[3/3] 上贴图 (tex_res={args.tex_res}) ...")
        from hy3dgen.texgen import Hunyuan3DPaintPipeline

        t0 = time.time()
        paint = Hunyuan3DPaintPipeline.from_pretrained(PAINT_REPO)
        paint_img = image["front"] if mv else image
        mesh = paint(mesh, image=paint_img, render_size=args.tex_res)
        print(f"      贴图耗时 {time.time() - t0:.1f}s")
    else:
        print("[3/3] 跳过贴图（加 --texture 开启）")

    os.makedirs(os.path.dirname(os.path.abspath(out)) or ".", exist_ok=True)
    mesh.export(out)
    print(f"OK -> {out}  总耗时 {time.time() - t0:.1f}s")


if __name__ == "__main__":
    main()

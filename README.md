# 本地 3D 角色流水线

ComfyUI(Flux) 生图 → 混元3D 出模型 → Blender 绑骨 → 走路动画 → 顶点色/GLB。全本地，五步人工确认。Windows 10/11，RTX 4060 8GB 实测可跑。

## 下载

- [项目懒人包 v1.0.1（源码+本文档，ZIP）](https://github.com/donk569/local-3d-character-pipeline/releases/latest/download/local-3d-character-pipeline-v1.0.1.zip)
- [示例·椅子白模 GLB（8 万面，6.5MB）](https://github.com/donk569/local-3d-character-pipeline/releases/latest/download/demo_chair_white.glb)
- [示例·Q版角色白模 GLB（11MB）](https://github.com/donk569/local-3d-character-pipeline/releases/latest/download/demo_chibi_white.glb)

椅子：输入照片（左）→ 生成网格（右）

<img src="assets/samples/chair_input.png" width="330"> <img src="assets/samples/chair_model.png" width="330">

## 1. 安装

默认路径：`D:\pipeline`（项目）、`D:\comfuUI`（ComfyUI）、`D:\ai`（混元3D）、`D:\blender`。换路径见第 4 节。磁盘预留 50GB。

```bat
:: 1. 项目 + 后端
git clone https://github.com/donk569/local-3d-character-pipeline.git D:\pipeline
cd /d D:\pipeline
python -m venv py
py\Scripts\python.exe -m pip install -r requirements.txt

:: 2. ComfyUI 便携版解压到 D:\comfuUI（驱动<580 用 cu126 包，>=580 用 cu130）
::    下载地址：https://github.com/comfyanonymous/ComfyUI/releases/latest
git clone https://github.com/city96/ComfyUI-GGUF D:\comfuUI\ComfyUI\custom_nodes\ComfyUI-GGUF
xcopy /E /I D:\pipeline\comfyui_nodes\comfyui-zh-prompt-translate D:\comfuUI\ComfyUI\custom_nodes\comfyui-zh-prompt-translate
D:\comfuUI\python_embeded\python.exe -m pip install gguf sentencepiece

:: 3. 混元3D
git clone https://github.com/Tencent-Hunyuan/Hunyuan3D-2 D:\ai\Hunyuan3D-2
cd /d D:\ai\Hunyuan3D-2
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m pip install modelscope
.venv\Scripts\python.exe -m modelscope download --model Tencent-Hunyuan/Hunyuan3D-2mini --local_dir D:\ai\models\hunyuan3d
.venv\Scripts\python.exe -m modelscope download --model Tencent-Hunyuan/Hunyuan3D-2mv  --local_dir D:\ai\models\hunyuan3d
.venv\Scripts\python.exe -c "import torch;print(torch.cuda.is_available())"

:: 4. Blender 4.2+ 装到 D:\blender，保证 blender.exe 存在（绑骨脚本仓库内已带）
```

上一条命令必须输出 `True`。模型放置：

| 文件 | 目录 | 大小 | 下载 |
|---|---|---|---|
| `flux1-dev-Q4_K_S.gguf` | `ComfyUI\models\diffusion_models\` | 6.4G | [ModelScope](https://modelscope.cn/models/city96/FLUX.1-dev-gguf) |
| `t5xxl_fp8_e4m3fn.safetensors` | `ComfyUI\models\text_encoders\` | 4.6G | [ModelScope](https://modelscope.cn/models/AI-ModelScope/flux_text_encoders) |
| `clip_l.safetensors` | `ComfyUI\models\text_encoders\` | 235M | 同上 |
| `ae.safetensors` | `ComfyUI\models\vae\` | 320M | [ModelScope](https://modelscope.cn/models/AI-ModelScope/FLUX.1-dev) |
| 混元3D 权重 | `D:\ai\models\hunyuan3d\` | ~14G | 上面第 3 步命令自动下载 |
| `opus-mt-zh-en`（可选，中文长句） | `ComfyUI\models\translation\opus-mt-zh-en\` | 300M | [ModelScope](https://modelscope.cn/models/AI-ModelScope/opus-mt-zh-en) |

启动：

```bat
D:\comfuUI\start_comfyui_hidden.bat
cd /d D:\pipeline
py\Scripts\python.exe -m uvicorn app:app --host 127.0.0.1 --port 8199
```

打开 http://127.0.0.1:8199/ ，右上角三个点全绿即可。想要桌面图标：`py\Scripts\python.exe tools\make_shortcut.py`。

## 2. 使用

填提示词 → 开始生成 → 每步完成后点绿条「确认」进入下一步。产物在 `work\<任务ID>\`，网页可下载/打包。

| 阶段 | 做什么 | 产物 |
|---|---|---|
| ① 生图 | Flux GGUF，中文自动翻译；可选三视图转面图自动切分 | `01_image.png` |
| ② 图生3D | 单图用 mini，三视图用 mv；res380/50步 | `02_model.glb`、预览图 |
| ③ 绑骨 | 先测体型：人形才绑骨；四足/黏连体型自动跳过 | `03_rig.blend`、指标 |
| ④ 动画 | 走路循环、贴地、自检；③ 跳过则一起跳过 | `04_anim.blend`、GIF |
| ⑤ 导出 | 材质归一 → 减面（默认 8 万面）→ GLB + 清单；上色默认关闭 | `05_final.glb`、`05_manifest.json` |

已完成阶段可「重跑本阶段」（会清掉后面阶段产物）；失败时红条提供「重试本阶段」。任务状态落盘，服务重启会恢复。

实测耗时（RTX 4060 Laptop 8GB）：Flux 1024²/12步 ≈110s，混元3D ≈120s，体型判定 ≈35s，导出 ≈25s。

## 3. 上色说明

第五步顶点色是把参考图正面投影到模型上，**发丝/眼睛/深色会串色**，姿势不一致还会错位。默认关闭——先拿白模；要成品级颜色，导出白模后用 Blender/Substance 做贴图。

## 4. 换路径（环境变量）

| 变量 | 默认 |
|---|---|
| `PIPE_ROOT` | 项目目录（app.py 所在处） |
| `PIPE_WORK` | `<ROOT>\work` |
| `COMFY_URL` / `COMFY_DIR` | `http://127.0.0.1:8188` / `D:\comfuUI` |
| `BLENDER_EXE` / `HY3D_ROOT` / `HY3D_PY` / `HY3D_WEIGHTS` | `D:\blender\blender.exe` / `D:\ai\Hunyuan3D-2` / 其 `.venv\python.exe` / `D:\ai\models\hunyuan3d` |
| `U2NET_HOME` / `HF_HOME` | `D:\ai\models\u2net` / `D:\ai\models\hf-cache` |
| `CHARPIPE_SCRIPTS` | `blender\skill_scripts` |
| `PIPE_RETENTION_DAYS` / `PIPE_RETENTION_RUNS` | 7 / 20（最近 5 个永不自动删） |

## 5. 排错

| 现象 | 处理 |
|---|---|
| ComfyUI 没在运行 | 先起 ComfyUI，或设 `COMFY_URL` |
| ComfyUI 返回 400/节点不存在 | 装 `ComfyUI-GGUF`、复制本仓库 `comfyui_nodes\comfyui-zh-prompt-translate`，检查模型文件名 |
| 混元3D OOM | `res` 380→256，关三视图，关其他占显存程序 |
| `torch.cuda.is_available()==False` | 装 cu124 版 torch（见安装第 3 步） |
| 中文提示词无效 | 装 opus-mt-zh-en，或直接写英文 |
| 自动跳过绑骨 | 测出四足/黏连体型，设计如此；只出静态模型 |
| 日志中文乱码 | bat 已设 `chcp 65001` + `PYTHONIOENCODING=utf-8` |
| 端口 8199 占用 | `netstat -ano \| findstr 8199`，结束对应 PID |
| 服务删不掉任务目录 | 重启后启动器自动调 `tools\purge.py` |
| 任务中断 | 点「重试本阶段」，前面产物还在 |

日志：`_logs\pipeline.log`、`_logs\launcher.log`。

## 6. 目录

```
app.py                 FastAPI 五阶段调度
static/index.html      单页前端
blender/               rig/anim/export/vertex_color/preview + skill_scripts
tools/                 gen3d / split_views / purge / 快捷方式
launcher/              无窗口启动器 + 守护
comfyui_nodes/         中文提示词翻译节点
assets/samples/        示例图（GLB 在 Release）
```

## 7. 许可

代码 MIT（[LICENSE](LICENSE)）。依赖权重各有许可：**FLUX.1 [dev] 仅限非商业**，混元3D 有权重许可条款，商用请换可商用模型。第三方组件：[ComfyUI](https://github.com/comfyanonymous/ComfyUI)（GPL-3.0）、[Hunyuan3D-2](https://github.com/Tencent-Hunyuan/Hunyuan3D-2)（腾讯社区许可）、[Blender](https://www.blender.org/)（GPL）、[ComfyUI-GGUF](https://github.com/city96/ComfyUI-GGUF)（MIT）、[中文翻译节点](https://github.com/AIGODLIKE/AIGODLIKE-ComfyUI-Translation)（MIT）、[opus-mt-zh-en](https://huggingface.co/Helsinki-NLP/opus-mt-zh-en)（CC-BY-4.0）。

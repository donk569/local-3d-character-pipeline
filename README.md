# 本地 3D 角色流水线 · Local 3D Character Pipeline

> 一张图进去，一个能导入引擎的 3D 角色出来：**ComfyUI(Flux) 生图 → 混元3D 出模型 → Blender 绑骨 → 走路动画 → 上色导出 GLB**，全本地、不联网、五步人工确认。

> **English**: A fully local, Windows-only image-to-3D character pipeline — Flux via ComfyUI → Hunyuan3D-2 → Blender rig + walk cycle → colored GLB, with a human confirmation checkpoint after every stage. No cloud, no accounts, no generation credits.

[![Release](https://img.shields.io/github/v/release/donk569/local-3d-character-pipeline?style=flat-square)](https://github.com/donk569/local-3d-character-pipeline/releases/latest)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue?style=flat-square)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.11%2B-3776ab?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![Platform](https://img.shields.io/badge/platform-Windows%2010%2F11-0078d6?style=flat-square&logo=windows&logoColor=white)](#环境要求)

<p align="center">
  <img src="assets/screenshot_ui.png" alt="流水线界面" width="900">
</p>

---

## 目录

- [这是什么](#这是什么)
- [⬇️ 直接下载](#️-直接下载)
- [效果](#效果)
- [五步流程](#五步流程)
- [环境要求与实测耗时](#环境要求与实测耗时)
- [安装（5 步）](#安装5-步)
- [使用](#使用)
- [环境变量（换盘 / 换路径）](#环境变量换盘--换路径)
- [目录结构](#目录结构)
- [已知限制](#已知限制)
- [排错速查](#排错速查)
- [License 与致谢](#license-与致谢)

---

## 这是什么

一个**给自己用的**角色生产流水线，解决的是"AI 出图很爽，但要变成能用的 3D 资产还有十万八千里"这件事。

它不是又一个在线生成网站，而是把四个本地工具串成一条**可以中途停下来检查**的产线：

```
 ┌────────────┐   ┌──────────────┐   ┌────────────┐   ┌────────────┐   ┌────────────┐
 │ ① 生图      │   │ ② 图生 3D     │   │ ③ 绑骨      │   │ ④ 动画      │   │ ⑤ 上色导出  │
 │ ComfyUI    │──▶│ 混元3D-2mini  │──▶│ Blender     │──▶│ Blender    │──▶│ 顶点色+GLB  │
 │ Flux GGUF  │   │ (可选三视图)  │   │ 量体型→骨架 │   │ 步态+贴地  │   │ 清单+预览   │
 └────────────┘   └──────────────┘   └────────────┘   └────────────┘   └────────────┘
        ⛔ 确认           ⛔ 确认            ⛔ 确认           ⛔ 确认           ⛔ 收尾
```

每一步跑完都会**停住等你点确认**，产物（图片 / GLB / .blend / GIF）立刻能在网页里看到、下载、单独打包。
不满意就重跑当前这一步，后面阶段的旧产物会自动清掉，不会出现"新模型配旧动画"。

### 几个设计上的取舍

- **全本地，零云服务**：模型跑在你自己显卡上，没有账号、没有排队、没有生成额度。
- **体型先量再绑**：不做"标准人形"假设。先量接触点、裆高、腿长，判定人形 / 四足；判成四足或黏连体型就**主动跳过绑骨**，只出静态模型——硬绑只会得到插到体外的骨架和扭曲动画。
- **上色用顶点色投影，默认关着**：几秒完成，代价是精度一般（发丝/眼睛/深色会串），胜在稳定、不吃显存。要成品级颜色就走专业贴图。
- **中文提示词可用**：自带一个 ComfyUI 翻译节点，中文先过术语词典、未覆盖部分再走离线 opus-mt。

---

## ⬇️ 直接下载

不想装环境？先把成品拿走看看。

| 下载内容 | 大小 | 直链 |
|---|---|---|
| **项目懒人包**（全部源码，解压即用） | ~2.6 MB | [⬇ local-3d-character-pipeline-v1.0.1.zip](https://github.com/donk569/local-3d-character-pipeline/releases/latest/download/local-3d-character-pipeline-v1.0.1.zip) |
| **示例模型 · 椅子**（单图生成，白模 GLB，8 万面） | 6.5 MB | [⬇ demo_chair_white.glb](https://github.com/donk569/local-3d-character-pipeline/releases/latest/download/demo_chair_white.glb) |
| **示例模型 · Q 版角色**（三视图生成，白模 GLB） | 11 MB | [⬇ demo_chibi_white.glb](https://github.com/donk569/local-3d-character-pipeline/releases/latest/download/demo_chibi_white.glb) |

> 想跑完整流程，还需要下面这些**外部模型和软件**（体积太大，不可能塞进仓库）。
> 国内网络优先用 ModelScope 链接，比 HuggingFace 稳。

### 需要自己下的模型

| 用途 | 文件 | 放到 | 大小 | 下载 |
|---|---|---|---|---|
| 生图主模型 | `flux1-dev-Q4_K_S.gguf` | `ComfyUI\models\diffusion_models\` | 6.4 G | [ModelScope](https://modelscope.cn/models/city96/FLUX.1-dev-gguf) · [HF](https://huggingface.co/city96/FLUX.1-dev-gguf) |
| 文本编码器 T5 | `t5xxl_fp8_e4m3fn.safetensors` | `ComfyUI\models\text_encoders\` | 4.6 G | [ModelScope](https://modelscope.cn/models/AI-ModelScope/flux_text_encoders) |
| 文本编码器 CLIP-L | `clip_l.safetensors` | `ComfyUI\models\text_encoders\` | 235 M | 同上 |
| VAE | `ae.safetensors` | `ComfyUI\models\vae\` | 320 M | [ModelScope](https://modelscope.cn/models/AI-ModelScope/FLUX.1-dev) |
| 图生3D 主权重 | `hunyuan3d-dit-v2-mini` + `hunyuan3d-vae-v2-mini` | `D:\ai\models\hunyuan3d\` | ~7 G | [ModelScope](https://modelscope.cn/models/Tencent-Hunyuan/Hunyuan3D-2mini) |
| 图生3D 多视角 | `hunyuan3d-dit-v2-mv`（三视图模式用） | 同上 | ~7 G | [ModelScope](https://modelscope.cn/models/Tencent-Hunyuan/Hunyuan3D-2mv) |
| 中文提示词机翻（可选） | `opus-mt-zh-en` 整个目录 | `ComfyUI\models\translation\opus-mt-zh-en\` | ~300 M | [ModelScope](https://modelscope.cn/models/AI-ModelScope/opus-mt-zh-en) |

### 需要自己装的软件

| 软件 | 版本 | 下载 |
|---|---|---|
| ComfyUI 便携版 | 最新版（`cu126` / `cu130` 按显卡驱动选） | [GitHub Releases](https://github.com/comfyanonymous/ComfyUI/releases/latest) |
| ComfyUI-GGUF 节点 | 最新 | [city96/ComfyUI-GGUF](https://github.com/city96/ComfyUI-GGUF) |
| 中文界面（可选） | 最新 | [AIGODLIKE-ComfyUI-Translation](https://github.com/AIGODLIKE/AIGODLIKE-ComfyUI-Translation) |
| 混元3D-2 | 最新 | [Tencent-Hunyuan/Hunyuan3D-2](https://github.com/Tencent-Hunyuan/Hunyuan3D-2) |
| Blender | **4.2+**，实测 5.0.1 | [官网](https://www.blender.org/download/) · [阿里云镜像](https://mirrors.aliyun.com/blender/release/) |
| Python | 3.11+（实测 3.13） | [python.org](https://www.python.org/downloads/) |

---

## 效果

### 单图 → 模型

<p align="center">
  <img src="assets/samples/chair_input.png" alt="输入照片" width="320">
  <img src="assets/samples/chair_model.png" alt="生成的网格" width="320">
</p>

左边是输入照片，右边是本地混元3D-2mini 出的网格（Blender 预览渲染，未上色）。
②阶段在 8 GB 卡上约 2 分钟；下载：[demo_chair_white.glb](https://github.com/donk569/local-3d-character-pipeline/releases/latest/download/demo_chair_white.glb)。

### 三视图 → 形状更准

先让 Flux 画一张"正面/侧面/背面并排"的转面图，自动切成三张喂给多视角模型，
比分别画三次一致得多（下图右为白模预览，绳编/椅背这类细结构会糊，属正常）。

<p align="center">
  <img src="assets/samples/sheet_vs_model.png" alt="三视图与生成模型" width="820">
</p>

另一个例子：Q 版角色（三视图模式）的白模预览，也就是下载区那个 `demo_chibi_white.glb`：

<p align="center">
  <img src="assets/samples/mv_demo.png" alt="Q 版角色白模" width="300">
</p>

> **关于上色**：第 ⑤ 步的顶点色是"把参考图正面投影到模型上"的**快速近似**——
> 整体配色大致对，但发丝、眼睛、深色布料这类细节会串色或偏浅，姿势不完全一致时还会错位。
> 所以仓库不拿"上色成品"当门面。要颜色准确，建议**关掉上色导出白模**，再用 Blender / Substance / 引擎侧贴图流程处理。

---

## 五步流程

| 阶段 | 做什么 | 产物 |
|---|---|---|
| **① 生图** | ComfyUI + Flux GGUF，支持中文提示词（词典+离线机翻）；可选"三视图转面图"并自动切分 | `01_image.png`、`01_view_left/back.png` |
| **② 图生3D** | 本地混元3D-2mini（单图）或 2mv（三视图），8 G 显存用 `res=380 / steps=50` | `02_model.glb`、`02_mesh_preview.png` |
| **③ 绑骨** | 先 `--probe` 只做体型判定：**人形**才继续减面→测比例→生成骨架→蒙皮→X 光校验；四足/黏连体型自动跳过 | `03_rig.blend`、`rig_metrics.json`、`rig_preview/` |
| **④ 动画** | 走路循环：步态规划→逐帧贴地→角度/接缝自检→GIF 预览；上一步跳过则一起跳过 | `04_anim.blend`、`anim_preview/anim.gif` |
| **⑤ 上色导出** | 材质归一（去金属贴图）→ 按"面数上限"减面 → GLB + 清单；可选顶点色投影上色 | `05_final.glb`、`05_colored.glb`、`05_manifest.json` |

**接口**：每个任务落在 `work/<任务ID>/`，`run.json` 记录状态；服务重启会恢复未完成任务，
上次跑到一半的会标记为"中断"，可以直接点重试。

---

## 环境要求与实测耗时

测试机：**RTX 4060 Laptop 8 GB / 16 GB 内存 / Windows 11**。显存更小也能跑，但要降参数。

| 环节 | 参数 | 实测 |
|---|---|---|
| Flux 出图 | 1024×1024，12 步 | ~110 s（20 步 ~169 s） |
| 混元3D 单图 | res 380，50 步 | ~120 s，显存峰值 4.6 G |
| 体型判定 probe | — | 30~40 s |
| 导出（静态 8 万面） | 减面 + GLB | ~25 s |
| 顶点色上色 | 8 万面 | ~20 s |

磁盘：ComfyUI + 模型约 20 G，混元3D 权重约 14 G，Blender 约 1 G。建议预留 50 G。

> CUDA 提示：ComfyUI 官方便携包分 `cu126` / `cu130`。驱动版本低于 580 请用 `cu126`，
> 否则会报 `CUDA error: the provided PTX was compiled with an unsupported toolchain`。

---

## 安装（5 步）

完整命令版见 **[docs/INSTALL.md](docs/INSTALL.md)**，这里是要点：

### 1. 放好项目 + 装后端依赖

```bat
git clone https://github.com/donk569/local-3d-character-pipeline.git D:\pipeline
cd /d D:\pipeline
python -m venv py
py\Scripts\python.exe -m pip install -r requirements.txt
```

> 默认按 `D:\pipeline`、`D:\comfuUI`、`D:\ai`、`D:\blender` 这套目录写文档。
> 想装到别处不用改代码，设环境变量即可（见[环境变量](#环境变量换盘--换路径)）。

### 2. ComfyUI + 两个节点

1. 下 ComfyUI 便携版解压到 `D:\comfuUI`（内含 `python_embeded` 与 `ComfyUI`）。
2. 放节点：
   ```bat
   git clone https://github.com/city96/ComfyUI-GGUF D:\comfuUI\ComfyUI\custom_nodes\ComfyUI-GGUF
   xcopy /E /I D:\pipeline\comfyui_nodes\comfyui-zh-prompt-translate D:\comfuUI\ComfyUI\custom_nodes\comfyui-zh-prompt-translate
   D:\comfuUI\python_embeded\python.exe -m pip install gguf sentencepiece
   ```
3. 按上表把 Flux / T5 / CLIP / VAE 放进 `ComfyUI\models\` 对应目录。

### 3. 混元3D-2 + 权重（约 14 G）

```bat
git clone https://github.com/Tencent-Hunyuan/Hunyuan3D-2 D:\ai\Hunyuan3D-2
cd /d D:\ai\Hunyuan3D-2
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m pip install modelscope
.venv\Scripts\python.exe -m modelscope download --model Tencent-Hunyuan/Hunyuan3D-2mini --local_dir D:\ai\models\hunyuan3d
.venv\Scripts\python.exe -m modelscope download --model Tencent-Hunyuan/Hunyuan3D-2mv  --local_dir D:\ai\models\hunyuan3d
```

首次运行会自动下 `bria-rmbg` 抠图模型（走 `HF_ENDPOINT=https://hf-mirror.com`，脚本已默认）。

### 4. Blender

装 **4.2 或更高** 到 `D:\blender`（保证 `D:\blender\blender.exe` 存在）。
绑骨/步态脚本**已内置**在 `blender/skill_scripts/`，不用另外装。

### 5. 启动

```bat
rem 1) 先起 ComfyUI（无窗口）
D:\comfuUI\start_comfyui_hidden.bat

rem 2) 再起流水线
cd /d D:\pipeline
py\Scripts\python.exe -m uvicorn app:app --host 127.0.0.1 --port 8199
```

浏览器打开 **http://127.0.0.1:8199/** 。

想要"双击图标就有窗口"的桌面体验：跑一次 `py\Scripts\python.exe tools\make_shortcut.py`，
会在桌面和开始菜单生成快捷方式（内含单实例锁与掉线自动拉起）。

---

## 使用

1. 左侧填提示词（中文可以，记得保留"全身入画 · 纯白背景 · 平视 · 表面平滑"这些约束），选分辨率、步数、身高、面数上限。
2. 点 **开始生成** → ① 出图 → 绿条出现时点 **确认，进入下一阶段**。
3. ② 出模型后先看缩略图/下载 GLB 检查形状，满意再确认。
4. ③ 若日志显示"跳过绑骨"，说明测出来是四足/黏合体型——这是预期行为，继续确认即可。
5. ⑤ 默认导出**白模** `05_final.glb`；想快速看配色可以把「上色」打开，会多出一个近似的 `05_colored.glb`。
   完成后在左侧历史或 **资源目录** 里下载，面板里也能按阶段打包 zip。

**重跑**：每个已完成阶段下方有「重跑本阶段」，会先弹确认，然后清空后面阶段的产物。
**失败**：红色条会写明原因，并提供「重试本阶段」（不会重新建任务）。
**清理**：默认保留 7 天 / 最多 20 个任务、最近 5 个永不自动删，可在资源目录里手动清理。

---

## 环境变量（换盘 / 换路径）

不设也能跑（默认值就是文档里的路径）。装在别处时按需设置：

| 变量 | 默认 | 作用 |
|---|---|---|
| `PIPE_ROOT` | 本仓库目录 | 项目根（静态页、work、_logs 都在这下面） |
| `PIPE_WORK` | `<ROOT>\work` | 任务产物目录 |
| `COMFY_URL` | `http://127.0.0.1:8188` | ComfyUI 地址 |
| `COMFY_DIR` | `D:\comfuUI` | ComfyUI 便携包目录（启动器用） |
| `BLENDER_EXE` | `D:\blender\blender.exe` | Blender 可执行文件 |
| `HY3D_ROOT` | `D:\ai\Hunyuan3D-2` | 混元3D 仓库 |
| `HY3D_PY` | `<HY3D_ROOT>\.venv\Scripts\python.exe` | 混元3D 的 Python |
| `HY3D_WEIGHTS` | `D:\ai\models\hunyuan3d` | 混元3D 权重 |
| `U2NET_HOME` / `HF_HOME` | `D:\ai\models\u2net` / `...\hf-cache` | 抠图模型 / HF 缓存 |
| `CHARPIPE_SCRIPTS` | `blender\skill_scripts` | 绑骨/步态脚本目录 |
| `PIPE_RETENTION_DAYS` / `PIPE_RETENTION_RUNS` | `7` / `20` | 自动清理策略 |
| `PIPE_DEBUG` | 空 | 设 `1` 才开放 `/api/_selftest` 诊断接口 |

---

## 目录结构

```
local-3d-character-pipeline/
├─ app.py                     # FastAPI：五阶段调度 / 任务状态 / 打包下载 / 清理
├─ static/index.html          # 单页前端（无框架，原生 JS）
├─ blender/
│  ├─ rig.py                  # 减面 · 测体型 · 骨架 · 蒙皮 · X 光
│  ├─ anim.py                 # 走路循环 · 贴地 · 自检 · GIF
│  ├─ export.py               # 材质归一 · 减面 · GLB + 清单
│  ├─ vertex_color.py         # 参考图 → 顶点色投影
│  ├─ preview.py / remesh.py  # 预览渲染 / 体素重网格
│  └─ skill_scripts/          # 绑骨与步态算法（MIT，可单独使用）
├─ tools/
│  ├─ gen3d.py                # 混元3D 命令行封装
│  ├─ split_views.py          # 三视图转面图自动切分
│  ├─ purge.py                # 外部进程清理（服务进程删不掉文件时用）
│  └─ make_*_shortcut.py      # 桌面快捷方式
├─ launcher/                  # 无窗口启动器 + 等待页 + 守护进程
├─ comfyui_nodes/
│  └─ comfyui-zh-prompt-translate/   # 中文提示词 → 英文（词典 + opus-mt）
├─ assets/                    # 图标、截图、示例图
├─ docs/INSTALL.md            # 逐步安装（含常见坑）
├─ docs/FAQ.md                # 排错与限制
├─ requirements.txt
└─ NOTICE.md                  # 第三方组件与商用提醒
```

---

## 已知限制

- **只支持 Windows**：启动脚本、桌面快捷方式、无窗口拉起都依赖 Windows（bat/vbs/ctypes）。
- **自动绑骨只对人形有效**：四足、圆胖、四肢黏连的模型会被判为不适合，只出静态模型。这不是 bug，是刻意止损。
- **顶点色上色只是"看配色"的近似**：发丝、眼睛、深色布料会串色或偏浅，姿势不一致时还会错位。
  别拿它当最终颜色；要准确上色请关掉该选项、导出白模后走专业贴图流程。
- **中文提示词依赖翻译质量**：词典覆盖常用描述，长句会走 opus-mt；没有下载机翻模型时会退化为"词典 + 原文"。
- **8 GB 显存**：三视图模式更吃显存，OOM 就把 `res` 降到 256、关掉三视图。
- **许可证**：默认 Flux dev 权重**仅限非商业**，混元3D 权重另有条款，详见 [NOTICE.md](NOTICE.md)。

---

## 排错速查

| 现象 | 原因 / 处理 |
|---|---|
| 红条「ComfyUI 没在运行」 | 先启动 ComfyUI；或设 `COMFY_URL` 指向实际地址 |
| `ComfyUI 返回 400/500` | 节点或模型名不对。看日志里的 body，通常是缺 `ComfyUI-GGUF`、缺模型文件、或 `ZhEnPromptTranslate` 节点没装 |
| 混元3D 报 CUDA OOM | `--res` 380→256；关三视图；关掉其他占显存的程序 |
| `torch.cuda.is_available() == False` | 装错 CUDA 版本：驱动 < 580 用 cu126 的包 |
| 生成出来和提示词无关 | 提示词太抽象，或语言没走翻译节点；试试英文、加构图/光线/材质约束 |
| 日志里中文是乱码 | 启动脚本需 `chcp 65001` + `PYTHONIOENCODING=utf-8`（仓库内脚本已加） |
| 端口 8199 被占用 | 已有实例在跑；`netstat -ano \| findstr 8199` 找到 PID 再决定是否结束 |
| 服务进程删不掉任务目录 | Windows 文件占用；重启后启动器会自动调 `tools/purge.py` 清理 |

更多问题见 **[docs/FAQ.md](docs/FAQ.md)**，或直接开 Issue（附 `_logs/pipeline.log` 的相关片段）。

---

## License 与致谢

本项目代码 **MIT**（见 [LICENSE](LICENSE)），可以自由使用、修改、商用**代码本身**；
但生成时用到的模型权重各有各的许可证，请阅读 [NOTICE.md](NOTICE.md)。

站在这些肩膀上：

- [ComfyUI](https://github.com/comfyanonymous/ComfyUI) —— 节点式扩散后端
- [ComfyUI-GGUF](https://github.com/city96/ComfyUI-GGUF) —— 让 8 G 显存跑得动 Flux
- [腾讯混元3D-2](https://github.com/Tencent-Hunyuan/Hunyuan3D-2) —— 图生 3D
- [Blender](https://www.blender.org/) —— 绑骨、动画、导出
- [AIGODLIKE-ComfyUI-Translation](https://github.com/AIGODLIKE/AIGODLIKE-ComfyUI-Translation) —— 中文界面
- [Helsinki-NLP/opus-mt-zh-en](https://huggingface.co/Helsinki-NLP/opus-mt-zh-en) —— 离线中英翻译

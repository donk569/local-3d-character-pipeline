# Third-party notices

This repository contains original code (MIT, see `LICENSE`) plus a vendored copy of
the author's Blender character pipeline scripts (`blender/skill_scripts/`, MIT).

It **does not** bundle the following components; they are downloaded separately by
the user, and their licenses apply to them:

| Component | License | Link |
|---|---|---|
| ComfyUI | GPL-3.0 | https://github.com/comfyanonymous/ComfyUI |
| ComfyUI-GGUF (city96) | MIT | https://github.com/city96/ComfyUI-GGUF |
| AIGODLIKE-ComfyUI-Translation | MIT | https://github.com/AIGODLIKE/AIGODLIKE-ComfyUI-Translation |
| Hunyuan3D-2 code & weights (Tencent) | Tencent Hunyuan 3D 2.0 Community License | https://github.com/Tencent-Hunyuan/Hunyuan3D-2 |
| FLUX.1 [dev] weights | FLUX.1 [dev] Non-Commercial License | https://huggingface.co/black-forest-labs/FLUX.1-dev |
| T5-XXL / CLIP-L text encoders | Apache-2.0 / MIT | https://huggingface.co/google/t5-v1_1-xxl |
| opus-mt-zh-en (Helsinki-NLP) | CC-BY-4.0 | https://huggingface.co/Helsinki-NLP/opus-mt-zh-en |
| Blender | GPL-2.0-or-later | https://www.blender.org |

## ⚠️ 商用提醒

默认工作流用的是 **FLUX.1 [dev]**，其许可证只允许**非商业用途**；混元3D 权重也有独立的
社区许可条款。想商用请自行替换为可商用模型（例如 SDXL/FLUX.1 [schnell] 或购买授权），
并遵守各模型与 Blender 的许可。

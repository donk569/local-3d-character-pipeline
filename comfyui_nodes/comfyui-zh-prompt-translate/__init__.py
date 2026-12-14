"""中文提示词 -> 英文提示词（本地离线）

给 Flux / SD3 这类只吃英文的模型用：输入框直接打中文，节点自动转成英文提示词。
- 优先用内置提示词术语词典精确映射（质量高、瞬时）
- 词典没覆盖的部分用 Helsinki-NLP/opus-mt-zh-en 本地机器翻译兜底
- 检测到没有汉字就原样透传，不会破坏英文提示词
"""

import logging

from .translate_core import translate_text

LOGGER = logging.getLogger("ZhEnTranslate")


class ZhEnPromptTranslate:
    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "中文提示词": ("STRING", {
                    "multiline": True,
                    "default": "一个暴躁的骑车人，雨夜街道，咬牙，身体前倾，水花飞溅，电影感，35mm",
                }),
                "翻译模式": (["词典+机翻(推荐)", "纯机翻", "关闭(直通·纯英文)"], {"default": "词典+机翻(推荐)"}),
                "保留原文": (["否", "是"], {"default": "否"}),
            }
        }

    RETURN_TYPES = ("STRING",)
    RETURN_NAMES = ("英文提示词",)
    FUNCTION = "translate"
    CATEGORY = "提示词工具"
    DESCRIPTION = "中文提示词离线翻译成英文；选「关闭(直通)」可当纯英文输入通道，或直接写英文（自动透传）"

    @classmethod
    def IS_CHANGED(cls, **kwargs):
        return float("nan")

    def translate(self, 中文提示词, 翻译模式="词典+机翻(推荐)", 保留原文="否"):
        text = (中文提示词 or "").strip()
        if 翻译模式 == "关闭(直通·纯英文)":
            # 直通：完全不动，适合手写精细英文提示词
            LOGGER.info("[ZhEnTranslate] passthrough mode")
            return (text,)
        mode_beam = 4
        if 翻译模式 == "纯机翻":
            from .translate_core import _mt

            en = _mt(text, mode_beam) if text else ""
        else:
            en = translate_text(中文提示词, beams=mode_beam, keep_original=(保留原文 == "是"))
        LOGGER.info(f"[ZhEnTranslate] {text[:40]} -> {en[:90]}")
        return (en,)



NODE_CLASS_MAPPINGS = {"ZhEnPromptTranslate": ZhEnPromptTranslate}
NODE_DISPLAY_NAME_MAPPINGS = {"ZhEnPromptTranslate": "中文提示词 → 英文翻译（离线）"}

"""提示词中文->英文翻译核心（离线）

策略：
1. 按中文标点切分子句
2. 每个子句先在「提示词术语词典」里做最长匹配（提示词高度套路化，精确映射质量远高于机器翻译）
3. 词典没覆盖的部分才交给 Helsinki-NLP/opus-mt-zh-en 翻译
4. 拼接成英文提示词，保留原有顺序
"""

import os
import re
import logging

LOGGER = logging.getLogger("ZhEnTranslate")

CJK_RE = re.compile(r"[\u4e00-\u9fff]")
SPLIT_RE = re.compile(r"[，,、；;。\n]+")
# 需要从子句里剥掉的口语前缀
STRIP_PREFIX = ("一个", "一位", "一名", "一只", "一条", "一张", "一幅", "这", "那", "的", "很", "非常", "特别")

# 词典：键按长度降序匹配，值直接拼进英文提示词
TERMS = {
    # —— 情绪 / 表情 ——
    "暴躁": "furious", "愤怒": "angry", "生气": "angry", "恼火": "irritated",
    "微笑": "smiling", "大笑": "laughing out loud", "哭": "crying", "悲伤": "sad",
    "惊讶": "surprised", "恐惧": "terrified", "冷漠": "cold expression", "疲惫": "exhausted",
    "咬牙": "gritting teeth", "皱眉": "furrowed brows", "瞪眼": "wide angry eyes",
    "咆哮": "roaring", "大喊": "shouting", "冷笑": "smirking",
    # —— 姿态 / 动作 ——
    "身体前倾": "leaning forward", "前倾": "leaning forward", "后仰": "leaning back",
    "回头": "looking back over shoulder", "侧身": "side profile", "蹲": "crouching",
    "奔跑": "running", "跳跃": "jumping", "站立": "standing", "坐着": "sitting",
    "骑车": "riding a bicycle", "骑自行车": "riding a bicycle", "骑山地车": "riding a mountain bike",
    "握手": "shaking hands", "挥手": "waving hand", "伸手": "reaching out",
    # —— 主体 ——
    "骑车人": "cyclist", "骑手": "rider", "自行车": "bicycle", "山地车": "mountain bike",
    "摩托车": "motorbike", "女孩": "girl", "男孩": "boy", "女人": "woman", "男人": "man",
    "老人": "elderly person", "猫": "cat", "狗": "dog", "机器人": "robot",
    "年轻人": "young man", "青年": "young man", "少女": "young girl",
    # —— 场景 / 环境 ——
    "雨夜": "rainy night", "夜晚": "night", "黄昏": "dusk", "清晨": "early morning",
    "街道": "street", "城市": "city", "街头": "city street", "小巷": "alley",
    "森林": "forest", "雪松林": "cedar forest", "松林": "pine forest", "树林": "woods",
    "木屋": "wooden cabin", "小木屋": "cabin", "山谷": "valley", "海边": "seaside",
    "沙漠": "desert", "雪山": "snow mountain", "湖边": "lakeside", "屋顶": "rooftop",
    "赛博朋克": "cyberpunk", "霓虹灯": "neon signs", "工业": "industrial",
    "下雨": "raining", "下雪": "snowing", "雪地": "snowy ground", "积雨": "rain puddles",
    "水花飞溅": "splashing water", "水花": "water splash", "烟雾": "smoke",
    "窗户暖光": "warm glowing windows", "暖光": "warm light", "逆光": "backlight",
    "夕阳": "sunset", "日出": "sunrise",
    # —— 镜头 / 画质 ——
    "电影感": "cinematic", "电影级打光": "cinematic lighting", "电影感打光": "cinematic lighting",
    "超高清": "ultra detailed", "高清": "high detail", "细节丰富": "highly detailed",
    "照片级写实": "photorealistic", "写实": "realistic", "真实感": "photorealistic",
    "景深": "depth of field", "浅景深": "shallow depth of field", "背景虚化": "bokeh background",
    "特写": "close-up", "全身": "full body shot", "广角": "wide angle", "俯拍": "top-down view",
    "仰拍": "low angle shot", "运动模糊": "motion blur", "倒影": "reflections",
    "35mm": "35mm", "8k": "8k", "4k": "4k", "插画": "illustration", "水彩": "watercolor",
    "油画": "oil painting", "卡通": "cartoon style", "动漫": "anime style",
    "3d渲染": "3d render", "像素风": "pixel art",
    # —— 补充：常搭配词 ——
    "地面": "ground", "倒影": "reflections", "地面倒影": "reflections on wet ground",
    "帽子": "hat", "戴着帽子": "wearing a hat", "头盔": "helmet", "围巾": "scarf",
    "夹克": "jacket", "大衣": "coat", "裙子": "dress", "西装": "suit", "制服": "uniform",
    "肌肉": "muscular", "长发": "long hair", "短发": "short hair", "眼镜": "glasses",
    "胡子": "beard", "纹身": "tattoos",
    "坐着": "sitting", "躺着": "lying down", "靠着": "leaning against", "跪着": "kneeling",
    "看着": "looking at", "望向": "gazing at", "抬头": "looking up", "低头": "looking down",
    "拿着": "holding", "抱着": "hugging", "握着": "gripping", "推着": "pushing",
    "屋顶上": "on the rooftop", "窗口": "at the window", "门口": "at the doorway",
    "自行车道": "bike lane", "头盔下": "under the helmet",
    # —— 人像 / 光线 / 季节 ——
    "人像特写": "portrait close-up", "人像": "portrait", "半身像": "half-body portrait",
    "全身照": "full body shot", "头像": "headshot", "侧脸": "profile face",
    "柔光": "soft lighting", "硬光": "hard lighting", "轮廓光": "rim light",
    "顶光": "top lighting", "自然光": "natural light", "灯光": "lighting",
    "春天": "spring", "春日": "spring day", "夏天": "summer", "夏天傍晚": "summer evening",
    "秋天": "autumn", "冬天": "winter", "雪天": "snowy day",
    "樱花树": "cherry blossom tree", "樱花": "cherry blossoms", "树下": "under the tree",
    "草地": "grass field", "花田": "flower field", "湖面": "lake surface",
    "转圈": "spinning around", "跳舞": "dancing", "飞翔": "flying", "漂浮": "floating",
}

_SORTED_TERMS = sorted(TERMS.items(), key=lambda kv: -len(kv[0]))

_cache = {"tok": None, "model": None, "err": None}


def _model_dir():
    import folder_paths
    return os.path.join(folder_paths.models_dir, "translation", "opus-mt-zh-en")


def _load_mt():
    if _cache["model"] is not None:
        return _cache["tok"], _cache["model"]
    if _cache["err"]:
        raise RuntimeError(_cache["err"])
    path = _model_dir()
    if not os.path.isdir(path):
        _cache["err"] = f"翻译模型目录不存在: {path}"
        raise RuntimeError(_cache["err"])
    try:
        from transformers import MarianMTModel, MarianTokenizer

        LOGGER.info(f"[ZhEnTranslate] loading {path}")
        tok = MarianTokenizer.from_pretrained(path, local_files_only=True)
        model = MarianMTModel.from_pretrained(path, local_files_only=True).eval()
        model.to("cpu")
        _cache["tok"], _cache["model"] = tok, model
        return tok, model
    except Exception as e:  # noqa: BLE001
        _cache["err"] = f"加载翻译模型失败: {e}"
        raise RuntimeError(_cache["err"])


def _strip_prefix(seg: str) -> str:
    s = seg.strip()
    changed = True
    while changed:
        changed = False
        for p in STRIP_PREFIX:
            if s.startswith(p) and len(s) > len(p):
                s = s[len(p):]
                changed = True
                break
    return s


def _dict_lookup(seg: str):
    """返回 (英文片段, 是否完全覆盖)

    覆盖率 >= 80% 才认为是完全覆盖；否则整句交给机翻，避免拼出病句。
    """
    s = _strip_prefix(seg).lower().replace("的", "")
    if not s:
        return None, False
    if s in TERMS:
        return TERMS[s], True
    hits = []
    rest = s
    for cn, en in _SORTED_TERMS:
        idx = rest.find(cn)
        while idx != -1:
            hits.append((idx, cn, en))
            rest = rest[:idx] + "\u0000" * len(cn) + rest[idx + len(cn):]
            idx = rest.find(cn)
    if not hits:
        return None, False
    hits.sort()
    covered = sum(len(cn) for _, cn, _ in hits)
    total_cjk = len(CJK_RE.findall(s))
    ratio = covered / max(1, total_cjk)
    en = ", ".join(en for _, _, en in hits)
    return en, ratio >= 0.8



def _mt(text: str, beams: int = 1) -> str:
    tok, model = _load_mt()
    import torch

    with torch.inference_mode():
        batch = tok([text], return_tensors="pt", padding=True, truncation=True, max_length=256)
        gen = model.generate(**batch, num_beams=beams, no_repeat_ngram_size=4, max_length=128)
    return tok.batch_decode(gen, skip_special_tokens=True)[0].strip()


# 整句翻译结果缓存，重复提示词瞬时返回
_RESULT_CACHE = {}


def translate_text(text: str, beams: int = 1, keep_original: bool = False) -> str:
    text = (text or "").strip()
    if not text:
        return ""
    if not CJK_RE.search(text):
        return text  # 纯英文/符号，原样透传

    key = (text, beams)
    if key in _RESULT_CACHE:
        out = _RESULT_CACHE[key]
        return f"{out}  # 原文: {text}" if keep_original else out

    parts = []
    for seg in SPLIT_RE.split(text):
        seg = seg.strip()
        if not seg:
            continue
        if not CJK_RE.search(seg):
            parts.append(seg)  # 纯英文子句（如 35mm, 8k）保持原样
            continue
        en, covered = _dict_lookup(seg)
        if en and covered:
            parts.append(en)
            continue
        # 词典覆盖不全时，整句交给机翻（拼接词典片段会拼出病句）
        try:
            parts.append(_mt(seg, beams))
        except Exception as e:  # noqa: BLE001
            LOGGER.warning(f"[ZhEnTranslate] 翻译失败，原样保留: {seg} ({e})")
            parts.append(en or seg)


    out = ", ".join(p for p in parts if p).strip()
    out = re.sub(r"\s{2,}", " ", out)
    _RESULT_CACHE[key] = out
    if keep_original:
        out = f"{out}  # 原文: {text}"
    return out

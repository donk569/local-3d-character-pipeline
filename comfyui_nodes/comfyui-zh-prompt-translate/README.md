# comfyui-zh-prompt-translate

给 Flux / SD3 这类**只认英文**的模型用的 ComfyUI 节点：输入框直接打中文，节点输出英文提示词。

- 先用内置**提示词术语词典**做最长匹配（提示词高度套路化，精确映射质量远高于机翻、瞬时完成）
- 词典没覆盖的整句，才交给本地 `Helsinki-NLP/opus-mt-zh-en` 机翻
- 输入里没有汉字时**原样透传**，不会破坏纯英文提示词
- 三种模式：`词典+机翻(推荐)` / `纯机翻` / `关闭(直通·纯英文)`

## 安装

复制整个目录到 ComfyUI 的 `custom_nodes\`：

```bat
xcopy /E /I comfyui-zh-prompt-translate D:\comfuUI\ComfyUI\custom_nodes\comfyui-zh-prompt-translate
```

可选：下载离线机翻模型（约 300 MB）到 `ComfyUI\models\translation\opus-mt-zh-en\`，
否则只有词典命中的词会翻译，长句会保留原文。

```bat
py\Scripts\python.exe -m modelscope download --model AI-ModelScope/opus-mt-zh-en ^
  --local_dir D:\comfuUI\ComfyUI\models\translation\opus-mt-zh-en
```

节点名：**提示词工具 / 中文提示词 → 英文**（内部类名 `ZhEnPromptTranslate`），
输入项为 `中文提示词`、`翻译模式`、`保留原文`，输出一个 `STRING`。

> 节点 ID 和输入名带中文，是为了在 ComfyUI 界面里直接可读；本流水线的 API 工作流依赖这组名字，
> 改名会导致阶段① 报 `Cannot execute because node ZhEnPromptTranslate does not exist`。

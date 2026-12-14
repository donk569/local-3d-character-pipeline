# FAQ / 排错

## 一、启动与状态

**Q：双击桌面图标，等待页一直转圈。**
看 `D:\pipeline\_logs\launcher.log` 与 `_logs\pipeline.log`。常见原因：
1. 端口 8199 被别的进程占着 → `netstat -ano | findstr :8199`，结束对应 PID。
2. `py\Scripts\python.exe` 不存在 → 第 1 步虚拟环境没建。
3. ComfyUI 冷启动要 30~60 秒，等待页会一直等到就绪。

**Q：浏览器打开是空白/旧界面。**
服务端给 `/` 加了 `no-store`，一般是浏览器缓存了 `static`。硬刷新（Ctrl+F5）。

**Q：关掉窗口后服务还在跑？**
正常。守护进程检测到"没有任务在跑"才退出并停掉自己拉起的服务；如果当时正在生成，会继续守着。
想立刻全停：运行 `py\Scripts\python.exe launcher\stop_all.py`。

**Q：任务列表里出现"服务重启导致中断"。**
上次跑到一半服务被关了。直接点红色条上的「重试本阶段」即可，前面的产物都还在。

---

## 二、阶段① 生图

**Q：红条提示「ComfyUI 没在运行」。**
先起 ComfyUI；或设 `COMFY_URL`（例如 `http://127.0.0.1:8189`）。

**Q：`ComfyUI 返回 400：...` 一大段 JSON。**
这是 ComfyUI 的节点校验错误，日志里会带具体节点。常见三种：
- `Cannot execute because node UnetLoaderGGUF does not exist` → 没装 ComfyUI-GGUF
- `Cannot execute because node ZhEnPromptTranslate does not exist` → 没复制 `comfyui_nodes\comfyui-zh-prompt-translate`
- `Value not in list: unet_name 'flux1-dev-Q4_K_S.gguf'` → 模型没放对目录

**Q：中文提示词完全不起作用。**
Flux 只认英文。确认：① 节点已装 ② 语言选"自动翻译" ③ 没下 opus 模型时只有词典覆盖的词生效，长句建议直接写英文。

**Q：三视图模式切出来的第三张是白的/切歪了。**
切分是按"列空白"找三个主体。角色互相重叠、背景不纯白时会退化成等分三份。
解法：提示词里强调"三个形象等距排列、纯白背景、不要文字"，或关掉三视图用单图。

---

## 三、阶段② 图生3D

**Q：`CUDA out of memory`。**
8 GB 显存：`res=380 / steps=50` 是上限。OOM 时：
- 把 `app.py` 里 `stage_mesh` 的 `--res 380` 改成 `256`；
- 关掉浏览器其它占显存的页面、关掉别的 AI 程序；
- 不要同时开三视图。

**Q：`torch.cuda.is_available() == False`。**
混元3D 的 venv 装成了 CPU 版 torch，按 INSTALL.md 3.1 重装 cu124 版。

**Q：卡在 "Volume Decoding" 很久。**
正常，8 GB 卡上大约 1~2 分钟。

**Q：模型形状很怪（多个头、多余肢体）。**
图生 3D 的通病。提高成功率：纯白背景、全身完整、平视、四肢与躯干分开、不要毛发丝/胡须细线。
三视图模式通常明显好于单图。

---

## 四、阶段③ 绑骨

**Q：日志显示「⏭ 跳过绑骨：判定为 quadruped」。**
测出有 4 个地面接触点 → 判为四足。自动骨架只对人形可靠，硬做会出现骨头插在体外 + 动画扭曲，
所以这里刻意止损，只出静态模型（第⑤步仍会上色）。这是设计行为，不是失败。

**Q：人形也被跳过了。**
看 `rig_metrics.json` 里的 `archetype` 和 `archetype_reason`。常见是模型坐姿/蹲姿导致接触点异常，
或两条腿在裆部就黏在一起。换一张"直立、双腿分开"的参考图重跑②。

**Q：绑骨完成但 X 光图里骨头戳出体外。**
`bone_check.problem_bones / bones` 超过 25% 时，流水线会把 rig 标成 `blocked` 并跳过动画。
根因还是②的模型四肢不清晰。

---

## 五、阶段④ 动画

**Q：动画被自动跳过。**
两种情况：③ 被跳过，或 ③ 的骨架检查 `blocked`。见上一节。

**Q：GIF 不动 / 只有一帧。**
看 `anim_preview\seq_*.png` 是否生成。若 Blender 中途崩了，`anim_metrics.json` 里会有 `error`。

**Q：脚底穿地/悬空。**
自检指标在卡片上：`最低点`、`角跳变`、`接缝`。`min_ground_z_mm` 明显为负说明贴地失败，
通常是模型腿长比例极端（腿太长或没有小腿）。

---

## 六、阶段⑤ 导出

**Q：导出很慢 / 文件巨大。**
「面数上限」现在对静态模型也生效（默认 80 000）。如果你手动改大到 40 万，GLB 会到几十 MB，
顶点色上色也会按顶点数线性变慢。

**Q：上色很淡/颜色错位。**
顶点色是把参考图正面投影到模型上：姿势不完全一致时必然有错位，深色也会偏浅。
它是"快速看配色"的方案，不是贴图替代品。

**Q：GLB 在 Unity/UE 里是金属感/全黑。**
导出前会做材质归一（断开 metallic/roughness 贴图，metallic=0、roughness=0.62）。
如果还异常，检查引擎的材质导入设置是否覆盖了顶点色。

---

## 七、数据与清理

**Q：产物在哪？**
`D:\pipeline\work\<任务ID>\`。网页「资源目录」里能直接打开文件夹、按阶段打包下载。

**Q：任务被自动删了？**
默认保留 7 天 / 最多 20 个 / 最近 5 个永不删。可用 `PIPE_RETENTION_DAYS`、`PIPE_RETENTION_RUNS` 调整。

**Q：删了目录但磁盘没释放。**
Windows 上文件被 Blender/浏览器占用时删不掉。重启后启动器会自动运行 `tools\purge.py` 清理隔离区。

---

## 八、许可

**Q：能商用吗？**
代码 MIT 可以。但默认权重 **FLUX.1 [dev] 是非商业许可**，混元3D 权重也有独立条款。
商用需换成可商用模型或取得授权，详见 `NOTICE.md`。

# 架构

## 三个部分

```
窗口（app/，Tauri 2 + React）
   │  HTTP + WebSocket，只听本机，随机端口，一次性口令
核心服务（core/，Python 3.11 + FastAPI）
   │  命令行，一次任务一个进程
外部程序：tela（图片、视频、超分）· FFmpeg · ACE Music（音乐）· VoiceStudio（语音）
```

- **窗口**用 Rust 启动核心服务，从输出里读到 `FORGEHUB_READY port=…`，把端口和口令交给界面。同时只开一个窗口。
- **核心服务**盯着窗口的进程号。窗口没了（包括崩溃），它就停掉自己启动的所有程序再退出。子进程另外绑在一起（`tether.py`），核心被强制结束时也不会留下占着显卡的渲染。
- **外部程序**都是独立进程，不复制它们的代码。

界面也能在普通浏览器里单独跑，方便调试，见 [DEVELOPMENT](../DEVELOPMENT.md)。

## 一次出片经过哪些步骤

1. 界面改镜头参数：`POST /api/projects/{id}/ops`，由 `ProjectStore.apply` 保存并记进撤销。
2. 点出片：`render_jobs.py` 读出这个镜头**实际生效**的参数（镜头自己的 → 场景的 → 项目的，见 `shared.py`），再看它接在哪个版本后面（`routes.py`、`lines.py`）。
3. `engines/shot_render.py` 把一个任务要做的事备齐：
   - `engines/continuity.py`：接上一镜时做画布、蒙版和声音锁定；
   - `engines/prepare_video.py`：渲染前后的 ffmpeg 步骤；
   - `engines/compile_video.py`：把参数变成 tela 命令。
4. `jobs.py` 排队。要用显卡的任务一次只跑一个；只用处理器的（导出、拼接）另有一条队，不会被堵住。
5. 跑的时候 `engines/hud.py` 从 tela 的终端画面里取出实时预览，经 `/api/events` 推给界面。
6. 跑完把锁住的重叠帧剪掉，新版本写进项目，**然后**才通知界面“完成”。

图片走 `engines/compile_image.py`，超分走 `engines/compile_upscale.py`，步骤一样。

## 数据

所有东西都在软件自己的文件夹里：

| 位置 | 内容 |
|---|---|
| `data/settings.json` | 设置 |
| `data/projects/<项目>/project.json` | 场景、路线、镜头（全部参数）、版本、素材、角色 |
| `data/projects/<项目>/media`、`takes`、`trash`、`revisions` | 导入的文件、出的片、回收站、最近的历史状态 |
| `data/recipes.json`、`prompts.json`、`queue.json`、`history.jsonl` | 配方、提示词库、没跑完的队列、生成记录 |
| `data/tmp`、`preview`、`thumbs`、`heard`、`reframe`、`first_pass` | 临时文件和缓存 |
| `models/`、`tela/` | 在软件里下载的模型和引擎 |

- 文件用 `safe_files.py` 写：断电时要么是旧的，要么是新的；读到坏文件会放到一边，用上一份好的。
- 整个文件夹可以搬走。下次启动发现换了位置，`moved.py` 会先把记着的完整路径改对。
- 撤销用整个项目的快照，不写“反操作”，所以不会漏字段。

## 镜头、版本、路线

- **镜头排成一排，分叉的是版本**。每个版本记着自己接的是哪个版本（`srcs`）和当时的全部设置（`snap`）。
- 点树上的一张卡，`lines.py` 找出和它配套的一整条线，提示词和设置一起切换。
- 底层还有“路线”：时间线、声音、导出都按路线走。界面上目前只用一条默认路线，见 [决定](decisions.md)。

## 参数的原则

- `engines/params.py` 的字段名和 Tela WebUI 一致，WebUI 的配方和记录能直接载入。
- 用户没设的（空、auto）**不传给 tela**，不替用户挑模型、LoRA、步数。
- 没选 LoRA 就明确告诉 tela 不要 LoRA，否则它会挂自己的默认预设。

## AI

- **写作模型**（`writer/`）：提示词、剧本、角色、字幕翻译。每种用途可以单独指定服务和技能（`writer/scenes.py`）。支持兼容 OpenAI 的接口、本地的 Ollama / LM Studio，以及已登录的命令行程序。
- **内置助手**（`assistant.py`）和**外部 AI**（`mcp.py`，单独的端口和口令）用同一套工具：`tools.py`。工具分三类：只看、可撤销的修改、出片或写文件。助手做第三类之前会先问用户。
- 工具走的是程序自己的接口，所以和用户在界面上点是一回事。

## 要用显卡的小程序

`core/forgehub_core/scripts/` 里的脚本单独运行，因为它们要用别的 Python 环境（带 torch）：
- `face_worker.py`：表情迁移、灰模、深度、骨骼、抠像；
- `audio_worker.py`：人声分离、听写、找节拍，借用 VoiceStudio 的 Python；
- `rife*.py`、`seam_bridge.py`：补帧，用自带的 ONNX 模型，不需要 torch。

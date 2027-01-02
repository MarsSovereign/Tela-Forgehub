# 代码地图

按“你想改什么”分组。每个 Python 文件开头都有一段说明，细节以那里为准。
`core/` 的路径省略了 `core/forgehub_core/`，界面的路径省略了 `app/src/`。

## 窗口外壳
- `app/src-tauri/src/lib.rs`：开窗口、启动和守护核心服务、单实例。

## 核心服务：骨架
| 文件 | 管什么 |
|---|---|
| `__main__.py` | 启动参数、端口、盯着窗口进程 |
| `app.py` | 主要接口：设置、模型、任务、项目、素材、AI 写作、事件推送 |
| `projects.py` | 项目文件和所有可撤销的修改（`op_…` 函数） |
| `routes.py`、`lines.py` | 镜头怎么接、哪些版本配套 |
| `shared.py` | 项目和场景的共用设置 |
| `jobs.py` | 渲染队列、显卡占用 |
| `render_jobs.py` | 单镜、接续、重拍片刻、整条线的出片任务 |
| `left_over.py`、`after_queue.py`、`pace.py`、`api_queue.py` | 重启后接着跑、跑完提醒或关机、预计用时、队列接口 |
| `settings.py`、`installed.py`、`moved.py`、`hardware.py` | 设置、找已安装的程序、整个文件夹搬家、硬件读数 |
| `safe_files.py`、`recycle.py`、`storage.py`、`tether.py` | 安全写文件、系统回收站、重复文件合并、子进程一起结束 |
| `library.py`、`material.py`、`history.py`、`recipes.py` | 素材文件夹、镜头素材的用途说明、生成记录、配方 |
| `models.py`、`downloads.py`、`repair.py`、`api_manage.py`、`api_setup.py` | 找模型、下载、修复 tela 和 FFmpeg、检查更新、首次配置 |
| `api_sets.py` | 精细场景：搭、改、场景照、走位视频四种任务 |
| `places.py` | 一个场景带哪些图进镜头：档次、挑角度、要不要先补拍大图 |
| `set3d/spec.py`、`set3d/library.py`、`set3d/blender.py`、`set3d/real.py` | 场景清单的检查和修改、Poly Haven 素材库、找到并运行 Blender、照片拼成一张改实景再切开 |
| `api_floor.py` | 片场：把界面逐帧画好的图合成引导视频。片场本身存在项目里（`projects.py` 的 `op_…_floor`） |
| `api_manual.py` | 把 `docs/manual` 里的手册交给软件里的手册窗口 |

模型下载清单在 `assets/catalog.json`；表情迁移等用到的模型写在 `api_face_motion.py` 的 `WEIGHTS` 和 `PARTS`。

## 核心服务：出片
| 文件 | 管什么 |
|---|---|
| `engines/params.py` | 全部参数字段 |
| `engines/compile_video.py`、`engines/compile_image.py`、`engines/compile_upscale.py` | 参数 → tela 命令 |
| `engines/tela.py`、`engines/hud.py`、`engines/schedules.py` | 运行 tela、实时预览、采样方案 |
| `engines/shot_render.py`、`engines/prepare_video.py` | 备齐一个任务、前后处理 |
| `engines/continuity.py`、`engines/extend.py` | 接上一镜、两头锁、重拍片刻；续写一段视频 |
| `engines/seams.py`、`engines/flow.py` | 接缝调色和补帧、跟踪画面里的同一样东西 |
| `engines/segments.py`、`engines/windows.py` | 一条片分段做（两头锁、出到第几段）；长镜头分窗 |
| `engines/kept_pass.py` | 二采失败时保住一采的结果 |
| `engines/swap.py`、`engines/swap_prompt.py`、`engines/swap_still.py`、`engines/motion.py` | 换人：命令、提示词、首帧融图、动作来源 |
| `engines/reframe.py`、`engines/face.py`、`engines/image_ops.py`、`api_reframe.py` | 改画幅和去物、修远处小脸、图片的扩图和局部编辑 |
| `engines/face_motion.py`、`api_face_motion.py`、`api_elements.py` | 表情迁移、要素提取 |
| `engines/comfy_import.py`、`engines/alpha.py` | 读 ComfyUI 工作流、透明背景导出 |

## 核心服务：角色、整片、声音
| 文件 | 管什么 |
|---|---|
| `characters.py`、`api_cast.py`、`character_sheet.py`、`api_sheet.py`、`api_images.py` | 角色、场景、道具和 `@名字`；人物卡；图片页 |
| `api_storyboard.py`、`api_boards.py`、`checks.py` | 故事板接口、分镜图、成片检查 |
| `film.py`、`captions.py`、`handover.py`、`media_tools.py` | 拼整片、字幕、导出剪辑工程、对比导出 |
| `api_films.py`、`films/timing.py`、`films/shots.py`、`films/build.py`、`films/lipsync.py` | 自动成片：对时、分镜、组装、对口型提示词 |
| `api_audio.py`、`audio/ace.py`、`audio/voice.py`、`audio/local.py`、`audio/programs.py`、`audio/cover.py` | 音乐、语音、分离和听写、两个外部程序的启停、歌曲封面 |

## 核心服务：AI
| 文件 | 管什么 |
|---|---|
| `writer/llm.py`、`writer/scenes.py` | 写作模型的入口，每种用途各用哪个服务 |
| `writer/h3_skill.py`、`writer/ideogram.py` | H3 官方提示词规范、Ideogram 的 JSON 提示词 |
| `writer/split.py`、`writer/cast.py`、`writer/boards.py`、`writer/lyrics.py`、`writer/text_files.py` | 拆剧本、写角色、分镜图、歌词、读剧本文件 |
| `writer/face.py`、`writer/people.py`、`writer/new_place.py`、`writer/material_look.py` | 看图看视频再写：表情、找人、换场景、认素材 |
| `writer/set3d.py` | 让 AI 写场景清单、按要求改、看图检查 |
| `writer/claude_code.py`、`writer/local_cli.py`、`writer/local_models.py`、`writer/library.py` | 命令行 AI、本地模型、提示词库 |
| `assistant.py`、`tools.py`、`mcp.py` | 内置助手、工具表、给外部 AI 的接口（含出片前的确认） |
| `guides.py` | 把 `skills/tela-forgehub` 和使用手册交给 AI 按主题读 |

## 单独运行的脚本
`scripts/blender_set.py`（在 Blender 里运行）、`scripts/face_worker.py`、`scripts/audio_worker.py`、`scripts/skeleton.py`、`scripts/rife.py`、`scripts/rife_interp.py`、`scripts/seam_bridge.py`、`scripts/join_clip.py`、`scripts/upscale_parts.py`。
`scripts/gnm/` 和 `scripts/vision/` 是别人的代码，来源见 [台账](sources.md)；我们改过的行标着 `Forgehub:`。

## 界面
| 文件 | 管什么 |
|---|---|
| `App.tsx`、`main.tsx`、`lib/api.ts` | 入口、和核心服务通信 |
| `lib/errors.ts`、`lib/files.ts`、`lib/sys.ts`、`lib/textfiles.ts` | 报错转成人话、文件对话框、硬件读数、拖入剧本 |
| `create/Studio.tsx` | 主工作区，把下面所有部分接起来 |
| `create/model.ts`、`create/story.ts`、`create/versions.ts`、`create/material.ts`、`create/windows.ts`、`create/segments.ts`、`create/takeout.ts`、`create/folders.ts`、`create/frames.ts`、`create/schedules.ts`、`create/prompts.ts` | 不含界面的计算，都有单元测试的价值 |
| `create/Left.tsx`、`create/AssetsTab.tsx`、`create/Stage.tsx`、`create/Monitor.tsx`、`create/Timeline.tsx`、`create/Tree.tsx`、`create/Panels.tsx` | 左栏、素材、监视器、时间线、故事板树谱、右栏 |
| `create/ShotForm.tsx`、`create/GenForm.tsx`、`create/SwapForm.tsx`、`create/ImageForm.tsx`、`create/SoundForm.tsx`、`create/WindowForm.tsx`、`create/webform.tsx`、`create/MaterialBoxes.tsx`、`create/LoraReach.tsx`、`create/Motion.tsx`、`create/Reframe.tsx`、`create/FaceMotion.tsx` | 各种参数表单 |
| `create/SwapStill.tsx`、`create/ClipEditor.tsx`、`create/Finish.tsx`、`create/finder.tsx`、`create/preview.tsx`、`create/LiveFloat.tsx` | 融图、裁切、检查和修补、找人、看素材、实时预览窗 |
| `create/Characters.tsx`、`create/CharacterSheet.tsx`、`create/Elements.tsx`、`create/Upscale.tsx`、`create/SoundDesk.tsx`、`create/Gallery.tsx`、`create/Queue.tsx`、`create/Assistant.tsx` | 角色、人物卡、要素提取、超分、音频、作品、队列、助手 |
| `create/ProjectSetup.tsx`、`create/Start.tsx`、`create/Dialogs.tsx`、`create/Workflow.tsx`、`create/absent.tsx`、`create/ui.tsx` | 项目设置、空项目引导、对话框、导入工作流、缺模型提示、通用控件 |
| `create/useStory.tsx`、`create/usePictures.tsx`、`create/useSounds.tsx`、`create/useFilms.tsx`、`create/useElements.tsx`、`create/useSheet.tsx`、`create/useUpscale.tsx` | 各工作区的状态 |
| `create/floor.ts` | 片场的数据和全部计算：走位、姿势、运镜、检查、代写的说明；物件、场景和运镜的清单也在这里。有单元测试 |
| `create/placeWorld.ts`、`create/PlaceWalk.tsx`、`create/placeWorld.test.ts` | 走进场景拍照：three.js 里走动的相机，和拍照、改场景、改实景的窗口 |
| `create/places.ts`、`create/PlaceViews.tsx`、`create/PlaceMake.tsx` | 场景的角度（和 `places.py` 同一套规则）、提示词下面的角度小图和片场说明、角色窗口里的三档 |
| `create/taken.ts`、`scripts/figure.py` | 从视频取来的动作：关节点存在灰模视频文件里，读出来换算成假人的转动、高低和位移 |
| `create/direct.ts`、`writer/stage.py` | 一句话排戏：AI 写的排戏单（只有名字和方位）；算成位置、绕路、时间和机位 |
| `create/floorWorld.ts`、`create/FloorPage.tsx`、`create/useFloor.tsx` | 片场的 3D 画面（three.js）和鼠标、页面各部分、状态和交给镜头 |
| `create/Manual.tsx`、`create/manualPages.ts`、`create/markdown.ts` | 手册窗口、哪一页对应哪个界面、读 Markdown |
| `components/` | 设置、首次配置、模型库、AI 服务设置、蒙版画笔、出错兜底 |
| `i18n/create.txt` | 界面文字，改完用 `tools/mkstr.py` 生成 `create.ts` |

## 工具
- `tools/pack.py` 打包，`tools/mkstr.py` 生成界面文字，`tools/sources.py` 检查上游。

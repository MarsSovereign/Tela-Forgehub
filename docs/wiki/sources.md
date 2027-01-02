# 来源台账

<!-- 由 tools/sources.py --write 生成，不要直接改。改 sources.json。 -->

借了谁、哪个版本、用在哪、要留意什么。许可证原文见 [THIRD_PARTY_NOTICES](../../THIRD_PARTY_NOTICES.md)。

```powershell
python tools\sources.py
```

会列出上次查看之后有变化的上游，附上对比链接。看完处理好，用 `--seen <编号>` 记下。它不会下载或更新任何东西。

加新来源时：在 `sources.json` 里加一条，同时补 THIRD_PARTY_NOTICES，再运行 `--write`。

## 引擎

| 编号 | 来源 | 许可 | 用的版本 | 用了什么 | 在哪 | 留意 |
|---|---|---|---|---|---|---|
| `tela` | [sfumato-ai/tela](https://github.com/sfumato-ai/tela) | BUSL-1.1 | 0.6.4 | 出图、出视频、超分的引擎 | engines/ | 每个新版都看：新参数、被取消的限制、修好的 issue；多显卡看 #146 |

## 用了代码或文字

| 编号 | 来源 | 许可 | 用的版本 | 用了什么 | 在哪 | 留意 |
|---|---|---|---|---|---|---|
| `comfyui` | [Comfy-Org/ComfyUI](https://github.com/Comfy-Org/ComfyUI) | GPL-3.0 | 2026-12-25 前后的主干 | SAM 3.1 找人、SAM 3D Body、BiRefNet 抠像，作为单独的程序运行 | scripts/vision/ | 这几个模型的修复；模型文件格式变化 |
| `video-depth-anything` | [DepthAnything/Video-Depth-Anything](https://github.com/DepthAnything/Video-Depth-Anything) | Apache-2.0 | 2026-12-27 前后的主干 | 视频深度 | scripts/vision/depth/ | 很少更新 |
| `mfm` | [alisson-anjos/ComfyUI-MFM](https://github.com/alisson-anjos/ComfyUI-MFM) | Apache-2.0 | 2026-12-24 的主干 | GNM 人头跟踪和绘制，写表情迁移提示词的方法 | scripts/gnm/、writer/face.py | 新的 LoRA 和引导画法 |
| `webui-upstream` | [panxxpan/Tela-H3-Studio](https://github.com/panxxpan/Tela-H3-Studio) | Source-Available Community 1.0 | v0.5.1 | 出片命令的规则、换人提示词、写作请求 | engines/compile_video.py、engines/swap_prompt.py、writer/ | 只看它发现了什么问题；v0.5.2 以后的代码不拿 |
| `webui` | [MarsSovereign/Tela-WebUI](https://github.com/MarsSovereign/Tela-WebUI) | 同上，自己写的部分版权归作者 | 2026-12-22 起陆续移植 | 多段续接、接缝、故事板、图片工具 | engines/continuity.py、engines/seams.py、engines/image_ops.py 等 | 只做修错和跟进 tela；两边都有的错要一起改 |
| `three` | [mrdoob/three.js](https://github.com/mrdoob/three.js) | MIT | 0.188.0（npm） | 片场的 3D 画面 | create/floorWorld.ts | 只在需要新功能时升级；升级后重拍一条引导视频和旧的对比 |
| `character-sheet` | [ukr8b3g-cmyk/H3-Character-Sheet-Designer](https://github.com/ukr8b3g-cmyk/H3-Character-Sheet-Designer) | MIT（移植时） | 2026-12-29 的版本 | 人物卡的排版和文字 | character_sheet.py、create/CharacterSheet.tsx | 新的视图和写法；更新前再看一次许可 |
| `rife` | [hzwer/Practical-RIFE](https://github.com/hzwer/Practical-RIFE) | MIT | 4.26 的权重，转成 16 位 ONNX | 补帧 | weights/rife426.onnx、scripts/rife.py | 新权重先和 4.26 对比再换 |
| `ideogram` | [ideogram-oss/ideogram4.6](https://github.com/ideogram-oss/ideogram4.6) | Apache-2.0 | 2026-12-22 的版本 | Ideogram 的 JSON 提示词规范 | writer/ideogram.py | 提示词格式变化 |
| `h3` | [MiniMax-AI/MiniMax-H3](https://github.com/MiniMax-AI/MiniMax-H3) | 模型和文档各有许可 | 2026-12-22 的版本 | 官方提示词写法 | writer/h3_skill.py | 新模型、提示词规范 |

## 只借鉴了思路

| 编号 | 来源 | 许可 | 用的版本 | 用了什么 | 在哪 | 留意 |
|---|---|---|---|---|---|---|
| `workspace` | [mangfufu/tela-workspace](https://github.com/mangfufu/tela-workspace) | Apache-2.0 | v0.6.0 | 界面布局、分窗和衔接的做法 | 界面整体、分窗、接缝的局部校色（没有标注移植的文件） | 新功能的交互 |
| `creator-studio` | [animede/h3-creator-studio](https://github.com/animede/h3-creator-studio) | Apache-2.0 | v3.5 | MV 和短片流程、显存调度 | 自动成片（没有标注移植的文件） | 对时和分镜的改进 |
| `h3-editor` | [igorls/comfyui-h3-editor](https://github.com/igorls/comfyui-h3-editor) | GPL-3.0 | 0.20.0 | 草稿到成片、实时预览、检查器、右键菜单、角色目录 | 没有用代码 | 只看说明和效果，不看代码 |
| `director` | [AIMixer/ComfyUI_MiniMaxH3_Director](https://github.com/AIMixer/ComfyUI_MiniMaxH3_Director) | Apache-2.0 | 2026-12-30 看过 | 素材设置窗口的分工 | create/MaterialBoxes.tsx（没有用代码） | 新的素材用途 |
| `prefixstream` | [knoic/ComfyUI-MiniMaxH3-PrefixStream](https://github.com/knoic/ComfyUI-MiniMaxH3-PrefixStream) | MIT | v2.8.0 | 版本树、用第 1 段画面当参考防变质 | create/Tree.tsx、lines.py（没有用代码） | 长链变质的新办法 |
| `reframe` | [VoidEclipseAI/ReFrameVideo](https://github.com/VoidEclipseAI/ReFrameVideo) | 见仓库 | 2026-12-25 的公开设置 | 扩画幅、去物体的流程和参数 | engines/reframe.py（没有用代码） | 新版 LoRA 和推荐参数 |
| `reelvolve` | [merrick-lei/reelvolve](https://github.com/merrick-lei/reelvolve) | Apache-2.0 | 2027-01-02 看过 | 3D 引导视频怎么给 H3 看才不照抄外观（论文 arXiv 2612.45391）：引导只管机位和动作，长相交给照片。素模和中途撤引导就是从这里试出来的 |  | Mars 要持续关注：进化后的程序 F★（给 AI 用的做法和工具，也就是那份技能）和评测集 CVRSI-Bench 有没有放出来 |
| `multiview-to-real` | [gokayfem/multiview-to-real](https://github.com/gokayfem/multiview-to-real) | MIT | 2027-01-02 看过 | 几个角度的 3D 图拼成一张，一次改成实景再切开；只借做法，没用代码 | set3d/real.py | 新做法，尤其是角度更多时怎么保持一致 |
| `ausboss` | [ausboss/ComfyUI-AusBoss](https://github.com/ausboss/ComfyUI-AusBoss) | MIT | 2026-12-25、2027-01-02 看过 | Ideogram 扩图、按选区裁切的尺寸规则；打码换人的做法和提示词（Pika Long Character Swap 工作流） | engines/image_ops.py、engines/motion.py、engines/swap_prompt.py | 扩图 LoRA 的新版 |

## 单独安装的程序

| 编号 | 来源 | 许可 | 用的版本 | 用了什么 | 在哪 | 留意 |
|---|---|---|---|---|---|---|
| `blender` | [blender/blender](https://github.com/blender/blender) | GPL-3.0 | 5.3（4.2 或更新） | 在后台搭精细场景、拍场景照和走位视频 | set3d/blender.py、scripts/blender_set.py | 新的大版本：跑一遍 tests/test_sets.py 里真用 Blender 的那个测试 |
| `polyhaven` | [Poly-Haven/Public-API](https://github.com/Poly-Haven/Public-API) | 素材 CC0；接口按它的条款用 | 2027-01-01 的接口 | 精细场景的家具、材质和窗外景色 | set3d/library.py | 接口地址和条款的变化；条款要求用软件名访问并写明来源 |
| `ace` | [ACE-Music/ACE-Music-V1-Flash](https://github.com/ACE-Music/ACE-Music-V1-Flash) | Apache-2.0，模型另有条款 | 0.4.0 | 写歌、翻唱、分轨、曲谱；用户自己安装 | audio/ace.py | 命令行参数变化 |
| `voicestudio` | [debpalash/VoiceStudio](https://github.com/debpalash/VoiceStudio) | AGPL-3.0，只调用接口 | 2026-12-22 起 | 语音、克隆、配音、听写；用户自己安装 | audio/voice.py、scripts/audio_worker.py | 接口和自带 Python 环境的变化 |
| `ffmpeg` | [BtbN/FFmpeg-Builds](https://github.com/BtbN/FFmpeg-Builds) | GPL | latest | 剪接、转码；首次配置时下载 | repair.py | 下载地址失效 |

## 计划借鉴，还没用

| 编号 | 来源 | 许可 | 用的版本 | 用了什么 | 在哪 | 留意 |
|---|---|---|---|---|---|---|
| `blockout` | [wassermanproductions/blockout](https://github.com/wassermanproductions/blockout) | Apache-2.0，须署名 | 还没有用 | 动作库、运镜库、走位计算 | 片场方案 | 开工时锁定一个提交再移植 |
| `blockout-web` | [shrimbly/blockout](https://github.com/shrimbly/blockout) | MIT | 只看过 | 边看边和 AI 说着改的 3D 片场 | 片场方案 | 交互 |
| `vlm-harness` | [7ohnson/VLM-Generation-Harness](https://github.com/7ohnson/VLM-Generation-Harness) | MIT | 只看过 | 白模、参考图、提示词的分工和检查规则 | 片场方案 | 新的实测数据 |
| `t8-code2video` | [T8mars/Comfyui-Nano-Code2video-T8](https://github.com/T8mars/Comfyui-Nano-Code2video-T8) | Apache-2.0 | 只看过 | 用规则识别运镜说法 | 片场方案 | 新功能 |
| `nanolize` | [NVlabs/nanolize](https://github.com/NVlabs/nanolize) | Apache-2.0 | 只看过 | 让单个 AI 省 token 地写场景 | 片场方案 | nano-code2video 的 skill |
| `misen` | [feifeifeimoon/misen](https://github.com/feifeifeimoon/misen) | 未识别 | 只看过 | 用短脚本描述场景 | 片场方案 | 格式 |
| `shotloom` | [AstralFoundry/shotloom-director-desk](https://github.com/AstralFoundry/shotloom-director-desk) | MIT | 只看过 | 中文运镜说法、构图辅助 | 片场方案 | 交互 |
| `orbit-mannequin` | [blackai-dev/orbit-mannequin](https://github.com/blackai-dev/orbit-mannequin) | MIT | 只看过 | 从视频提取动作再换机位 | 片场方案 | 做法 |

## 模型

软件里能下载的模型，清单取自 `assets/catalog.json` 和 `api_face_motion.py`。模型各有自己的许可，以它们的页面为准。

| Hugging Face 仓库 | 文件 |
|---|---|
| [Alissonerdx/Minimax-H3-ComfyUI](https://huggingface.co/Alissonerdx/Minimax-H3-ComfyUI) | `minimax_h3_face_motion_v1.0_ref2va_fro98_384p.safetensors`<br>`minimax_h3_character_swap_v1.1_ref2va_fro.safetensors`<br>`minimax_h3_motion_transfer_v1.0_ref2va.safetensors`<br>`minimax_h3_image_character_swap_multiple_by_color_fro_v0.1.safetensors`<br>`minimax_h3_face_motion_v1.0_ref2va_fro98_512p.safetensors`<br>`h3_upscaler_lms_v0.1.safetensors` |
| [ausboss/Ideogram-4.6-Dev-Outpaint-LoRA](https://huggingface.co/ausboss/Ideogram-4.6-Dev-Outpaint-LoRA) | `ideogram-4.6-dev-outpaint.safetensors` |
| [Comfy-Org/BiRefNet](https://huggingface.co/Comfy-Org/BiRefNet) | `birefnet.safetensors` |
| [Comfy-Org/MiniMax-H3](https://huggingface.co/Comfy-Org/MiniMax-H3) | `qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors`<br>`qwen3vl_32b_minimax_h3_int8_convrot.safetensors`<br>`minimax_h3_video_vae_int8_convrot.safetensors`<br>`minimax_h3_video_vae_fp16.safetensors`<br>`minimax_h3_audio_vae_fp32.safetensors`<br>`minimax_h3_ref2va_pruned_int8_convrot.safetensors`<br>`minimax_h3_fl2va_pruned_int8_convrot.safetensors`<br>`pika_h3_flex_ref2va_v1_bf16.safetensors`<br>`minimax_h3_fl2v_turbo_8step_v1.0_comfyui_bf16.safetensors`<br>`pika_h3_flex_fl2va_v1_bf16.safetensors`<br>`minimax_h3_fun_controlnet_union_2.0_pruned_int8_convrot.safetensors` |
| [Comfy-Org/RelayVSR](https://huggingface.co/Comfy-Org/RelayVSR) | `relayvsr_x2_lightx2v_int8_convrot.safetensors`<br>`relayvsr_flash_vae_x2_fp32.safetensors`<br>`relayvsr_x4_int8_convrot.safetensors`<br>`relayvsr_flash_vae_x4_fp32.safetensors` |
| [Comfy-Org/sam-3d-body](https://huggingface.co/Comfy-Org/sam-3d-body) | `sam_3d_body_dinov3_bf16.safetensors` |
| [Comfy-Org/sam3.1](https://huggingface.co/Comfy-Org/sam3.1) | `sam3.1_multiplex_fp16.safetensors` |
| [Comfy-Org/SeedVR2](https://huggingface.co/Comfy-Org/SeedVR2) | `seedvr2_3b_int8_convrot.safetensors`<br>`seedvr2_7b_sharp_fp16.safetensors`<br>`seedvr2_ema_vae_fp16.safetensors` |
| [depth-anything/Video-Depth-Anything-Large](https://huggingface.co/depth-anything/Video-Depth-Anything-Large) | `video_depth_anything_vitl.pth` |
| [FastVideo/FastH3-Omni-Comfy](https://huggingface.co/FastVideo/FastH3-Omni-Comfy) | `fasth3_omniref_8step_pruned_int8_convrot.safetensors` |
| [google/glr-v4](https://huggingface.co/google/glr-v4) | `metadata.json`<br>`model.tflite` |
| [google/gmr-v4](https://huggingface.co/google/gmr-v4) | `metadata.json`<br>`model.tflite` |
| [google/gnm-v4](https://huggingface.co/google/gnm-v4) | `gnm_head.npz`<br>`gnm_body.npz` |
| [HikariDawn/CodecOPSD-H3-Ref2VA](https://huggingface.co/HikariDawn/CodecOPSD-H3-Ref2VA) | `codecopsd_minimax_h3_ref2va.safetensors` |
| [hr16/DWPose-TorchScript-BatchSize5](https://huggingface.co/hr16/DWPose-TorchScript-BatchSize5) | `dw-ll_ucoco_384_bs5.torchscript.pt` |
| [Lakonik/pi-H3](https://huggingface.co/Lakonik/pi-H3) | `pi_h3_1_5_4step_dwd_adapter_int8_convrot.safetensors` |
| [LBH-123-AI/Minimax_h3_latent_Upscaler](https://huggingface.co/LBH-123-AI/Minimax_h3_latent_Upscaler) | `minimax_h3_latent_upscaler_3d_conv_v1_bf16.safetensors` |
| [ostris/ostris_h3_image_vae](https://huggingface.co/ostris/ostris_h3_image_vae) | `ostris_h3_image_vae_fp16.safetensors` |
| [sfumato-ai/AnyFlow2-H3-safetensors](https://huggingface.co/sfumato-ai/AnyFlow2-H3-safetensors) | `anyflow2_h3_ref2va_33b_4step_bf16.safetensors`<br>`anyflow2_h3_t2va_33b_4step_bf16.safetensors` |
| [sfumato-ai/MiniMax-H3-INT4](https://huggingface.co/sfumato-ai/MiniMax-H3-INT4) | `qwen3vl_32b_minimax_h3_int4.safetensors`<br>`minimax-h3-ref2va-int4.safetensors`<br>`minimax-h3-fl2va-int4.safetensors`<br>`minimax-h3-image-int4.safetensors` |
| [sfumato-ai/MiniMax-H3-NVFP4](https://huggingface.co/sfumato-ai/MiniMax-H3-NVFP4) | `minimax-h3-ref2va-nvfp4.safetensors`<br>`minimax-h3-fl2va-nvfp4.safetensors`<br>`minimax-h3-image-nvfp4.safetensors` |
| [sfumato-ai/Viggle-Remake-INT4](https://huggingface.co/sfumato-ai/Viggle-Remake-INT4) | `viggle-remake-swap-int4.safetensors`<br>`viggle-remake-edit-int4.safetensors` |
| [sfumato-ai/Viggle-Remake-NVFP4](https://huggingface.co/sfumato-ai/Viggle-Remake-NVFP4) | `viggle-remake-swap-nvfp4.safetensors`<br>`viggle-remake-edit-nvfp4.safetensors` |
| [TaoLiveAIGC/TaoMate-RefVSR](https://huggingface.co/TaoLiveAIGC/TaoMate-RefVSR) | `taomate_refvsr_upsampler.safetensors`<br>`taomate_refvsr_adapter.safetensors` |
| [Viggle/Viggle-Remake](https://huggingface.co/Viggle/Viggle-Remake) | `viggle_remake_swap_pruned_int8_convrot.safetensors`<br>`viggle_remake_edit_pruned_int8_convrot.safetensors` |
| [VoidEclipseAI/MiniMax-H3-ReFrame-VideoInpainting-LoRA](https://huggingface.co/VoidEclipseAI/MiniMax-H3-ReFrame-VideoInpainting-LoRA) | `ReFrameVideo-H3-LoRA-v1.safetensors` |
| [WarmBloodAban/Minimax-h3_Singularity](https://huggingface.co/WarmBloodAban/Minimax-h3_Singularity) | `Minimax-h3_Singularity_ref2va_Pruned_v1.3_int8.safetensors` |

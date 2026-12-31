# 调研：3D 白模 + 视频模型渲染

2026-12-31。标“我们实测”的在本机跑过，其余是别人公布的数据，没有复核。列出的项目只读了说明和部分代码，没有安装。

本机验证的结论在 [经验：机位和白模](lessons-h3.md#机位和白模)，做成功能的计划在 [片场方案](plan-3d-stage.md)。

## 一句话结论

方向成立，而且已经有人在 16 GB 显卡上用 MiniMax-H3 跑通。3D 只负责**位置、动作、机位、时间**，H3 负责**长相、材质、光影、声音**。
因为 3D 部分只需要灰方块和假人，不一定要用 Blender；Blender 适合做进阶入口，不适合当普通用户的必装件。

## 三条路线对比

| 路线 | 画面来自 | 代价 | 适合 |
|---|---|---|---|
| 全 Blender（nanolize 完整流程） | Blender 精细渲染 | 15 秒的片子模型费约 358～377 美元，另加 23～25 显卡小时 | 演示片、有预算的团队 |
| 代码动画（three.js 等） | 浏览器直接画 | 便宜 | 图解、动态图形，不写实 |
| **白模 + 视频模型** | H3 等 | 搭一个简单场景约几千到一万多 token，渲染白模几秒到几分钟，再加一次正常出片 | 剧情、运镜、多镜头短片 |

## 白模怎么交给 H3：两条通道

| | 灰模当参考视频 | 深度视频走 ControlNet |
|---|---|---|
| tela 参数 | `--ref 灰模.mp4` | `--controlnet …:1:0:0.5 --control 深度.mp4` |
| 我们实测（3070，480x864，5 秒） | 约 130 秒，机位、动作、方块对应的物体都跟上 | 112 秒；全程控制时头发发毛、快动作发糊 |
| 别人的结论 | The AI Brief 在 16 GB 卡上做了九个走廊镜头 | 日本一位作者 121 条对比：只控制**前 50% 的步数**最好。全程控制时角色一致率掉到 39%，前 50% 是 93% |
| 多镜头接续（锁上一段结尾） | 可以 | 不可以，tela 会拒绝和画布/蒙版同用 |
| 二次采样放大 | 可以，但有参考图时受 tela 限制 | 分段二采不可以 |

我们最早的 ControlNet 测试效果不好，是因为全程控制。改成只控前半段后，4 步加速下也跟得准、不发毛（2026-12-31，1 条）。

## 反复出现的经验

1. **白模越简单越好。** ProxyGenBench 测试了五个模型：白模从方块升级到细致模型，结构跟得更准，但总分没有提高。H3 用最粗的方块时总分反而最高（0.706，对比 0.646 和 0.642）。
2. **H3 不是跟白模跟得最准的。** 同一测试里，H3 的结构保持分在五个模型中最低。它的优势是本地、免费。
3. **提示词要和白模讲同一件事。** 白模里停下了，提示词也要写“停下”；还要写清哪个灰块是什么、灰色外观不要保留。
4. **假人要有朝向标记**（鼻子之类的凸起），否则容易倒着走。车也一样，要标出车头。
5. **多人用颜色区分**，我们实测过，换位也不串。别人的案例里也有用深浅灰区分的。
6. **帧数必须是 17k+5，24 fps**，白模和成片逐帧对应。
7. **一场戏只搭一次场景，多个机位去拍。** 这是解决“换个镜头场景就变样”的关键，也是文字提示做不到的。
8. **长镜头容易自己长出切点**，几秒一镜更稳。
9. **给人看的预览和给模型看的不要用同一条**：描边、文字、鲜艳颜色会被抄进成片。

## 值得借鉴的项目

| 项目 | 许可 | 借什么 |
|---|---|---|
| [wassermanproductions/blockout](https://github.com/wassermanproductions/blockout) | Apache-2.0（须署名） | **最接近我们要的。** React + TypeScript + three.js 桌面软件，50 多套灰模场景、194 种动作、39 种运镜，导出灰模和深度，自带给 AI 用的接口，也能导出给 Blender |
| [shrimbly/blockout](https://github.com/shrimbly/blockout) | MIT | 同名的另一个项目。用说话的方式让 Claude Code 搭场景 |
| [misen](https://github.com/feifeifeimoon/misen) | 未明确识别 | 用十几行小脚本描述场景，一次出灰模、深度、法线、骨骼。适合让 AI 写，省 token |
| [ComfyUI-scene-camera-action](https://github.com/arturitu/ComfyUI-scene-camera-action) | 未标明 | 像玩游戏一样用 WASD 走位来录动作，普通人最容易上手 |
| [Shotloom 导演台](https://github.com/AstralFoundry/shotloom-director-desk) | MIT | 中文界面，走位、机位、时间线的布局 |
| [VLM-Generation-Harness](https://github.com/7ohnson/VLM-Generation-Harness) | MIT | “能写成坐标的归白模，能拍下来的归资产图，其余归提示词”的分工和检查规则 |
| [orbit-mannequin](https://github.com/blackai-dev/orbit-mannequin) | MIT | 从真人视频提取动作再换机位，和我们之前的做法相近 |
| [CozyClay](https://github.com/HaD0Yun/CozyClay) | AGPL-3.0 | 只看思路，不用代码。它自测 1000 个任务：three.js 平均 102 秒、约 1.1 万 token；Blender 302 秒、约 2.7 万 token，但 Blender 画面更好的次数更多 |

## Scenario 的 Blender 插件

[scenario-labs/blender-plugin](https://github.com/scenario-labs/blender-plugin)：需要账号，生成走它的云端并按点数收费，接不了本地的 tela。可参考的是功能设计：文字转灰模、镜头路径规划、一段灰模直接去出片。

## 前沿动向

- PROFIT（arXiv 2612.45812，2026-12-29）：把场景代码直接变成模型能读的条件，跳过渲染白模，在 H3 上也做了实验。值得关注，目前离家用还远。
- vecode（[video-editing-as-coding](https://github.com/nagara214/video-editing-as-coding)）：把现成视频反推成 Blender 场景，改完再用 H3 渲回去。以后做“改机位”可以参考。

## 主要来源

- https://theaibriefyt.com/workflows/blender-camera-control-minimax-h3
- https://theaibriefyt.com/guides/minimax-h3-camera-control-guide
- https://geekoyaji.com/tech/minimax-h3-controlnet-anime-motion
- https://note.com/yosfuku/n/n173e52bf1a84
- https://alfw.ai/article/minimax-h3-blender-blockout-reference-video
- https://www.seeddance.io/blog/blender-seedance-workflow
- https://evolink.ai/blog/gpt-6-3-blender-ai-animation-workflow
- https://arxiv.org/html/2611.34457v1（ProxyGenBench）
- https://arxiv.org/pdf/2612.45812（PROFIT）
- https://github.com/NVlabs/nanolize

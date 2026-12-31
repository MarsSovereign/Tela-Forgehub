# 更新记录 / Changelog

## v0.1.1（测试版 / beta）· 2026-12-31

- 使用手册，可以在软件里打开（右上角「手册」或 F1），会翻到和当前页面对应的那一页 / User manual inside the program (Manual, or F1), open at what goes with the current page
- 助手先商量再动手：提问、给方案、点头才做，做一步停一步；做事方式可以选 / The assistant talks a plan through before it starts, and works step by step; how much it asks can be chosen
- 助手面板里有例子可以点，手册有「怎么用助手」一页 / Examples to click in the assistant, and a page about it in the manual
- AI 技能 `skills/tela-forgehub`，内置助手和外部 AI 共用；问软件怎么用，会查手册 / An agent skill shared by the assistant and other programs; questions about the program are looked up in the manual
- 外部 AI 出片前会弹窗问你 / Other programs have to ask before they render
- 修复：通义等模型的工具调用认不出来；连看几个镜头只看到最后一个 / Fixed: tool calls of Qwen and others were not understood; of several shots looked at only the last was seen

## v0.1.0（测试版 / beta）· 2026-12-31

第一个公开版本。 / First public version.

**中文**
- 以项目为中心的创作界面：镜头、时间线、故事板树谱、素材库、角色库
- 视频：文字、图片、首尾帧、多参考、续写、换人、改视频、局部重绘、表情迁移、配音
- 图片：出图、改图、扩图、局部重绘；人物卡，每一栏的宽度可以拖动调整
- 自动成片：按歌曲或旁白分镜头，出整片
- 放大、补帧、字幕、接缝调色，导出整片或剪辑工程
- 首次配置：检查电脑，下载 tela、FFmpeg 和模型
- 音乐和配音通过另外安装的 ACE Music 和 VoiceStudio 完成

**English**
- A project-based workspace: shots, timeline, story tree, library, characters
- Video: words, pictures, first and last frames, references, continuing, swapping people, changing a video, repainting, facial expressions, dubbing
- Images: new ones, edits, extending, repainting; character sheets with columns that can be dragged wider or narrower
- Auto film: shots planned to a song or a narration
- Upscaling, frame interpolation, subtitles, colour matching at the joins, export as a film or for an editing program
- First steps: checks the computer, downloads tela, FFmpeg and the models
- Music and voices through ACE Music and VoiceStudio, which are installed separately

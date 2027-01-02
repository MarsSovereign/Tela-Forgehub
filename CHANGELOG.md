# 更新记录 / Changelog

## v0.2.0-beta（测试版）· 2027-01-02

- 片场（第一步）：在 3D 里摆场景、排走位、架机位，拍成引导视频交给镜头 / 3D stage (first step): set up a place, block people and cameras, and give the guide video to a shot
- 精细场景：一句话或一张图，Blender 在后台搭出真实的房间，从哪个角度拍都一样 / Finely made places: a few words or a picture, and Blender builds a real room in the background that is the same from every camera
- 场景分三档：简单、灰模、精细，随时可以换；镜头里直接挑角度，或者带着场景和人物进片场排戏 / Places come in three grades, simple, plain blocks or finely made, and can be changed at any time; shots pick the side they are seen from, or take place and people to the stage
- 片场里说一句话就排好走位、动作和机位，接着说就接着改；“右绕 75 度”“正反打”“跟拍”这类说法直接用 / Say a sentence on the 3D stage and walking, acting and cameras are set; go on talking to change it
- 一个机位能同时做两种运镜；几个机位一键各建一个镜头；助手和外部 AI 也能排戏 / Two camera moves at once, a shot for each camera in one click, and the assistant and other programs can stage shots
- 人物能坐着做事、转头看人、边走边打电话，多了拿、递、拉开、看书、伏案、吃东西六种动作 / People do things while sitting, turn their heads and phone while walking; six more acts
- 手里能拿东西：拿起、端着走、递给别人、放下；新增花束、信、伞、行李箱等 8 种 / Things in the hand: pick up, carry, hand over, put down; eight new ones such as flowers, a letter, an umbrella and a suitcase
- 一段视频里几个人的动作可以整组取给片场，站位也照原片；走动的距离准多了 / The movement of everybody in a video can be given to the stage at once, standing as they stood; how far they walk is much closer
- 还没出片的镜头用片场的走位视频顶上：不出片就能看整片的走位和节奏，也能导出小样，写上镜头名 / Shots not rendered yet show their guide video: see the pace of the whole film before rendering, and export it with the names of the shots
- 片场里的东西会动（开过去、升降、转圈），灯光能定方向、高低、软硬和冷暖，成片的影子跟着走 / Things on the stage move (drive past, go up or down, turn round), and the light can be set; the shadows of the finished shot follow
- 片场里的人能照着真人视频演：在「要素提取」取一段，送给片场的人，机位随便换 / People on the stage can move like somebody in a real video: take the movement on the extraction page, give it to them, and film it from anywhere
- 自己做的 3D 场景（.blend、.glb、.fbx、.obj）也能用 / Places of your own (.blend, .glb, .fbx, .obj) can be used as well
- 分段出的换人和改视频：中间一段不满意，只重出那一段，前后两头锁住，接得上 / Clips swapped or edited in parts: make one part in the middle again, held at both ends by its neighbours
- 可以出一段停一下，看过再接着出；有一段失败或者中途关了软件，出好的段都还在 / Stop after each part to look at it; finished parts stay when one fails or the program is closed
- 新的换人方式「打码换人」：按轮廓把原来的人打糊再换，眼睛、头发不再串，背景不变；可以连衣服换、只换人或只换头，亮度颜色对齐原片 / New way to swap, "Blurred swap": the old person is blurred along their outline, so nothing of them comes through and the background stays; with clothes, without, or the head only, in the light of the clip
- 新配方「深度换人」：一采 6 步，二采只要 2 步 / New recipe for swaps with a depth video: 6 steps, then a second pass of only 2
- 精细场景可以自己拿着相机走进去，想拍几张拍几张；看着哪里说一句就能改，加个手办、挂个相框 / Walk into a finely made place with a camera and take as many pictures as you like; look at a spot and say what should change there
- 场景照片能一次改成实景照，几个角度对得上；有了实景照，片场交出去的镜头更像实拍 / Turn pictures of a place into real photographs that match each other; with them, shots from the stage look filmed
- 适配 tela 0.6.4：多了采样器 unipc；手机竖拍的照片当首帧或参考图不再花掉 / Works with tela 0.6.4: new sampler unipc, and photos turned by the phone are read the right way round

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

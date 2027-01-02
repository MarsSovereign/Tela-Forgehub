# 已知问题 / Known issues

v0.2.0-beta

## 中文
- **只有 Windows 版**，而且要 NVIDIA RTX 30 系或更新的显卡。tela 的现成安装包不含 RTX 20 系，要自己编译。
- **程序没有代码签名**，第一次打开时 Windows 会提示“未知发布者”。
- **显存小于 16 GB 的卡没有测过。** tela 自己说明可以在小显存上跑，但 Forgehub 这边没有验证。
- **一次只跑一个生成任务。** 有两张显卡时也只用设置里选的那一张。
- **带参考图时，不能同时用潜空间二次采样**，软件会自动只跑一次采样。这是 tela 的限制。
- **接得很长的片子会慢慢变暗、变色。** 一条线接五六段以上时建议换个机位硬切一次，或在项目设置的「段落衔接与防劣化」里打开相应选项。
- **片场还在开发早期**，会有 bug 和不顺手的地方，做法和界面以后也可能改。重要的项目请先备份。
- **精细场景要另外安装 [Blender](https://www.blender.org/download/)**（免费），还要接一个能看图、能力强一点的 AI。灰模场景两样都不用。自己导入的 3D 场景只要 Blender，但不能用一句话改。
- **精细场景里的家具不能直接拖**，在「编辑场景」或「走进去拍照」里说一句来改。摆得不合理的东西（比如灯垂到了桌面），成片里会被画成别的东西，出片前先改好。
- **场景改过以后，实景照要重新改一次。** 实景照里的小东西可能和 3D 里不完全一样。
- **用实景照的镜头，一镜 5 秒左右最像实拍。** 一镜 10 秒会偏回 3D 的样子，长戏请分成几镜接着拍。
- **片场管位置、走位和镜头**，不管手指和表情。转身往哪边转，模型不一定照做。
- **打码换人**靠轮廓认人：人被挡住很多，或者几个人贴在一起时，出片前先看一眼蒙版。
- **人物卡调栏宽只适合人形角色。** 用 H3-Image 时，调过栏宽会自动附上人形的排版图，动物、机器人这类角色会被画成人。这类角色请用默认栏宽。
- **以前版本的设置**：没有保存完整设置的旧版本，切回去时只能恢复提示词、时长和接缝。
- **助手**只看得到几张截图，动作和声音好不好要你自己判断；换人、局部重绘这类它做不了，会告诉你去哪一页。

## English
- **Windows only**, with an NVIDIA RTX 30 series card or newer. tela's ready-made build leaves out the RTX 20 series; for those it has to be compiled.
- **The program is not signed**; Windows says "Unknown publisher" the first time.
- **Cards with less than 16 GB have not been tested.** tela says it runs with less, but that has not been checked with Forgehub.
- **One generation at a time.** With two graphics cards, only the one chosen in the settings is used.
- **Reference pictures and latent second-pass sampling do not go together**; the program then samples once. This is a limit of tela.
- **Very long chains drift** darker and off-colour. After five or six joined parts, cut to another angle or turn on the options under "Joins and long videos" in the project settings.
- **The 3D stage is at an early point.** Expect bugs and rough edges; how it works and looks may still change. Back up projects that matter.
- **Finely made places need [Blender](https://www.blender.org/download/)** (free) and a stronger AI that can see pictures. Plain blocks need neither. A 3D place of your own only needs Blender, but cannot be changed with words.
- **Furniture in a finely made place cannot be dragged**; say what should change under "Edit" or while walking through it. Things that stand oddly, such as a lamp that hangs down to the table, turn into something else in the shot: put them right first.
- **After a change to a place its real photos have to be made again.** Small things in them may differ from the 3D place.
- **Shots led by real photos look best at some 5 seconds.** At 10 seconds they drift back to the look of the 3D place; split a long scene into shots that go on from each other.
- **The stage decides places, walking and cameras**, not fingers or expressions. Which way somebody turns round is not always followed.
- **The blurred swap** goes by the outline of a person: look at the mask first when they are mostly hidden or stand close to others.
- **Changing the columns of a character sheet suits human figures only.** With H3-Image the layout picture then goes along, and its figures are human: animals and robots come out as people. Keep the usual widths for them.
- **Older versions of a shot** made before their settings were saved only bring back prompt, length and join.
- **The assistant** only sees a few frames; whether movement and sound are right is for you to judge. It cannot swap people or repaint parts, and tells you which page does.

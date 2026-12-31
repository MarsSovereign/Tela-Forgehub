# 已知问题 / Known issues

v0.1.1

## 中文
- **只有 Windows 版**，而且要 NVIDIA RTX 30 系或更新的显卡。tela 的现成安装包不含 RTX 20 系，要自己编译。
- **程序没有代码签名**，第一次打开时 Windows 会提示“未知发布者”。
- **显存小于 16 GB 的卡没有测过。** tela 自己说明可以在小显存上跑，但 Forgehub 这边没有验证。
- **一次只跑一个生成任务。** 有两张显卡时也只用设置里选的那一张。
- **带参考图时，不能同时用潜空间二次采样**，软件会自动只跑一次采样。这是 tela 的限制。
- **接得很长的片子会慢慢变暗、变色。** 一条线接五六段以上时建议换个机位硬切一次，或在项目设置的「段落衔接与防劣化」里打开相应选项。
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
- **Changing the columns of a character sheet suits human figures only.** With H3-Image the layout picture then goes along, and its figures are human: animals and robots come out as people. Keep the usual widths for them.
- **Older versions of a shot** made before their settings were saved only bring back prompt, length and join.
- **The assistant** only sees a few frames; whether movement and sound are right is for you to judge. It cannot swap people or repaint parts, and tells you which page does.

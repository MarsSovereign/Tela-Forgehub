<div align="center">

<img src="docs/images/icon.png" width="96" alt="">

# Tela Forgehub

**Turn an idea into a finished film on your own computer: write shots, render, join them, add sound, export.**

[Download](https://github.com/MarsSovereign/Tela-Forgehub/releases) · [Three steps to start](#three-steps-to-start) · [Questions](#questions) · [中文](README.zh-CN.md)

</div>

![Lighting the lamps on a snowy night: all four shots were made in Forgehub](docs/images/demo.gif)

> This is a **beta**. Everything in it works, but it has only been used at length on the author's own computer. Please [tell us](https://github.com/MarsSovereign/Tela-Forgehub/issues) what goes wrong.

## v0.2.0-beta: the 3D stage

The biggest change in this version is the **3D stage**. Set up a place, block people and cameras in 3D, and give it to a shot. Where people stand, how they walk and what the camera does follow what you staged.

![The stage: things to add on the left, the place and its people in the middle, the timing below, the camera on the right](docs/images/stage-en.webp)

On the left what was staged, on the right the shot made from it:

![Left: on the stage; right: the finished shot](docs/images/stage-result.webp)

- Arrange it yourself, or say in a sentence how it goes and let an AI do it.
- Use plain grey layouts, or have an AI build a real room and walk into it with a camera.
- How it works: [the page in the manual](docs/manual/en/stage.md).

> **The stage is at an early point, which is why this is a beta.** You may meet all kinds of bugs and rough edges; it will be improved from version to version. Back up your `data` folder before you update, and please [tell me](https://github.com/MarsSovereign/Tela-Forgehub/issues) what goes wrong.

### Why there is no MAGI-2 yet

tela supports MAGI-2, but this version of Forgehub does not. The main reason is that it is not practical on an ordinary home computer yet: the smallest version is about 170 GB, and by the measurements of tela's author a clip of 5 seconds at 512×896 takes 8 minutes on a 24 GB RTX 4090 and 27 minutes on an RTX 3090.

It is not off the table. A branch of its own is planned, I keep following what the community does, and it will come into a regular release when the time is right.

## A few words first

### Why I made this

I don't mind admitting it: I am a ComfyUI beginner myself.

ComfyUI is excellent. It is open and free, its ecosystem is rich, and new models often run in it soon after they appear. The other side of that is how complex and heavy it has become. Tutorials, workflows and nodes are everywhere, good and bad mixed together, and it is dizzying to look at. Without someone to guide them, ordinary people can run out of enthusiasm before they have even worked out where to begin.

Then I happened upon [tela](https://github.com/sfumato-ai/tela). It made it far easier to run open video models such as MiniMax-H3 efficiently, so that people with an ordinary home computer can also enjoy bringing the pictures in their heads to life. To the developers of tela, sincerely: thank you.

tela also set me thinking. If it could lower the bar for hardware, could I make something that lowers the bar for using it?

That thought is where Forgehub began.

### What I want it to be

A practical set of tools for making content, built on the tela runtime, **with the project at its centre**.

### About me, and what is still lacking

This is the first application I have built from scratch. I lack experience and time was short, so much of the design is still rough, and there is surely plenty left to improve. I will keep working on the design, the way things operate and the guidance for newcomers in the versions to come.

My means are limited too. The whole of development was done on one ageing RTX 3070 16 GB, which is entry level for AI. To save time, nearly all testing was at low resolution and with few steps. I could not check everything that may happen at higher settings or on other cards.

So if something feels awkward or goes wrong, please do [tell me](https://github.com/MarsSovereign/Tela-Forgehub/issues). I will read every report carefully and fix problems as soon as I can.

### Come and build it with me

One person's energy and knowledge only go so far. If this idea speaks to you, I warmly invite you to join in. Code, design, tutorials, testing or a single suggestion: each is a real help to this project.

### My promise, and one request

**Forgehub will always be open source.**

You are welcome to build on it and make something better. I ask only one thing: **versions built on it must stay open source too.**

Do not resell this software to people who don't know it is free, and do not turn it into a closed, paid product. It was made to lower a barrier; please don't make it one more barrier in front of someone else.

## What it does

Forgehub is a desktop program for Windows. Pictures and videos are made on your own graphics card by [tela](https://github.com/sfumato-ai/tela), mainly with MiniMax-H3 and Ideogram 4.6. Your material and your films stay on your computer. The interface comes in Chinese and English; the pictures below show the Chinese one.

![Main window](docs/images/main-en.webp)

- **One project from start to finish**: list of shots, timeline, library and characters in one window, and the whole film exported from there.
- **Video**: from words, pictures, first and last frames, several references, reference videos and sounds. Also continuing a clip, swapping people, changing a video, repainting a part and carrying over facial expressions.
- **Many versions of a shot without a mess**: the story tree has one card per version and shows which version it was made from. Click a card and the whole line changes with it, prompt and settings included.
- **A 3D stage**: set up a place, block people and cameras in 3D, or just say how it goes. People and camera follow it, and another angle is still the same place.
- **Shots that join**: go on from the end of the shot before, or retake a shot with both ends held.
- **Characters made once**: make a character sheet, then write @name in a prompt to have them in the shot.
- **Auto film**: give it a song or a narration; it plans shots to the sound and makes the film.
- **Finishing**: upscaling, frame interpolation, subtitles, music, colour matching at the joins, and export for an editing program.

| Story tree | Character sheet |
|---|---|
| ![Story tree](docs/images/tree-en.webp) | ![Character sheet](docs/images/sheet-en.webp) |
| **Images** | **First steps** |
| ![Images](docs/images/image-en.webp) | ![First steps](docs/images/setup-en.webp) |

## What you need

| | |
|---|---|
| System | Windows 10 / 11, 64-bit |
| Graphics card | NVIDIA RTX 30 / 40 / 50 series, with a driver that supports CUDA 12.8 or newer |
| Memory | 32 GB or more recommended |
| Disk | About 230 MB for the program. The models for video take about 33 GB (INT4) or 54 GB (INT8) |

It was developed and tested on an RTX 3070 16 GB with 32 GB of memory. Cards with less video memory have not been tested.

For a sense of speed: the shots above are 1280×704, 5 seconds, one reference picture, 4 steps, and took about 70 seconds each on an RTX 3080 20 GB.

## Three steps to start

1. **Download and unpack**: get `Tela-Forgehub-win64.zip` from the [releases](https://github.com/MarsSovereign/Tela-Forgehub/releases), unpack it into a folder you can write to (not `C:\Program Files`) and open `Tela Forgehub.exe`.
2. **Follow "First steps"**: it checks your computer, then downloads tela, FFmpeg and the models. If you already have models, for instance in ComfyUI, add their folder and nothing is downloaded twice.
3. **Make a first clip**: click "Write a shot yourself", choose one of the "Starter" recipes, write a sentence and press `Ctrl+Enter`.

**Keep the first one small and short**: a low resolution and 2 to 3 seconds. Once that works, go larger.

> **Windows says "Unknown publisher"?** The program has no paid code-signing certificate, so Windows may stop it the first time. Choose "More info", then "Run anyway". If in doubt, check the file against the SHA-256 on the release page first.

## Finely made 3D places need Blender

The plain layouts of the stage work right away. To have a real room built, or to use a 3D place of your own, install [Blender](https://www.blender.org/download/) (free, 4.2 or newer); it is found by itself. Having a place built by an AI also needs [an AI that can see pictures](docs/manual/en/ai.md).

## Music and voices are installed separately

| Program | What for |
|---|---|
| [ACE Music](https://github.com/ACE-Music/ACE-Music-V1-Flash) | Songs, covers, redoing a part, scores |
| [VoiceStudio](https://github.com/debpalash/VoiceStudio) | Voice-over, voice cloning, voice changing, translated dubbing, separating voices, transcribing |

tela supports a limited set of models and has none for music or speech yet. Forgehub therefore only connects to these two programs. **It contains neither the programs nor their models.**

To use them, install each one as its own page describes, get the models inside that program, then open Forgehub. It finds them by itself; if not, set the place under Settings → Sound.

Pictures and videos work without them. The sound that comes with a video is made by H3 and needs neither.

## Manual

The [user manual](docs/manual/en/README.md) goes by what you want to do: write a shot, keep a person the same, join shots, swap people, make pictures and songs, export, and what to do when something goes wrong.

## Let an AI do it with you

Connect a language model (Qwen, Claude, a local one), click “Assistant” at the top right and say what you want:

> I'd like a short film about meeting again on a rainy night
> Make shot 3 a sunset, change nothing else
> Look at the new shots. What is not good?

It asks what it needs to know, shows a plan, starts when you agree, and shows you every step. More examples: [How to use the assistant](docs/manual/en/assistant.md).

**Claude Code, Codex and other AIs can work in Forgehub too.** [`skills/tela-forgehub`](skills/tela-forgehub/SKILL.md) is the manual for them: how to write a shot, how to keep a person the same, what was tried and did not work. The assistant has it built in; for others see [What is the skill?](docs/manual/en/assistant.md#what-is-the-skill)

## Questions

**How do I update?**
Close the program, put the `Tela Forgehub` folder from the new archive over the old one and replace files of the same name. Your settings, projects and downloaded models are in `data`, `models` and `tela` and are not touched. A copy of `data` beforehand is still a good idea.

**How do I remove it or move it to another computer?**
There is no installer; everything is in this one folder. Delete it to remove the program, copy it to move. Models and projects you keep elsewhere do not come along.

**Out of video memory or memory?**
Lower the resolution and the length first, then choose INT4 models. The limit for video memory can also be lowered in the settings.

**Downloads are slow or broke off?**
Choose another source under Settings → Get models: ModelScope, hf-mirror or Hugging Face. Click again and it goes on where it stopped.

**Does it upload anything of mine?**
Everything is generated on your computer. It goes online only to download models and components, to look for updates, and to use an online language model for writing prompts if you have set one up yourself.

**Why can't the AI write prompts?**
That needs a language model you connect yourself, local or online. The program works without one; you then write the prompts.

More in [docs/KNOWN_ISSUES.md](docs/KNOWN_ISSUES.md).

## Reporting a problem

Open an [issue](https://github.com/MarsSovereign/Tela-Forgehub/issues) with your graphics card, the program's version and what you did, and add the result of Settings → Check and repair → Check. It may contain folder names from your computer; remove them first if you mind.

## License

**Source available, free for noncommercial use.** “Open source” on this page means that the source stays public for good and may be changed and shared, but not used commercially. Personal work, study and research are free. Use in a company, for paid work or for sale needs a commercial license first: [COMMERCIAL.md](COMMERCIAL.md).

**Changed versions must be public too.** If you share a changed version with others, you must publish its complete source under the same terms. Changes you keep to yourself need not be published.

Full terms are in [LICENSE](LICENSE), third-party material in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

tela and the models have licenses of their own; please read them before use.

To read the code or build it yourself, see [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md). To take part, start with [AGENTS.md](AGENTS.md); it leads to the maintainers' pages (in Chinese).

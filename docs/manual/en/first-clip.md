# Set it up and make the first clip

## 1. Unpack
Unpack `Tela-Forgehub-win64.zip` into a folder you can write to, not into `C:\Program Files`. The drive should have 60 GB free or more, as models go there too unless you say otherwise.

Double-click `Tela Forgehub.exe`. If Windows says "Unknown publisher", choose "More info", then "Run anyway".

## 2. First steps
This opens by itself the first time. It has four steps; each can be left out and done later.

![First steps](../../images/setup-en.webp)

1. **This computer**: graphics card, driver, memory and disk.
2. **Runtime**: downloads tela and FFmpeg. If you have tela already, choose yours.
3. **Models you have**: if you downloaded models for ComfyUI, add its `models` folder and nothing is downloaded twice.
4. **Get what is missing**: tick what you want to do and choose a precision. Only what is missing is listed.

**Which precision?**

| Precision | Good for |
|---|---|
| INT4 | Any card, and the smallest. Take this one if you are not sure |
| NVFP4 | RTX 50 series, faster |
| INT8 | The most precise, and the largest |

You can close the window while it downloads; “Queue” at the top right shows how far it is. To open it again: “⚙ → Check and repair → Open the first steps”.

## 3. The first clip
1. Click the project's name at the top left, then “New project”. Give it a name and click “Create and go on”. If you are not sure about the pages after that, click “That is enough”.
2. Click “Write a shot yourself”.
3. Under “Recipe”, at the top on the right, choose a **Starter**:
   - "Text & frames" for words alone, or with a first and last frame;
   - "References" when you have a picture of somebody.
4. Write a sentence under “Prompt”, for example: `A red fox trots through fresh snow at dawn, the camera follows from the side. Sound: soft footsteps in snow.`
5. Further down, under “Canvas and length”: choose 3 seconds, and **50%** for “Draft size”.
6. Press `Ctrl+Enter` for a draft.

You see a live preview while it renders, and the clip in the middle when it is done. On an RTX 3080 20 GB a clip like this takes about 30 seconds, and about 70 at full size. The first one takes longer, because the models have to be loaded.

## Tips
- **Small first.** Use a low resolution and two or three seconds until you know that it runs.
- **Prompts work best in English.** You can [connect an AI](ai.md) and let it write them.
- If something is missing the program says so. Click that line and it takes you there.

Stuck? See [When something goes wrong](trouble.md).

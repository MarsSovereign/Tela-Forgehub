# Models, recipes and speed

## Which models
A video needs at least four: **a main model, a text encoder, a video decoder and an audio decoder**. Tick what you want to do under “⚙ → Get models” and the right set is chosen.

**There are two kinds of main model**
- **FL2VA**: from words, and from first and last frames.
- **Ref2VA**: with references, characters and swaps.

If you want both, install both. A LoRA for speed has to fit the main model.

Models you already have: “⚙ → Models and folders → Add folder”. They are read where they are, not copied.

## Recipes
A recipe is a whole set of settings: models, LoRAs, steps, size.
- Begin with a Starter. To swap one person and keep the background, take the one called “Blurred swap”; with a depth video, take the one called “Depth swap”.
- When you have found something good, click “Save as recipe”.
- You can export recipes as files, and “Import ComfyUI” reads the settings of a workflow.
- One set for the whole project: “Project → Render defaults”.

## It is too slow
Try these in order, the most effective first:
1. A LoRA for speed; 4 to 8 steps are enough then.
2. A smaller size.
3. A shorter clip.
4. NVFP4 (50 series) or INT4.
5. With a reference video, set “Reference token pruning” to codec. Its LoRA is a separate download.

The first clip takes longer because models are loaded. Jobs with the same model run faster one after another: “Group by model” in the queue.

## Not enough video memory
1. Close other programs that use it: ComfyUI, games, local language models.
2. Lower the resolution and the length.
3. Use INT4 models.
4. Lower “VRAM budget” by one step under “⚙ → Performance”. What does not fit is moved in from memory: slower, but it runs.

If memory itself runs out, put the “Overflow folder” on an SSD.

## Some settings

| Setting | Meaning |
|---|---|
| Steps | With a LoRA for speed, use its number. More is not always better |
| CFG | 1 means off. Above 1 it takes twice as long, and only then does the negative prompt work |
| Seed | -1 is random. Use a fixed number to get the same result again |
| LoRA strength | Start with what its author says. If the style is too strong, lower it, or let it work only on the later steps under “Works at” |

Leave the rest on automatic. “?” on the right explains every setting.

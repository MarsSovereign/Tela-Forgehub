# Models, recipes, size and speed

## What goes together

| Shot | Main model | Starter recipe |
|---|---|---|
| Words only, first or last frame, goes on from a shot | FL2VA | the one for "Text & frames" |
| `@name` with pictures, references, voices | Ref2VA | the one for "References" |
| Swapping one person, same background | Ref2VA | "Blurred swap": the closest. The user chooses what is replaced (person + clothes, person with the same clothes, head only) and has to click "Outline who is replaced" first. Face and hair go under "New character", the clothes in the box above |
| Swapping people with a depth video | Ref2VA | "Depth swap": small first, then 2 steps that enlarge and mend faces |

- The LoRA for speed must be of the same kind (fl2va or ref2va in its name). A wrong pair gives mush, or ignores the prompt.
- A project where characters appear takes the Ref2VA recipe for **all** shots; it can do the others too. Mixed models look different from shot to shot.
- `list_recipes` has the settings; pass them on whole, as `settings`. For the whole film `set_scene_settings`, for single shots `update_shot`.
- Steps, sampler and `knots` belong to the LoRA. Do not change one of them alone.

## Size and length
- `size` is "WxH" with `aspect`: "custom", both multiples of 32. Usual: 1344x768, 1280x704, 960x544, 640x352; upright the other way round.
- **Smaller drafts**: leave `size` alone and pass `scale` to `render_shots`, e.g. 0.5. Drafts then have the framing of the final.
- Time grows faster than size and length.
- `seconds` is fitted to 17k+5 frames: 5 becomes 5.17.

## When a render fails
Read the error with `list_jobs`.
- **Out of video memory**: the message names who holds it. Ask the user to close that. Otherwise a smaller `scale` or shorter shot, then INT4 models. The number of shots in the queue does not matter; they run one after another.
- **Missing model**: the user gets it under "⚙ → Get models". You cannot download it.
- **Two settings do not go together**: turn off the one the message names.
- The same error twice: stop and tell the user. Do not go on trying.

## Faster
In this order: LoRA for speed, smaller, shorter, INT4 or on RTX 50 cards NVFP4.

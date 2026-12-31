# Swap people, change a video, dub it

All of this is in the row at the top right: Swap, Edit and Dub.

## Which one do I need?

| What you want | Use |
|---|---|
| Same movement, another person | “Swap” |
| Other clothes, background or object | “Edit → Viggle video edit” |
| Change a small part of the picture | “Edit → Inpaint” |
| Turn a wide clip into an upright one | “Edit → Outpaint” |
| Take out a passer-by, a watermark, clutter | “Edit → Remove / replace” |
| Only expression and lips | A generated shot with a reference video used as “Face motion” |
| Give a silent video sound | “Dub” |

## Swap people
1. Add a **picture of the new character** and the **source video**.
2. To change the place as well, add a “Background reference”.
3. Click “AI watch and write”, or edit the prompt yourself.
4. Under “Clip length” begin with the “5 s trial”; do the whole clip once it is right.

**Which engine**
- “Ref2VA classic swap”: the usual choice; it can change the background too.
- “Viggle swap”: 6 steps, fast. Make a “Painted first frame” with the new character in it; from a character sheet alone the swap often does not happen.

**If the movement is not followed**, change “Where the movement comes from”: the clip, then “Clip + depth”, then “Grey body”. Try the clip first; it is the simplest.

**Tips**
- A long clip is steadier in parts than in one go.
- If your picture shows the character from several sides, tick the box for a turnaround.
- For several people: “AI: who is who”, then a picture for each. Up to 7.
- Do not write "remove the old bamboo forest"; it often makes one appear. Only describe the new picture.

## Change a video
“Viggle video edit”: first make the first frame look the way you want (the picture page can do it), add it under “A retouched key frame”, and write what changes. With a good first frame the whole clip holds.

“Inpaint”: paint over what should change and describe only that. The rest stays as it is.

“Outpaint”: choose the new shape and drag the picture to decide which side is filled. Click “Finish the first frame” first; it is steadier.

“Remove / replace”: cover the whole area the thing moves through. If it is only there for a moment, give the seconds.

## Face motion
Your character speaks and acts like a performance on video.
1. Add a picture of the character.
2. Add the performance as a reference video, used as “Face motion”. It opens a window of its own.
3. The first time it needs some components; the window says how large they are.
4. Click “Take the head”, then render.

The performance needs a clear face from the front, not too small. Two people at most.

## Take out only movement, depth or sound
The page “Extract” gets movement, skeletons, depth, outlines, cut-outs, cuts, speech and backing tracks out of a video. Each one says what it is good and bad at, and you can take several to compare.

## Dub a video
The picture stays, only sound is made. You can add a reference voice, but it has to suit who is seen: a woman's voice for a man is usually ignored.

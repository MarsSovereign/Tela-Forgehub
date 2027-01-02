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

**Same background, one person**: pick the recipe “推荐 · 打码换人 Blurred swap · Pika 6 + 2”. It is the closest swap there is.
1. Choose “What is replaced”: “Person + clothes”, “Person, same clothes” or “Head only”.
2. Click “Outline who is replaced”. The old person is outlined and blurred, and the new character is cut out along with it.
3. Under “New character” write face and hair; the clothes have a box of their own above. “AI describe” does both. The clothes can be left empty.
4. After changing “What is replaced”, click “Outline again”.

It replaces one person at a time and keeps the background of the clip. Parts with nobody in them are the clip itself. For a new background use the depth or the grey body.

**Swapping with a depth video**: pick the recipe “推荐 · 深度换人 Depth swap · Pika 6 + 2” and take the depth once. It renders small first, then enlarges and mends faces in 2 steps: fast, and the framing stays.

**A long clip** is steadier in parts than in one go, and needs less memory. “Cut and divide” is where you do it.
- Tick “Stop after each part” and it waits after every part. Look at it, then choose “Next part”, “This part again” or “All the rest”.
- One part in the middle is bad: right-click the version, “Make parts again...”, and tick only that one. Its neighbours hold it at both ends, so what follows can stay.
- You may change the prompt before you go on. Leave the parts and the size alone, or the finished ones no longer fit.
- If a part fails, those before it are kept as a version. If you close the program half way, choose “Go on” in the queue next time; finished parts are not made again.
- When many shots are rendered in one go it does not stop; each one is made to its end.

**Tips**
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

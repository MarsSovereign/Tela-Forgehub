# Join shots

## Cut, or go on?
| | Cut | Going on from the shot before |
|---|---|---|
| Effect | A new picture | It continues from the last moment |
| For | Another angle, place or time | One long take, movement that must not break |

**Most of the time a cut is right**; films are made that way. The more you join, the more the picture drifts.

## Go on from the shot before
1. Select the second shot and set “Start” to 22 frames.
2. In the prompt: it begins in the pose the last shot ended in, holds a beat, then moves. Describe people, clothes and sound in the same words as before.
3. Render.

Or right-click a shot on the timeline:

| Menu | Effect |
|---|---|
| “Continue” | A new shot that goes on from the end of this one |
| “Lead in” | A new shot in front that ends on the beginning of this one |
| “Bridge to the next shot” | A shot between two others, joined at both ends |
| “End on the next shot” | Rendered again, it ends on the start of the next one |

Take 22 frames as a rule. With 5 the model cannot see how somebody moves, and there is a hitch.

**When a shot has to land on a picture**, write how the last second or two lead there. Do not change the framing or bring in something new at that point, or it will cut.

## Many versions without a mess
Beside the timeline is the “Storyboard tree”: one card per version, shots from left to right, versions from top to bottom.

![Storyboard tree](../../images/tree-en.webp)

- **Click a card and the whole line changes with it**, prompt and settings included.
- Solid lines are joined; dashed ones with scissors are cuts.
- “Continue” at the right end writes the next shot.
- Drag from the edge of a card to a later one: cut, render again, or put a shot in between.
- To use only the first part: drag “Next shot leaves at” at the bottom to where you want it.

## Only a moment is bad
You need not render all of it again:
- “Redo a moment”: only the chosen frames are drawn anew.
- “Take 17 frames off the end”: drops a bad ending and goes on from there.
- “Repair a small face”: a face far away is enlarged, drawn again and put back.
- “Clean up the whole clip”: goes over everything lightly.

All of these are in the menu of the picture.

## A seam shows
Click the small diamond between two shots on the timeline, and “Watch the seam” first.
- The colour jumps: keep “Match colours at seams” on when you export. It is on by default.
- The movement jumps: try “Repair both sides” or “Insert a bridge”.
- “Smooth seams (RIFE)” makes that moment softer; use it only when the movement really jumps.

## Long films that keep their look
After five or six joined shots the picture slowly gets darker, off-colour and softer, and faces may change.
1. **Cut to another angle every five or six shots.** Nothing helps more.
2. For many joined shots in one place: “Project → Joins and long videos”, and turn on “Keep to the first shot”. Start with “One picture”; if it still drifts, use “A short clip”. Leave it off when the place changes.

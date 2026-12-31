# Write a shot

## Steps
1. Click `+`, then “New shot” on the left, or press `Ctrl+N`.
2. Choose a [recipe](models.md); for the first time, a Starter.
3. Add pictures, videos or sounds if you need them.
4. Write the prompt.
5. Choose shape and length.
6. `Ctrl+Enter` for a draft; the final once you like it.

You need not choose between text-to-video and image-to-video: **what you put in decides what is made**.

## References
There are three boxes: pictures, videos and sounds. Click a file in one of them and set what it is **used as**.

**These are carried out exactly:**

| Used as | What happens |
|---|---|
| “First frame”, “Last frame” | The video starts from, or ends on, this picture |
| “Keyframe” | At a given second the video passes through this picture |
| “Go on from it” | Continues from the end of a video |
| “Control video” | Poses, depth or outlines hold the picture frame by frame |
| “Face motion” | Moves the expressions and lips of a video onto your character |
| “Lock” (sound) | The sound is used as it is, and lips and movement follow it |

**Everything else is a reference**: words tell the model how to use it, and it will not be identical. People, places, movement, camera, voice, music style and so on.

- Give a file a name and write `@name` in the prompt to mean it.
- “Analyse” fills in name, content and description.
- People and places that come back are easier to handle as [characters](characters.md).

## The prompt
- **Plain, concrete, in order of time**: shot size and place first, then what happens, then the sound.
- A shot is **one continuous take**. One or two things in 5 seconds are enough.
- Write what can be seen. "She lowers her head and slowly crushes the letter" works better than "she is sad".
- Do not write "no this" or "without that". CFG is usually 1, and then it often makes the thing appear. Say what is there instead: "an empty street".
- Put sounds beside the action: footsteps, a door, speech. “Line” inserts dialogue; keep it in the language it is spoken in.
- “Prompt guide” has more, and “Official template” fills in the sections.

To have it written: put down a few words in any language and click “AI write”. You need to [connect an AI](ai.md) first.

The program never changes your prompt behind your back. “See the final prompt” shows what is sent.

## Shape and length
- Try it small first and enlarge later. Time grows quickly with size.
- About 5 seconds is the safest. The longer the clip, the more likely the model cuts by itself.
- Lengths are fitted to what the model can do, so it is 5.2 seconds and not 5.

## Draft and final
- “Render draft”: smaller, by “Draft size”, to choose framing and movement.
- “Render final”: the full size you set.
- “Finish draft” (right-click a version): doubles the size of this draft and refines it; **the composition stays**. When you like a draft this is safer than rendering again.

Not happy? Right-click and choose “Another take”: same settings, another seed. Each one is a new version, and the old ones stay.

## Very long shots
Try it in one pass first; if it fits into video memory, nothing holds together better. If it does not, use “Long video in windows”, which explains itself. If you want to judge it part by part, make several shots and [join them](joining.md).

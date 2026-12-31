# Writing a shot

The prompt is all the video model knows. It makes picture and sound together, 24 frames a second, best at 3 to 8 seconds.

## Form
English, one paragraph, in order of time: **shot size and camera, place and light, who does what, how it ends, then the sound.**

> Medium shot at eye level, slow push-in. A narrow stairwell at night, one flickering tube light. @小林 stops in front of a green metal door, checks a wet receipt and knocks three times. He waits, breathing hard. Sound: three knocks on metal, rain muffled outside, a television behind the door.

- **One main action**, two at most. Walking up, checking, knocking and the door opening are two shots.
- Write what a camera sees. Not "he is nervous" but "he wipes his palm on his jacket".
- One camera movement, named plainly: static, slow push-in, pans left, follows from behind.
- Sound at the end or beside the action that makes it. Say "No music" only if music would be expected; "Sound: rain" is enough.
- CFG is 1 in the usual recipes: negations are read as wishes. Replace "no people" by "the empty street".
- Leave out quality words: 8k, masterpiece, highly detailed.

## What not to repeat
- The looks of an `@name`: its description comes along by itself. Write only what is particular to this shot, such as "his jacket now soaked".
- What several shots share goes into `look` of `add_shots`; it is put in front of every one of them. It may only hold what is true of **every** shot: medium, texture, colour. Not the time of day or a lamp, or every shot will show it.

`set_look`, `wish` and `avoid` are the user's standing wishes for the project. They are not added to prompts by themselves: work them in. Do not fill them in unasked.

## Length
- Time the action by playing it in your head. Most single actions take 3 to 5 seconds.
- Dialogue: about 4 Chinese characters or 2.5 English words a second, plus a second.
- Over 8 seconds the model starts cutting by itself.

## Dialogue
Spoken words stay in their language: `@小林 (S1) says: <d>[Chinese] 姐，是我。</d>`. The same person keeps the same (S1) in all shots. One speaker at a time, facing the camera. If a voice has to be the same in every shot, record the lines first, see `sound`.

## References in a shot
`ref_items` in `settings` are files; `<Picture 1>` in the prompt is the first. Say what each is for: "the jacket from <Picture 1>". For anybody who comes back use a character instead.

A first frame (`first_frame`) pins how the shot opens. Then describe what happens **from that picture on**, with the light it has.

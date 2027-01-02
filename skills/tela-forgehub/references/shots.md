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

## Staging a shot in 3D
Words alone do not hold a path, a turn of the camera by so many degrees, or who stands where. For such shots, or when the user asks for 片场 / the 3D stage:
1. The prompt names the place (`@place`) and the people (`@name`). A place that is only a picture needs `layout`, the nearest plain one.
2. `stage_shot` with one or two plain sentences: who walks where and does what, then the camera: framing, side, move ("medium, from the front left, slowly in to a close-up", "round her from behind to the face", "shot and reverse shot"). Empty `say` stages what the prompt says.
3. Read what comes back: what each camera shows, and notes in brackets such as `[out Ann]`. Call it again with what is to change; the rest stays.
4. `film_stage` gives the guide to the shot. In a finely made place that takes minutes for each camera, in the background. Several cameras become several shots.
5. The stage writes its own lines in front of the prompt; leave them. What the shot says itself has to tell the same: who is there, what happens. Change it when something else was staged.
6. Then `render_shots` as usual. Needs a Ref2VA model.

`stage_shot` also takes things that move by themselves ("a car drives past from the left", "the scooter turns once round on the turntable") and the light ("low warm sun from behind on the left"): H3 follows both, shadows included. When the light is set there, the prompt must not ask for another one. In a finely made place the light is the place's own. Somebody can pick up, carry, hand over and put down what is there ("takes the cup from the table, walks over and hands it to @B").

A movement the built-in acts do not cover (a dance, a fight, one particular gesture) can come from a real video: the user takes it on the extraction page (要素提取, 灰模) and gives it to the person on the stage. Movements the project already has can be named in `say` ("she does the movement “dance · 灰模”, then waves"). You cannot extract them yourself; tell the user where it is.

Shots from a finely made place look most like filmed ones when the place has photographs: then the guide only leads the first half of the steps and the photograph does the rest. If a shot looks like a computer picture, tell the user to open the place, "Walk in and take pictures" (走进去拍照), choose some and "Make the chosen ones into photographs" (选中的改成实景照), then film the stage again. You cannot do that part yourself. Keep such shots at some 5 seconds and let the next one go on from them: at 10 seconds they drift back to the look of the 3D place.

Do not stage a shot that is fine with words: a face, a still moment, weather. The window has to be open with the project in it; if it says so, ask the user.

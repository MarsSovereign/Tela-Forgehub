# Characters, places and objects

Anything that has to look the same in two shots becomes a character: `kind` empty for a person, `place`, or `prop`. This is the only thing that keeps a face. Words alone give a new face every time.

## Make one
1. `add_character` with `name` (in the user's language, as they wrote it) and `desc`: one English noun phrase with age, build, hair, clothes and one striking thing. No mood, no story, no style.
2. It needs a **picture**. Either the user has one (`import_files`, then `refs`), or `make_character` draws it from the description. This renders, so the user decides.
   - person: `views: ["four"]`, one picture with the head and three full figures. That one is enough; `sheet` and the others are for special cases.
   - place: `wide`; add `reverse` if shots look the other way.
   - prop: `angles`.
3. Look at the picture before you use it in shots. Wrong here is wrong everywhere.

More pictures make renders slower, not closer. One good picture is the norm.

## Use it
Write `@name` in the prompt. Description, picture and voice come along.
- Do not describe its looks again, and do not mix `@name` with "the man".
- The shot needs a Ref2VA model, see `recipes`. With an FL2VA model the pictures do nothing, and this is the usual reason for "the face changes all the time".
- With a picture of a place, do not lay the room out in words ("stove on the left"); it pins the camera. Say "a new camera position" and what is in the frame.

## Several people
- Make their descriptions clearly different: clothes, colour, hair, build.
- In each prompt say where each one stands and who does what. Two are safe, more get mixed up.

## Changing one
`update_character` changes every shot that names it. Those shots then have the state `cast`; `render_shots` without `shots` renders exactly the ones that no longer fit.

For another outfit in part of the film make a second character, "小林 雨衣", rather than changing the first.

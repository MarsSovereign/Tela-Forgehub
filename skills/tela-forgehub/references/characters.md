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

## A place that is used again and again
One picture of a place shows one side; what it does not show is made up anew in every shot. For the hero's home and the like offer `build_place`: a real 3D room from a description, the same from every camera. It needs Blender and some minutes, so say so and let the user decide.
- Describe size, age, what stands where, the time of day. Ask for what the story needs: a desk at the window, a door in sight.
- Look at the pictures it returns, then change it with `place` and `say`, one wish or several.
- `place` may also be a place that is only a picture so far: it gets its 3D form and keeps its name.
- In shots write `@name` as for any place. Its `id` and `sides` are in `get_project`; `settings: {"place_views": {"<character id>": ["corner 2"]}}` fixes the side a shot is seen from, and the framing follows that picture. Without it several sides go along and the model takes the fitting one.
- Never give several sides to a shot whose camera turns through the room: they melt into each other. That is a case for the stage, see `shots`.
- People walking in it and camera moves are staged, see `shots`.

A place seen once or twice needs none of this: one picture, or words.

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

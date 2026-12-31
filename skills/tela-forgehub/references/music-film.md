# A film to a song or a narration

`make_film` times the sound, writes the shots, draws the places and renders. Its shots lie on the timeline of their own route.

| `kind` | For |
|---|---|
| `lipsync` | A singer performs to the camera. Needs a character or picture of the singer |
| `mood` | Nobody sings; pictures follow words and feeling |
| `story` | A story with narration, music, or both |

## Get it right at the start
- The song or recording has to be in the project: `import_files`, or made with `make_song`.
- **Lyrics as text**, if the user has them, with [Verse] and [Chorus]. Listening is a guess.
- `idea`: what it is about and how it should feel, in the user's words.
- `cast`: ids of characters, places too.
- `settings` only if it should differ from the project.

## In steps
`steps`: `listen`, `direct`, `pictures`, `render`. Run `listen` and `direct` first: they cost little, and the shots can be read and changed. Show them to the user, then `pictures` and `render` with the same `film` id. If it broke off, call it again with the id; only what is missing is made.

For narration without a recording give `narration_text` and a `voice`.

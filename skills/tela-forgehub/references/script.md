# From a story to a film

## 1. Read it as a film
List who and what comes back, and where it plays. Those are the characters: people, but also the doorway that is seen three times. Then split:
- One main action per shot, 3 to 8 seconds. A minute of film is 10 to 15 shots.
- Follow the story; invent nothing, leave nothing out.
- Change the framing at every cut: wide to show the place, medium for what people do, close for what they feel.
- Give a feeling its own shot. Two people recognising each other: his face, her face, then both.
- `continues` only where the movement runs through, see `joining`.

If the user names a number of shots, make that many.

Show the split as a plan (see `planning`) before anything is made.

## 2. Set it up, once they agree
1. `add_character` for everybody and everything that comes back.
2. `add_shots` in one call: names in the user's language, prompts as in `shots`, `look` for what all of them share.
3. Settings: `like` a shot that is there, or a recipe the user agreed to with `set_scene_settings`. Without a model nothing can be rendered; say so rather than leave it for later.

Then tell the user in a few lines: the shots, one line each, and what comes next.

## 3. Render in the order that saves time
Each step is quicker than the next and shows mistakes earlier. Propose one, look at it, go on.
1. **Pictures of the characters** (`make_character`).
2. **Stills** (`draw_stills`): one picture of each opening. Framing is cheapest to change here.
3. **Voices** (`record_lines`), if there is dialogue. The lines drive the length of the shots and the lips.
4. **Drafts**, then `look` and `checking`.
5. Music (`score_film`), then `export_film`; subtitles are an option there.

When the user wants all of it at once: `render_shots` with `voices_first` and `music`.

## The next episode
Characters, places and look can be carried over: the project's menu, "Next episode…". Do not build them again by hand.

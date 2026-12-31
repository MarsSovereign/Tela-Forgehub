# Sound

The video model makes sound with every shot. The rest needs two programs the user installs: ACE Music for songs and film music, VoiceStudio for speech. If a tool says one is missing, see `manual/sound`.

- **Song**: `make_song`. `style` names genre, instruments, singer, tempo, feeling. Lyrics in sections with [Verse], [Chorus]; short lines that can be sung. About 2 minutes need 2 verses and 2 choruses.
- **Speech**: `make_speech` with a voice from `list_voices`. Write numbers and abbreviations as they are spoken.
- **Dialogue**: `make_dialogue`, a line each: `小林（小声）：姐，是我。`
- **Film music**: `score_film`, when the shots are there. It steps back under speech by itself.

## The same voice in every shot
The video model does not hold a voice reliably. So:
1. Each character gets a voice: `add_character` with `voice` and `line`, then `make_character` with `voice: true`.
2. Dialogue in the prompts as in `shots`.
3. `record_lines`; the user listens.
4. `render_shots`. The recording drives lips and length.

Or 3 and 4 in one with `voices_first`.

Cloning a real person's voice needs that person's permission; ask if it is not clear.

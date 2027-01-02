# Judging a render and putting it right

`look` with `count` 6 to 9 for a shot; `check_film` for the whole film (black, still, soft, cuts inside shots, jumping seams); `list_notes` for what the user marked. Stills do not show how something moves, so say when a judgement needs their eyes.

Check in this order, and stop at the first real fault:
1. Is it what was asked for? Who, where, what happens.
2. The person: the same as in the character's picture? Hands, number of people.
3. Did it cut by itself inside the shot?
4. Beginning and end: does it fit its neighbours?
5. Light and colour against the other shots.

## What to do about it

| What you see | Do this |
|---|---|
| Good idea, bad luck (a hand, a blink) | Render again; the seed changes by itself |
| Another face | Picture of the character there? Ref2VA model? `@name` in the prompt? |
| Cuts by itself | Shorter, one action, "one continuous take" |
| Too much happens, or it is rushed | Split into two shots |
| Something unwanted appears | Is it named in the prompt, even with "no"? Take it out |
| Nothing moves | Give a visible action and a camera movement |
| Opening jumps | First frame and prompt disagree about light or place |
| Dark and soft after many joined shots | Cut there, see `joining` |
| Small faces are mush | A closer shot, or "Repair a small face" in the menu of the picture |
| One part of a swapped or edited long clip is bad | "Make parts again..." in the menu of the version; the user ticks the part. Its neighbours hold it at both ends and stay |
| Only a moment is bad | "Redo a moment…" in the menu of the picture; the user picks the frames |

Change **one** thing at a time, and the prompt before the settings. After two failed tries say what you think the reason is and offer another way, such as a different framing.

When a note of the user is dealt with and looked at: `finish_note`.

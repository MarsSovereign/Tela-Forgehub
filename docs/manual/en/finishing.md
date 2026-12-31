# Finish and export

## Cutting
Select a shot and open the page “Edit” on the right: in and out points, speed, volume, fades, transitions, crop, flip and colour. **The clip itself never changes**, only the film.

- Drag clips on the timeline to reorder them; `S` splits at the playhead.
- Leave a shot out without deleting it: right-click, “Leave out of this line”.

## Finding problems
“Checks” on the timeline marks black frames, still pictures, sudden softness and jumps of colour at the seams. Ignore what is fine.

For what you find yourself, press `N` and write a note; you can draw a box around the place, and tick it off later.

## Sound
Below the picture there are rows for dialogue, music and effects. Drag sounds onto them.
- “Volume curve”: drag the points.
- “Step back while somebody speaks” lowers the music under speech.
- “Render → Music for the film…” writes a piece that follows the story. It needs [ACE Music](sound.md).

## Larger and smoother
On the page “Upscale / interpolate”, or by right-clicking a version.

| Method | Good for |
|---|---|
| RelayVSR ×2 / ×4 | The fastest; use it as a rule |
| SeedVR2 3B | Natural texture |
| SeedVR2 7B Sharp | The sharpest, and the slowest |
| RefVSR 2K | Up to 2K, guided by reference pictures |
| RIFE | 24 frames become 48 or 60, for smoother movement |

Choose the best version first and enlarge last, not every version.

## Export
“Export film” is at the right of the timeline.

![Export film](../../images/manual-export-en.webp)

- “Film”: one video file.
- “For an editor (Premiere, DaVinci Resolve)”: an `.xml` with a folder of clips, to go on there.

Useful settings:
- “Loudness”: choose -14 LUFS for the web.
- “Match colours at seams”: leave it on.
- “Subtitles”: in the picture or as an SRT file, in another language or in two. For songs, words can change colour as they are sung.
- “Another shape”: for an upright version you can crop, blur the background or leave bars.

## For publishing
“Render → For publishing…” writes title, description and tags, and makes a cover from a frame of the film with the title on it. Tick it when exporting and it is saved beside the film.

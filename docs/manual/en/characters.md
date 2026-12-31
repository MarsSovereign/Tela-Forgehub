# Keep the same person in every shot

With words alone everybody gets a new face in every shot. Make a **character**, and it is the same person each time. Places and objects work the same way.

## Make a character
1. On the left, open “Characters” and click `+`, or right-click a picture and choose “New character, place or object…”.
2. Say whether it is a person, a place or an object, and name it.
3. Add reference pictures and a description (looks, clothes). A frame grabbed from a clip will do; they are in the media folder “Generated → Stills”.
4. Save.

Without a picture:
- “Quick start with AI”: write a line such as "the old cobbler at the corner, says little, clever hands" and click “Make it all”. Good for minor parts.
- **Step by step**: write the description, draw “Four views”, “Face” or “Full body” one at a time, and keep what you like.

## Use it in a shot
1. Change the recipe to the Starter for **References**. Models for text and first frames ignore reference pictures.
2. Write `@name` in the prompt. Description, pictures and voice come along, and the line above the boxes says so.

`@Copper walks slowly through the snow and looks up at the lamp.`

## Which pictures
- Only pictures marked “Default” go into a render. **One good picture is enough**, such as four views or a turnaround. More make it slower, not always closer.
- Best are clear pictures from the front, in even light.

## Character sheets
“Character sheet” draws one person from several sides on one picture, which makes the best reference.

![Character sheet](../../images/sheet.webp)

1. Add a picture of the person, best the whole body from the front.
2. Choose the views; “Four views” is the usual set.
3. For other clothes, add a picture of them under “More references” and use it as “Whole outfit”.
4. Draw it, and add it to the character if you like it.

Drag the lines between the columns to change their widths, for instance for a larger face. For animals, robots and other shapes that are not human, keep the usual widths.

## The voice
- A recording works as a reference for the voice.
- “Design the voice” makes a new one from a description. This needs [VoiceStudio](sound.md).
- If the voice has to be identical in every shot, do not leave it to the model: use [voices first](whole-film.md#voices-first).

## Places and objects
- Places: draw the wide view first, then the “Reverse view” for the opposite direction.
- Objects: use “Angles”.
- With a picture of a place, do not write "stove on the left, wall behind": it pins the camera.

## When the look changes
After you change a character, its shots are marked “A character or place changed”. “Render → Render missing and outdated shots” only makes those again.

## In other projects
“Put on the shared shelf” in the character's window makes it available everywhere. For a sequel use “Next episode…”; characters, places and settings come along.

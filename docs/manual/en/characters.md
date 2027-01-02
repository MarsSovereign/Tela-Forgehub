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

![Character sheet](../../images/sheet-en.webp)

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

## How closely a place is made
Choose when you make a place; it can be changed at any time:

| | For | What you get |
|---|---|---|
| Simple | a place seen once or twice | a picture or two, or only words |
| Plain blocks | a place where people have to be staged | the pictures, and a plain layout for the [3D stage](stage.md) |
| Finely made | a place used again and again, such as the hero's home | a 3D place that is the same from every side |

The list of characters says how many shots use a place, and points out the ones worth making finely.

### Making one finely
1. Install [Blender](https://www.blender.org/download/) (free, 4.2 or newer). It is found by itself; if not, show the program where it is under “⚙ → Models and folders”.
2. [Connect an AI](ai.md), a stronger one that can see pictures.
3. Choose “Finely made” and write the description, such as "the study of an old writer living alone, 12 square metres, a little worn, a desk at the window, one wall full of books, evening". If there is a reference picture, the first one is followed.
4. Click “Let the AI build it”. The first time its furniture is downloaded; after that it usually takes a few minutes. You get pictures from every side and a plan from above.
5. To change something write it below: "a lighter bookcase, a larger window". Click the name of a picture to rename it.

If you have a 3D place already, click “Use my own model…” and choose a .blend, .glb, .gltf, .fbx or .obj file. A copy goes into the project and the file itself is left alone; lights and cameras of a .blend come along. Then look at the width, height and depth, and change “Scale” if they are wrong.

### Walking in to take pictures
Once the place is built, click “Walk in and take pictures” and carry the camera yourself.

- Drag the picture to look around, walk with W A S D, go down and up with Q and E, zoom with the wheel. Wide and upright pictures both work.
- Click “Take a picture” as often as you like and give each one a name. Blender takes the proper picture in the background, in some ten seconds.
- Look at what should change and write it: "put a figurine here, hang a picture frame on that wall". "Here" is where the cross in the middle points. This needs [an AI](ai.md).
- After a change the pictures you took are taken again from the same spots.
- In a model of your own you can walk and take pictures, but not change things with words.

### Turning them into real photographs
Pictures from 3D keep a little of the computer look. Tick some, choose a picture model and click “Make the chosen ones into photographs”.

- Tick the sides that have to match together, so that they are made in one go. Nine at most; about four are the sharpest.
- Under “What the real place looks like” you can write how worn it is, its light and its materials, or nothing.
- Things stay where the 3D place has them. Materials and details are filled in, so some small things look different from the 3D ones.
- Below each picture you can go back and forth between “Photo” and “Rendered”. Shots use the one that is chosen.
- After another change to the place, make the real photos again.

Furniture, materials and the view outside come from [Poly Haven](https://polyhaven.com) and are free to use.

### Choosing the side in a shot
When the prompt says `@place`, its sides are shown below.

- **Nothing chosen** (auto): several sides are given and H3 takes the one that fits.
- **One clicked**: the shot is seen from there, framed like the picture. What comes into view beside it is made up.
- **The camera has to turn to the other side of the room**: use “Stage it”. Giving more pictures makes them melt into each other.
- A shot that starts from a picture, or goes on from the one before, gets no pictures of the place. That is as it should be.

The first time a side is used, a large picture of it is taken before the render, which adds a little under a minute.

## When the look changes
After you change a character, its shots are marked “A character or place changed”. “Render → Render missing and outdated shots” only makes those again.

## In other projects
“Put on the shared shelf” in the character's window makes it available everywhere. For a sequel use “Next episode…”; characters, places and settings come along.

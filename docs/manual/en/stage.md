# 3D stage: block the scene first

Put things into a simple 3D scene, let people walk, set up cameras, and film a grey guide video. H3 follows it, so camera, movement and places stay as you set them.

> Needs v0.2.0-beta or newer. The stage is at an early point: please [tell us](https://github.com/MarsSovereign/Tela-Forgehub/issues) what goes wrong.

## The first time
1. Open “3D stage” and pick a place, such as “Street stall”.
2. Press Space to watch: somebody walks, and the small picture at the top right is what the camera sees.
3. Click Camera 1 and choose a move, such as “Arc right”.
4. Click the person and choose a character under “Played by”.
5. Click “Give to a new shot”. The guide video is filmed, the shot is made, and an explanation is written into the prompt.
6. Add the place, light, mood and sound after it, choose a recipe and make a draft.

To give the place a fixed look, make it a place among the characters first and come here with “Stage it” from a shot: its picture then goes along by itself.

## Say it, and it is staged
Below the picture is a line: “Say what happens and how it is filmed”. Write a sentence, click “Stage it”, and walking, acting and cameras are set in a few seconds. An [AI has to be connected](ai.md).

- "She walks from the door to the desk and sits down, the camera moves in slowly"
- "Two people sit face to face and talk, she drinks coffee, the camera arcs 60 degrees to the right"
- "Zhou hands Lan a letter, shot and reverse shot": two cameras. The button for all cameras at the lower right gives the first to the selected shot and makes new shots after it for the others. Where a camera does not see everybody, the prompt is replaced by one about who is in its picture; “Undo rewrite” brings the old one back.
- "She takes a book from the shelf, walks to the door and reads, the camera follows"
- "A car comes in from the left and stops behind her; low evening sun from behind on the right"

To change it **say so**: "a little slower, a lower camera". What you do not mention stays. People and cameras you dragged yourself stay as well, as long as you do not ask for something else of them.

When you come from a shot with “Stage it”, leave the line empty and click “Follow the prompt”: the shot's own words are staged.

Camera moves can be said as they are: push in, pull out, slide left or right, rise, sink, arc left or right by so many degrees, pan, follow, from behind round to the face, low camera, from above, close-up, medium, full, wide. Two can go together as well: "arc 90 degrees to the right while closing in".

The program works out where things are and the way round the furniture, so the AI need not be the strongest. Qwen qwen4-max did everything we tried; the open qwen4-35b-a3b did as well, though it sometimes thinks for long. Smaller ones are untried: if the staging is wrong, use a stronger one.

## Working in the picture

| What you want | How |
|---|---|
| Turn, shift, zoom | Drag empty ground, right-drag, wheel |
| Move things or people | Drag them |
| Turn a thing | Select it, then `Q` or `E` |
| Send somebody further | Select the person, double-click the ground |
| Change where they go | Drag the dots on the ground |
| Copy, delete | `Ctrl+D`, `Delete`, or right-click |
| Hold the camera yourself | Click “Camera” at the top, then turn and drag; `Esc` to leave |

Everything can be undone with `Ctrl+Z`.

## People
- Drag the dots on the timeline to change when they arrive. You are told when they move too fast.
- Click a person and choose what they do at each mark: talk, look around, reach out, pick up, hand over, pull open, read, work at a desk, phone, drink, bow and others, 20 in all. Tick "sitting" and they do it sitting down.
- Two people have different colours; that is how H3 tells them apart.

## Acting like somebody in a video
When the built-in acts are not enough, for a dance, a fight or one particular gesture, take it from a video:

1. Click the person, and in the act of a mark choose “＋ Take one from a video…”. The extraction page opens.
2. Put in the video and cut out the seconds you want. With several people in the picture, pick who is meant below.
3. Extract. Five seconds take about a minute; what comes out is a grey body.
4. Click “For somebody on the stage”. Back on the stage that person now moves like that; film it from anywhere.
5. Write below the act what it is, such as "dances hip hop": H3 follows better.

Every movement taken before is in the list of acts, for anybody on any stage of the project.

**Several people at once**: extract with “Everyone” (four at most) and click the button that gives all of them to the stage, below the result. Everybody plays their own part, and they stand to one another as in the video. Who is on the stage already plays first; missing ones are added.

- Gestures, turns, crouching, jumps and a few steps are followed; fingers and expressions are not.
- They face the current camera as they faced the one of the video. To turn them, change “Faces”.
- Somebody who walks off a little in the video does so here; the checks say how far. The next mark is walked to from where they stopped.
- When it is longer than the stage, the stage gets longer, and what comes after waits.
- With "sitting" ticked only the upper body is used, and the legs stay seated.
- How far they walk is exact when the camera of the video stands still. When it moves, that is worked out from the steps and can be a little off.
- Best is a video that shows the person from head to foot, without cuts. Legs that are not in the picture are guessed.
- When you stage in words you can call it by its name: "she does 'dance · Grey body', then waves".

## Things that move
Click something on the stage; under “Moves by itself” there are three ways, and all can be at once:

- **Goes somewhere**: a car that drives past, a cart. Double-click the ground for one more stop, drag the diamonds to change the way and the dots on the timeline to change the times. It turns with the bends. To come in from outside the picture, put it there first.
- **Up or down**: to a height above the ground.
- **Turns round**: a product on a turntable; 360 is once round.

The furniture of a finely made place cannot move; things you add from the left can.

## Things in the hand
At the end of the things on the left is “To hold”: cup, book, phone, letter, flowers, bottle, handbag, suitcase, umbrella and sword. Put one on the stage, click it, press “Put it in a hand” and say whose, which hand, and from when until when.

- It goes along with the hand, and the hand comes up by itself when nothing else is asked of it. Handbag and suitcase hang, the umbrella is held up.
- “Hand it to somebody else”: from that second on the other one has it. Let them stand close, and give the first one the act “Hands over”.
- When it is put down it lies on the table beside, or on the ground.
- In words as well: "Ann walks to the table, picks up the cup, walks over and hands it to Bob, who drinks".

## Light
With nothing selected there is “Light” on the right:

- **As the prompt says**: as before, the light is in your words.
- **Set it here**: drag the sun on the dial; round the middle is the direction, and nearer the middle is higher. Then hard or soft, warm or cool.

The guide video then shows light and shadows, and the shadows of the finished shot fall in the same places. The light does not turn with the camera, so the shots of one scene match.

Do not ask for other light in the prompt. For a night scene, say there that it is night.

In a finely made place the light belongs to the place: say what you want under “Edit the place”.

## Cameras
- “＋ Camera” puts one where you are looking from.
- One performance can have several cameras, and each can be given to a shot of its own.
- “How the model gets it” has two ways. **Grey picture** can go on from a shot and does not mix up several people; use it as a rule. **Depth** leaves the look freer, for one person in a shot on its own, and needs the ControlNet model from the model manager. A shot that goes on from another cannot use depth; the grey picture is used by itself then.
- “Keeps in view” lets the camera look at somebody all the time; “Follow” travels along with them.

## Filming a part, and going on
- A camera can film a part of the performance: drag the ends of its bar on the timeline, or fill in “Films” on the right. The thin line below it is when the camera moves.
- Select a shot that has a guide and click the button to go on from it: the same camera films on and makes a new shot that starts on the last frames of the one before. The stage has to be long enough; you are told when it is not.

## From a shot to the stage
When a prompt names a place such as `@study`, there is “Stage it” below the prompt. It opens the stage in that place, with the people of the prompt standing in it and the length and shape of the shot. Give it back with “Give to …” and you are in the shot again.

- For a place that is only a picture so far you first pick the layout that comes nearest.
- What the stage writes for H3 is folded up above the prompt as “Notes from the stage”. Open it to read or change it.
- Moving plain blocks counts for this one stage. To have it that way from now on, press “Save to the place”.
- You can also start on the stage: “New stage…” lists the places of the project first, then the plain layouts.

In a finely made place Blender films the walk in the background, usually in two or three minutes, and the shot gets it by itself. You can do other things meanwhile. If the program is closed before it is done, let the queue carry on next time: the shot still gets its film. How a place is made finely: see [how closely a place is made](characters.md#how-closely-a-place-is-made).

**How the guide video is used**: choose it in the settings of the camera, under “How the model gets it”. “Automatic” is right most of the time.

- **Automatic**: with [real photos](characters.md#turning-them-into-real-photographs) of the place the guide video only leads the first half of the steps, which settles camera and walking. The rest follows the photo, and that looks most like a filmed shot. The photo that shows most of what the camera sees is taken. Without real photos the 3D place leads all the way.
  Some 5 seconds a shot work best. At 10 seconds the picture drifts back to the look of the 3D place: split a long scene into shots that go on from each other.
- **Bare model**: without colours and textures; only for places and movement.
- **The 3D film all the way**: when the place looks real enough by itself and has to be kept as closely as possible.

A shot that goes on from the one before cannot let go of the guide half way. With real photos it gets the bare model instead.

## See it all before rendering
Once it is handed over, a shot that is not rendered yet shows its guide video: in the list, on the timeline and in the monitor. Click “Play film” over the timeline to see walking, cameras and pace of the whole scene at once. A shot that gets rendered takes its place by itself.

- One scene with several cameras: give each camera a shot of its own on the stage, and watch them one after the other.
- Dialogue and music on the timeline are heard as well.
- To show it to others, choose “Export film” and let guide videos or stills stand in for the shots not made yet. With “Write name and length of the shot on those” they know which shot they look at.

## Changing it afterwards
The top of the shot's settings says which stage it comes from; “Open” takes you back. Give it to the same shot again and the old guide video and explanation are replaced; your own words stay.

## What it does and does not decide
- It decides where things are, how people walk and how the camera moves.
- It does not decide faces, materials, light or expressions. Those come from pictures and words.
- With plain blocks, what no picture shows may still look different from another camera. Finely made places are much better, but words on book spines and things at the very edge still change.

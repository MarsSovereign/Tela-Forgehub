# Going on from a shot, or cutting

**Cut** (default): another framing, place or time. Films are made of cuts, and every cut starts fresh.

**Going on** (`continues: true`, or `join_shot`): the last 22 frames of the shot before are held and the camera keeps rolling. Only when the movement must not break. "Same scene" is no reason; a new angle is a cut.

## Writing a shot that goes on
- It starts in **exactly** the last picture of the shot before: same framing, place, people and pose. Nothing new in view at its start.
- First sentence: that pose, held for a beat. Then one action.
- People, clothes, place and sound in the same words as before.
- The camera may move from there; it cannot start somewhere else. Getting from the street to the third floor is not one shot.

Order matters: the shot before must have a version first. `render_shots` takes care of the order. A new version of the first shot means that the ones after it no longer fit (state `chain`).

`frames`: leave it at 22. With 5 the model cannot see how somebody moves.

## Long chains
After five or six joined shots picture and faces drift: darker, softer, off-colour. Put in a cut to another angle every few shots. If the user wants one long take, say so beforehand and point to "Project → Joins and long videos", where shots can be held against the first one.

## Ending on something
A shot that has to end on a given picture should say how the last second gets there. A change of framing or a new object at that point makes the model cut.

"""Turns a few words into a plan for the 3D stage: who does what where, and what the cameras do.

The model never gives coordinates. It names things, sides and framings; where that is, the way round the furniture and where a camera has room is worked out
by app/src/create/direct.ts. That way a small model can do it as well."""
from __future__ import annotations

import json
from typing import Any

from fastapi import HTTPException

from .split import chat, first_object

ACTS = ("stand", "sit", "talk", "look", "reach", "take", "give", "open", "read", "type", "point", "wave", "phone", "drink", "eat", "carry", "crouch", "bow", "cheer", "cover")
SYSTEM = f"""You direct a short performance for one shot of a film on a 3D stage: who walks where and does what, and what the camera does. You get a list of what stands there, who is there, and what the user wants. Answer with one JSON object and nothing else. You never give coordinates; a program finds the spots, the way round the furniture, and a place for the camera.

{{"seconds": 6,
 "people": [{{"who": "name as given", "start": PLACE, "has": "what is in the hand from the start, if anything", "steps": [STEP, ...]}}],
 "cameras": [CAMERA],
 "put": [{{"kind": "chair", "name": "what it is, in English", "near": PLACE}}],
 "things": [THING], "light": LIGHT}}

PLACE is {{"at": "name of a thing or a person", "side": "front | back | left | right | behind"}}. "front" is where its front looks: in front of a sofa is where the feet are, in front of a person is where they look. Leave "side" out when any free spot beside it will do. For a part of the place itself: {{"at": "place", "side": "middle | left | right | back | front | back left | ..."}}, as the viewer sees it: left is left in the plan, front is towards the viewer. To come in by a door: {{"at": "the door"}}. "on" a chair, a sofa or a bed is said by the step "sit".

STEP, one after the other:
 {{"do": "walk", "to": PLACE, "pace": "slow | normal | fast | run", "with": "carry | phone | talk"}}   "with" only when the hands do something on the way
 {{"do": "sit", "on": "name of a seat"}}   walks there by itself and sits down; as the first step they sit there from the start. Every act after it is done sitting, until "stand" or a walk: both get up
 {{"do": one of {' | '.join(a for a in ACTS if a != 'sit')}, "to": "whom or what they turn to: a person, a thing, or camera", "for": seconds}}
"stand" is also for waiting and for turning to somebody. To hear or notice something is "look" with "to". "take" picks up what "to" names, from the list or from "put", and then they have it in the hand, also while they walk; "give" hands it over to the person "to" names; {{"do": "put", "to": PLACE}} puts it down. Whoever drinks, reads, phones or carries something in particular takes it first, unless "has" says so; for both it must be in the list or in "put". "give" without anything in the hand only holds out both hands; "open" a door or a cupboard, "type" has the hands on a desk or a keyboard.
People without a step stay where they are. Steps of different people run at the same time from second 0; let somebody wait with "stand" and "for" so that things happen in the right order. Walking is about 1.2 metres in a second, sitting down takes 1 second. Add it up, and give "seconds" the length the performance needs, usually 4 to 10; keep the given length when it fits.

CAMERA is
 {{"shot": "close | medium | full | wide", "on": "name of a person or thing, or all", "from": "front | front left | front right | left | right | back | back left | back right", "height": "low | eye | high | top",
  "move": {{"do": "still | in | out | left | right | up | down | orbit | orbit left | orbit right | pan left | pan right | follow", "degrees": 75, "metres": 1, "to": "close | medium | full | wide", "when": "all | start | end"}}, "watch": true}}
"close" is a face, "medium" from the waist up, "full" the whole figure, "wide" the figure small in the place. "from" is the side of the person that is seen first: "front" shows the face, "left" their left side, "back left" over their left shoulder. For "all" and for things it is the side of the place, "front" being where the viewer stands.
"in" and "out" take "to" (the framing at the end) or "metres". "orbit" takes "degrees": from behind round to the front is 180, to the side 90. "orbit right" moves the camera to its right; write only "orbit" when the user does not care which way round. "pan" turns it on the spot. "follow" goes along with the person at the same distance; then "from" is where the camera is while they walk. "watch" keeps a walking person in the middle without moving the camera along.
THING is a thing from the list (or from "put") that moves by itself, never somebody's hand: {{"what": "its name", "do": "move | rise | sink | turn", "to": PLACE, "start": PLACE, "metres": 1, "degrees": 360, "from": 0, "until": 3}}. "move" goes to PLACE, and "start" sets it somewhere else before; {{"side": "outside left | outside right"}} is out of the picture, for a car that drives past. "rise" and "sink" take "metres", "turn" takes "degrees" (positive is to its left). Seconds from the beginning. Only when something is meant to move; else leave "things" out.
LIGHT only when the user says something about the light: {{"from": "left | right | back | front | back left | back right | front left | front right", "height": "low | middle | high", "tone": "warm | neutral | cool", "soft": false}}, as it falls into the first camera's picture; "back" is against the camera.

One camera, unless the user wants several or shot and reverse shot. One move for each camera; when two happen at once (round her while closing in) "move" is a list of two: [{{"do": "orbit right", "degrees": 90}}, {{"do": "in", "to": "close"}}].
"text" of a camera: only when somebody the shot's text names is not in this camera's picture, as with shot and reverse shot. It then takes the place of that text for this camera, so write for a video model what its picture shows, in English, two to four sentences: the person in it by name with @ as in the text, what they do, the look on their face, where they look (out of the frame, never "at Ann"), then the style, light, place (@name) and sound of the shot's text, and its spoken lines word for word if they are said by this person. Do not name or mention the one who is not in the picture.

- Do what is asked, and nothing that changes the story. What is not said you choose so that it looks natural and the action can be seen: somebody who sits down at a desk is seen from the front or the side, not from behind.
- Use only names from the lists. "put" is for a thing the action needs and that is not there; its "kind" is one of KINDS. Mostly it is empty: leave it out.
- Somebody who arrives starts at a door or at the edge of the place, {{"at": "place", "side": "front left"}}, never behind a counter or furniture they have no business with.
- Leave "start" out for somebody who stays where they are now.
- "who" may also be a new, plain name, in the language of the user, for somebody they want and who is not in the list. At most 6 people.
- When you get the plan as it is now, change only what the user asks for and give the whole plan back, the rest word for word."""


TAKEN = """Besides the acts above there are performances taken from real videos: {names}.
STEP for one of them: {{"do": "taken", "clip": "its name as given", "to": "whom or what they turn to"}}. It runs as long as the video did. Use one only when the user names it or asks for just what its name says."""


def write_plan(wish: str, scene: str, *, people: list[str], kinds: list[str], seconds: float = 5, prompt: str = "", now: dict[str, Any] | None = None, moves: list[str] | None = None) -> dict[str, Any]:
    """scene: what stands there, one thing a line. prompt: the shot's own words, for when nothing else is wanted. now: the plan that is being changed. moves: what the performances out of videos are called."""
    if not wish.strip() and not prompt.strip():
        raise HTTPException(400, "stage_say")
    user = "\n\n".join(x for x in (
        f"What stands there:\n{scene.strip() or 'nothing: open ground'}", f"Who is there: {', '.join(people) or 'nobody yet'}", f"Length of the shot: {seconds:g} seconds",
        TAKEN.format(names="; ".join(json.dumps(x, ensure_ascii=False) for x in moves[:40])) if moves else "",
        f"The shot's text, to know what it is about:\n{prompt.strip()[:3000]}" if prompt.strip() else "",
        f"The plan as it is now:\n{json.dumps(now, ensure_ascii=False)}" if now else "",
        f"The user wants: {wish.strip()}" if wish.strip() else "Stage what the shot's text says.") if x)
    for _ in range(2):
        d = first_object(chat(SYSTEM.replace("KINDS", ", ".join(kinds)), user, scene="stage", max_tokens=6000, temperature=.3))
        if d.get("people") or d.get("cameras") or d.get("things") or d.get("light"):
            return {k: d[k] for k in ("seconds", "people", "cameras", "put", "things", "light") if k in d}
    raise HTTPException(502, "stage_no_plan")

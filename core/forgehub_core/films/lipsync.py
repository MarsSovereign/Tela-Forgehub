"""Prompts for a singer performing to the camera. Ported from the author's ComfyUI nodes (mv_text.py).

Lyrics, times and lip rules are written by code, so the model that directs can never change a line or a time.
"""
from __future__ import annotations

import re

LAYOUTS = ("auto", "one", "sections", "outfits")
MAX_PLACES = 4
ASK = """You are the director of an original music video. Plan the visuals for the song below.

Song idea: {idea}
Singer: {looks}
Song sections in order: {sections}
Layout rule: {layout}

Lyrics:
{lyrics}

Answer with JSON only, no other text, in exactly this shape:
{{"style": "one English sentence true of every shot: film look, texture, colour palette; no places, things or time of day, nothing that changes during the song",
  "scenes": [{{"id": "A", "name": "2 to 6 characters or words in the language of the lyrics", "place": "English description of the place with NO people: location, ground, background, props, light, time of day, 30-50 words"}}],
  "outfits": [{{"id": "1", "change": "English description of the clothes, e.g. 'a white silk slip dress with thin straps'"}}],
  "sections": {{"<section name>": {{"scene": "A", "outfit": "1", "mood": "a few English words"}}}},
  "broll": {{"A": "English description of an empty shot of scene A with no people and slow camera movement, 20-30 words"}}}}
Use every section name exactly as listed. Scene ids are A, B, C, D; at most {most} scenes. {outfits}"""
RULES = {
    "auto": "decide yourself: a short or calm song can stay in one scene; a longer song usually moves to a new scene for the chorus and the bridge.",
    "one": "use exactly one scene, A, for every section.",
    "sections": "give the verses, the choruses and the bridge different scenes; repeated sections reuse their scene.",
    "outfits": "give the verses, the choruses and the bridge different scenes, and give each scene its own outfit.",
}
# Upper-body actions only (hands never go below the waist, so nothing pulls the camera back), rotated so neighbours differ.
GESTURES = [
    "rests one hand lightly over {his} heart", "slowly raises one open hand toward the camera, then lets it drift back down",
    "tucks a strand of hair behind {his} ear", "sways {his} shoulders gently from side to side with the beat",
    "turns {his} head slightly to one side, then back to the lens", "holds both hands loosely together in front of {his} chest",
    "brushes {his} fingertips slowly along {his} collarbone", "lifts {his} chin a little and lets {his} shoulders relax",
    "presses both palms together under {his} chin for a moment, then lowers them",
    "reaches one hand out to the side at shoulder height as if feeling the breeze",
]
# One camera move per run of joined shots: a move that changes at every seam makes the cut stutter. No push-ins, they add up.
CAMERAS = [
    "the camera stays still at eye level", "the camera drifts very slowly to the left", "the camera drifts very slowly to the right",
    "the camera moves with a soft, gentle handheld sway", "the camera arcs very slowly around {him}, staying at eye level",
]
EMPTY_CAMERAS = ["The camera glides slowly sideways.", "The camera pushes in slowly.", "The camera tilts slowly down from the sky.", "The camera stays still while the light moves."]
LANGUAGES = {"zh": "Chinese", "en": "English", "ja": "Japanese", "ko": "Korean", "yue": "Cantonese", "fr": "French", "de": "German", "es": "Spanish", "it": "Italian",
             "pt": "Portuguese", "ru": "Russian", "ar": "Arabic", "hi": "Hindi", "th": "Thai", "vi": "Vietnamese", "id": "Indonesian", "tr": "Turkish"}


def question(idea: str, looks: str, lyrics: str, sections: list[str], layout: str) -> str:
    return ASK.format(idea=idea.strip() or "an original song", looks=looks or "the singer", sections=", ".join(sections), layout=RULES[layout], lyrics=lyrics.strip()[:4000],
                      most=1 if layout == "one" else MAX_PLACES, outfits="Give each scene its own outfit." if layout == "outfits" else 'Use only outfit "1" with change "" (the singer keeps the outfit from the picture).')


def direction(raw: dict, sections: list[str], layout: str) -> dict:
    """What the model answered, with the gaps filled and the layout kept: {style, places, outfits, sections}."""
    given = [s for s in raw.get("scenes") or [] if isinstance(s, dict) and str(s.get("place") or "").strip()][:1 if layout == "one" else MAX_PLACES]
    if not given:
        return {}
    ids = "ABCD"
    broll = raw.get("broll") if isinstance(raw.get("broll"), dict) else {}
    places, new = [], {}
    for i, s in enumerate(given):
        new[str(s.get("id"))] = ids[i]
        empty = str(broll.get(str(s.get("id"))) or "").strip() or "The empty place with gentle movement in the light."
        places.append({"id": ids[i], "name": str(s.get("name") or "").strip()[:20] or ids[i], "text": str(s["place"]).strip(), "empty": empty, "picture": ""})
    outfits = {"1": ""}
    if layout == "outfits":
        outfits = {str(i + 1): str(o.get("change") or "").strip() for i, o in enumerate(x for x in raw.get("outfits") or [] if isinstance(x, dict))} or outfits
    asked = raw.get("sections") if isinstance(raw.get("sections"), dict) else {}
    plan = {}
    for n, name in enumerate(sections):
        x = next((v for k, v in asked.items() if k.lower() == name.lower() and isinstance(v, dict)), {})
        place = new.get(str(x.get("scene"))) or places[0 if layout == "one" else min(n, len(places) - 1)]["id"]
        outfit = str(x.get("outfit") or "1")
        plan[name] = {"place": place, "outfit": outfit if outfit in outfits else list(outfits)[min(ids.index(place), len(outfits) - 1)], "mood": str(x.get("mood") or "").strip() or "tender"}
    return {"style": str(raw.get("style") or "").strip() or "a realistic music-video look with soft natural light", "places": places, "outfits": outfits, "sections": plan}


def assign(segments: list[dict], d: dict, idle: str) -> list[dict]:
    """Every segment gets its place, outfit and kind (sing | idle | empty); a new run starts whenever one of them changes."""
    out, run, last = [], -1, None
    for s in segments:
        x = d["sections"].get(s["section"]) or next(iter(d["sections"].values()))
        kind = "sing" if s["lines"] else "empty" if idle == "empty" else "idle"
        now = (x["place"], "" if kind == "empty" else x["outfit"], kind == "empty")
        joined = now == last
        run, last = run + (not joined), now
        out.append({**s, "place": x["place"], "outfit": d["outfits"].get(x["outfit"], ""), "mood": x["mood"], "kind": kind, "run": run, "joined": joined})
    return out


def pronouns(looks: str) -> tuple[str, str, str]:
    male = re.match(r"\s*(a|an|the)?\s*([\w-]+\s+){0,3}(man|boy|male)\b", looks or "", re.I) or re.search(r"男", looks or "")
    return ("he", "his", "him") if male else ("she", "her", "her")


def stamp(t: float) -> str:
    return f"00:{max(t, 0):06.3f}"


def _language(text: str, spoken: str) -> str:
    from .timing import COMMON, language_of
    own, latin = language_of(text), spoken and spoken not in ("zh", "ja", "ko", "yue")
    if own == "zh" and spoken == "yue":
        own = "yue"
    elif text.isascii() or own in COMMON or not own:                  # one line is little to go by: the song as a whole says more
        own = spoken if latin else own or "en"
    return LANGUAGES.get(own, "English")


def singing(lines: list[dict], he: str, his: str, spoken: str) -> str:
    parts = []
    for n, x in enumerate(lines):
        text = x["text"].strip().rstrip(",;:，；：、")
        text += "" if text[-1:] in ".?!…。？！" else "."
        parts.append(f"At {stamp(x['start'])}, <Subject 1> (S1) {'again opens' if n else 'opens'} {his} mouth and sings with clear, full mouth shapes and natural lip movements matching every "
                     f"syllable, the lips pressing together on every m, b and p: <d>[{_language(text, spoken)}] {text}</d>")
        if n + 1 == len(lines):
            parts.append(f"At {stamp(x['end'] + 0.1)}, {he} closes {his} lips and stops singing completely, keeping {his} mouth closed without singing or saying anything else until the end of the shot.")
        elif lines[n + 1]["start"] - x["end"] > 0.6:
            parts.append(f"{he.capitalize()} closes {his} lips between the lines.")
    return " ".join(parts)


def blinking(seconds: float, busy: list[float], he: str, his: str) -> str:
    """About one blink every 3.5 s, off the line starts. None in the last 1.2 s: the next shot goes on from those frames, with open eyes."""
    times, t = [], 1.2
    while t < seconds - 1.2:
        t += 0.4 if any(abs(t - b) < 0.3 for b in busy) else 0
        times.append(round(t, 1))
        t += 3.5
    settle = f" In the last second of the shot {he} holds still with {his} eyes open on the lens and {his} head level, ready for the next shot."
    if not times:
        return f"{he.capitalize()} keeps {his} eyes open on the camera.{settle}"
    when = ", ".join(map(stamp, times[:-1])) + (" and " if len(times) > 1 else "") + stamp(times[-1])
    return (f"<Subject 1> blinks exactly {len(times)} time{'s' if len(times) > 1 else ''} in this shot, at about {when}; each blink closes both eyes together for about 0.2 seconds. "
            f"Apart from these blinks the eyes stay open; no other blinks and no winks.{settle}")


def prompt(card: dict, n: int, d: dict, looks: str, *, faces: int, picture: bool, spoken: str) -> str:
    """Shot n. References are numbered: the singer's pictures (`faces`: 0, 1 a face or whole picture, 2 face + character sheet), then the place."""
    he, his, him = pronouns(looks)
    place = next(p for p in d["places"] if p["id"] == card["place"])
    seconds, at = card["frames"] / 24, f"<Picture {(0 if card['kind'] == 'empty' else faces) + 1}>"
    where = f"the place in {at}: {place['text']}" if picture else place["text"]
    look = f"The target video uses this look: {d['style']}"
    if card["kind"] == "empty":
        return "\n".join([
            "subject_definitions:", f"<Subject 1> is {where}", "", "summary:",
            f"[reference generation] A {seconds:.1f}-second empty shot of <Subject 1> for a music video, with no people.", "", "retention_analysis:",
            "<Subject 1> (appears in [Shot 1]): fully_preserved - the place, its objects and its light.", "", "detailed_description:", look,
            f"[Shot 1] {place['empty']} {EMPTY_CAMERAS[n % len(EMPTY_CAMERAS)]} No person appears at any time; the place stays empty from the first frame to the last.", "",
            "overall_soundscape:", "Quiet ambience of the place; no voices.", "", "non_diegetic_music:", "The song continues as the music track."])
    camera = CAMERAS[card["run"] % len(CAMERAS)].format(him=him)
    act = [GESTURES[(3 * n + k) % len(GESTURES)].format(his=his) for k in (0, 5)]
    acting = (f"{he.capitalize()} starts from the pose of the end of the previous shot and {camera} exactly as before, with the same speed and direction, without any jump. "
              if card["joined"] else f"Throughout the shot {camera}. ")
    acting += f"{he.capitalize()} stands facing the camera with a {card['mood']} expression, {his} eyes open and looking into the lens or just past it. At {stamp(seconds * .15)}, {he} {act[0]}."
    if seconds >= 5:
        acting += f" At {stamp(seconds * .6)}, {he} {act[1]}."
    who = looks or "the singer"
    wear = f", wearing {card['outfit']}" if card["outfit"] else ""
    if faces >= 2:
        subject = f"<Subject 1> is {who}: {his} face, eyes and hair come from the face close-up <Picture 1>; {his} upper-body outfit comes from the character sheet <Picture 2>{wear}."
        kept = "face and hair from <Picture 1>, the upper-body outfit from <Picture 2>, shown once from the waist up, without the panels, labels or other views of <Picture 2>."
    elif faces:
        subject = f"<Subject 1> is {who} in <Picture 1>{wear}."
        kept = "face, hair and outfit from <Picture 1>, shown once from the waist up, without any panels, labels or other views of the picture." if not wear else "face and hair from <Picture 1>, shown once from the waist up."
    else:
        subject, kept = f"<Subject 1> is {who}{wear}.", "the same person in every frame."
    identity = f"Identity lock: {his} face stays exactly the face of <Picture 1> in every frame, with the same eye shape and eye colour, nose, lips and jawline, and no freckles or marks added. " if faces else ""
    body = [f"{look} The singer stays in sharp focus.",
            f"[Shot 1] Framing lock: from the first frame to the last the camera frames <Subject 1> from the waist up in a medium close-up, {his} face large, sharp and well lit in the upper third of the frame; "
            f"{his} legs and feet are never in the shot and the camera never pulls back to a full-body or wide shot. {identity}{acting}"]
    sings = card["kind"] == "sing"
    body.append(singing(card["lines"], he, his, spoken) if sings else f"<Subject 1> keeps {his} lips gently closed the whole time and does not sing or speak at all; {he} only moves to the music.")
    body.append(blinking(seconds, [x["start"] for x in card["lines"]], he, his))
    return "\n".join([
        "subject_definitions:", subject, f"<Subject 2> is {where}", "", "summary:",
        f"[reference generation] A {seconds:.1f}-second waist-up medium close-up music-video shot of <Subject 1> {'singing' if sings else 'moving to the music'} inside <Subject 2>.", "",
        "retention_analysis:", f"<Subject 1> (appears in [Shot 1]): fully_preserved - {kept}", "<Subject 2> (appears in [Shot 1]): fully_preserved - the place and its light; no people from it are added.", "",
        "detailed_description:", " ".join(body), "", "overall_soundscape:", "The singing voice of <Subject 1> and the song; no other voices.", "",
        "non_diegetic_music:", "The song's accompaniment plays throughout."])


def karaoke(lines: list[dict], width: int, height: int, font: str = "Microsoft YaHei") -> str:
    """ASS subtitles: a line fades in a little early and every word fills as it is sung."""
    def ts(t: float) -> str:
        cs = int(round(max(t, 0) * 100))
        return f"{cs // 360000}:{cs // 6000 % 60:02}:{cs // 100 % 60:02}.{cs % 100:02}"
    size = max(12, round(min(width, height * 1.4) * 0.044))
    head = ("[Script Info]\nScriptType: v4.00+\nWrapStyle: 0\nScaledBorderAndShadow: yes\n" f"PlayResX: {width}\nPlayResY: {height}\n\n[V4+ Styles]\n"
            "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, "
            "Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
            f"Style: Lyric,{font},{size},&H0070D2FF,&H30FFFFFF,&H50101820,&H78000000,0,0,0,0,100,100,1,0,1,{max(1, round(size * .06))},{max(1, round(size * .05))},2,{round(width * .08)},{round(width * .08)},"
            f"{round(height * .085)},1\n\n[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n")
    rows = []
    for n, x in enumerate(lines):
        words = x["words"]
        start = x["start"] - max(min(0.4, x["start"] - (lines[n - 1]["end"] if n else 0) - 0.05), 0)
        end = x["end"] + 0.5 if n + 1 == len(lines) else max(x["end"], min(x["end"] + 0.5, lines[n + 1]["start"] - 0.05))
        parts = [f"{{\\fad(180,220)}}{{\\k{round((x['start'] - start) * 100)}}}"]
        for i, w in enumerate(words):
            a, b = 0 if i == 0 else w["from"], words[i + 1]["from"] if i + 1 < len(words) else len(x["text"])
            until = words[i + 1]["start"] if i + 1 < len(words) else x["end"]
            parts.append(f"{{\\kf{max(1, round((until - w['start']) * 100))}}}{x['text'][a:b]}")
        rows.append(f"Dialogue: 0,{ts(start)},{ts(end)},Lyric,,0,0,0,,{''.join(parts)}")
    return head + "\n".join(rows) + "\n"

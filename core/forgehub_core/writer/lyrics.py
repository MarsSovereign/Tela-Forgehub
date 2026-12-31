"""Lyrics and a style description for a song, from an idea or from a draft."""
from __future__ import annotations

from typing import Any

from fastapi import HTTPException

from .split import chat, first_object

SYSTEM = """You write songs for a music model. Answer with one JSON object and nothing else:
{"title": "...", "style": "...", "lyrics": "..."}

- "style": English, 25 to 60 words of plain description: genre, tempo (BPM), key instruments, mood, and the voice (gender, timbre, manner of singing). No artist names.
- "lyrics": in the language of the idea unless it asks for another one. Section tags in English on their own lines: [Intro], [Verse 1], [Pre-Chorus], [Chorus], [Bridge], [Outro]. Write short, singable lines of similar length, with rhyme where the language likes it, a chorus that returns with the same words, and concrete pictures instead of slogans.
- Match the length: about one sung line per 4 seconds, and leave room for the instrumental parts.
- When a draft is given, keep its meaning and its good lines and improve the rest. When the idea says instrumental, "lyrics" is "[Instrumental]".
- "title" is in the language of the lyrics.
"""
FIXED = """Write a song for a music model. Answer with one JSON object and nothing else: {"title": "...", "style": "...", "lyrics": "..."}
- "style": how the music sounds, in English, without artist names.
- "lyrics": with section tags on their own lines, such as [Verse 1] and [Chorus]; "[Instrumental]" for a piece without singing."""


def write_song(idea: str, lyrics: str = "", seconds: float = 0) -> dict[str, Any]:
    if not idea.strip() and not lyrics.strip():
        raise HTTPException(400, "先写一句想要什么样的歌")
    user = "\n\n".join(x for x in (f"Idea: {idea.strip()}" if idea.strip() else "", f"Draft lyrics:\n{lyrics.strip()}" if lyrics.strip() else "",
                                   f"Length: {seconds:g} seconds" if seconds > 0 else "") if x)
    d = first_object(chat(SYSTEM, user, scene="lyrics", fixed=FIXED, max_tokens=4000, temperature=0.8))
    if not str(d.get("lyrics") or "").strip():
        raise HTTPException(502, "大模型没有给出歌词，再点一次")
    return {k: str(d.get(k) or "").strip() for k in ("title", "style", "lyrics")}


SCORE = """You are a film composer briefing a music model. You get the shots of a short film with their times. Answer with one JSON object and nothing else:
{"title": "...", "style": "..."}

- "style": English, 40 to 90 words of plain description of ONE instrumental piece for the whole film: genre, tempo (BPM), key instruments, mood, and how it develops from beginning to end so that it follows the story (where it is sparse, where it opens up, how it closes). No vocals, no artist names, no shot numbers, no sound effects.
- When people speak in the film the music leaves room for them: light texture, no lead instrument in the range of the voice.
- When a wish is given, it comes first.
- "title": two to six words in the language of the wish, or of the shot names.
"""
SCORE_FIXED = """Describe one instrumental piece for this film for a music model. Answer with one JSON object and nothing else: {"title": "...", "style": "..."}
- "style": how the music sounds and develops, in English, without artist names; no vocals."""


def write_score(shots: list[dict], wish: str = "") -> dict[str, str]:
    """shots: [{name, start, end, text}]"""
    listing = "\n".join(f"{x['start']:.1f}-{x['end']:.1f} s  {x['name']}: {' '.join(str(x['text']).split())[:400]}" for x in shots)
    d = first_object(chat(SCORE, f"{f'Wish: {wish.strip()}' if wish.strip() else 'No special wish.'}\n\nThe film:\n{listing}", scene="lyrics", fixed=SCORE_FIXED, max_tokens=2000, temperature=0.7))
    if not str(d.get("style") or "").strip():
        raise HTTPException(502, "大模型没有给出配乐描述，再点一次")
    return {k: str(d.get(k) or "").strip() for k in ("title", "style")}


PUBLISH = """You prepare a finished short film for publishing on video platforms. You get its shots in order. Answer with one JSON object and nothing else:
{"titles": ["...", "...", "..."], "text": "...", "tags": ["..."], "cover": "..."}

- "titles": three different ones, each strong enough to be clicked and true to the film: one about the feeling, one about the event, one that opens a question. No more than 25 Chinese characters or 60 letters each.
- "text": the description, two to four sentences. It makes people want to watch and does not give away the ending.
- "tags": five to ten, without #.
- "cover": the prompt for a picture that works as the cover, in English, 40 to 90 words: ONE strong moment with the main character large in the frame, a clear feeling, simple background, space for a title, in the look of the film. No text in the picture. Names written as @name stay exactly as they are.
- Titles, text and tags are in the language asked for; without one, in the language people speak in the film, or else that of the shot names.
- When a wish is given, it comes first.
"""
PUBLISH_FIXED = """Write what is needed to publish this film. Answer with one JSON object and nothing else: {"titles": ["...", "...", "..."], "text": "...", "tags": ["..."], "cover": "..."}
- "cover": an English prompt for the cover picture, without text in it; names written as @name stay as they are."""


def write_publish(shots: list[dict], look: str = "", wish: str = "", language: str = "", heard: str = "") -> dict[str, Any]:
    """shots: [{name, text}]; heard: the song or the narrator over them."""
    listing = "\n".join(f"{i}. {x['name']}: {' '.join(str(x['text']).split())[:500]}" for i, x in enumerate(shots, 1))
    head = [f"Wish: {wish.strip()}" if wish.strip() else "", f"Language: {language}" if language else "", f"The look: {look.strip()}" if look.strip() else ""]
    d = first_object(chat(PUBLISH, "\n".join(x for x in head if x) + f"\n\n{heard + chr(10) + chr(10) if heard else ''}The film:\n{listing}", scene="publish", fixed=PUBLISH_FIXED, max_tokens=3000, temperature=0.8))
    many = lambda v: [str(x).strip().lstrip("#") for x in (v if isinstance(v, list) else str(v or "").replace("，", ",").split(",")) if str(x).strip()]      # noqa: E731
    out = {"titles": many(d.get("titles")), "text": str(d.get("text") or "").strip(), "tags": many(d.get("tags")), "cover": str(d.get("cover") or "").strip()}
    if not out["titles"]:
        raise HTTPException(502, "大模型没有给出标题，再点一次")
    return out


def publish_text(p: dict) -> str:
    """What goes next to an exported film."""
    return "\n\n".join(x for x in ("\n".join(p.get("titles") or []), str(p.get("text") or ""), " ".join(f"#{x}" for x in p.get("tags") or [])) if x) + "\n"

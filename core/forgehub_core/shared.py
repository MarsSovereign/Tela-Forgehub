"""What the shots of a project have in common. The project has it once (`defaults`); a scene may have its own instead, group by group.

params     model, size, sampling ...: used by every shot whose `_shared` is on
ref_items, audio_file      material that goes into each of those shots
style, wish, avoid         told to whoever writes the prompts. Never put into a finished prompt: that has a structure of its own
route      how shots go on from one another, for new routes; join: frames a new shot takes over"""
from __future__ import annotations

from .engines import windows as W

GROUPS = {"params": {}, "ref_items": [], "audio_file": "", "style": "", "wish": "", "avoid": ""}

# The looks of ComfyUI H3 Editor: (id, Chinese name, English name, what it says to the writer)
LOOKS = (
    ("cinematic", "电影感实拍", "Cinematic", "Live-action, cinematic. Natural skin texture, motivated lighting, restrained color grading and believable camera movement."),
    ("documentary", "纪录片", "Documentary", "Observational documentary. Available light, natural colors, candid performances, subtle handheld camera and realistic textures."),
    ("anime", "日系动画", "Anime", "Hand-drawn anime. Clean expressive linework, cel shading, richly painted backgrounds and fluid character animation."),
    ("watercolor", "水彩", "Watercolor", "Animated watercolor illustration. Translucent pigment, soft paper texture, gentle edges and a restrained pastel palette."),
    ("clay", "黏土定格", "Clay animation", "Handcrafted clay animation. Tactile sculpted characters, miniature sets, soft studio lighting and small handmade imperfections."),
    ("noir", "黑色电影", "Film noir", "Black-and-white film noir. Deep shadows, hard directional lighting, rich tonal contrast and subtle film grain."),
    ("product", "产品广告", "Product studio", "Premium product photography in motion. Clean studio lighting, precise material detail, controlled reflections and an uncluttered composition."),
    ("retro", "复古胶片", "Vintage film", "Live-action on vintage 35 mm film. Warm muted colors, soft highlight rolloff, fine organic grain and gently imperfect optics."),
)


def looks() -> list[dict]:
    return [{"id": f"builtin_{i}", "title": zh, "title_en": en, "text": text, "kind": "look", "builtin": True} for i, zh, en, text in LOOKS]


def of(data: dict, scene: dict | None) -> dict:
    """The settings a scene's shots share."""
    d, s = data.get("defaults") or {}, (scene or {}).get("settings") or {}
    out = {k: s.get(k) or d.get(k) or empty for k, empty in GROUPS.items()}
    if s.get("refs_own"):                                   # its prompts number their own material, or it wants none
        out["ref_items"], out["audio_file"] = s.get("ref_items") or [], s.get("audio_file") or ""
    return out


def scene_of(data: dict, sid: str) -> dict | None:
    return next((x for x in data["scenes"] if x["id"] == sid), None)


def brief(data: dict, scene: dict | None) -> str:
    """The same for every request to a writing model; in the interface it is `briefOf` (story.ts)."""
    s = of(data, scene)
    rows = [f"{name}: {s[k].strip()}" for k, name in (("style", "Visual style"), ("wish", "Also wanted"), ("avoid", "To be avoided")) if s[k].strip()]
    return "\n".join(["Requirements of the whole project, they hold for every shot. Work them in where they belong in the structure of the prompt and in fitting words; do not copy them as a block and do not put them in front. "
                      "What is to be avoided is not named in the prompt: describe what is there instead.", *rows]) if rows else ""


def upgrade(data: dict) -> dict:
    """Until version 1 the scene's text was put before each shot's when it was rendered. It is written into those shots now, so that they
    say what they always said and their versions stay up to date; as the project's style it only speaks to the writer from here on."""
    if int(data.get("version") or 1) >= 2:
        return data
    films = {f.get("scene") for f in data.get("films") or []}
    shots = [*data["shots"].values(), *(data.get("trashed_shots") or [])]
    for sc in data["scenes"]:
        s = sc.setdefault("settings", {})
        text, neg = str(s.pop("prompt", "") or "").strip(), str(s.pop("prompt_neg", "") or "").strip()

        def full(p: dict) -> str:
            own = str(p.get("prompt") or "")
            with_text = lambda x: "\n".join(y.strip() for y in (text, x) if y.strip())      # noqa: E731
            return own if not text or not p.get("_shared") else W.each(W.filled(own), with_text) if W.on(p) else with_text(own)
        for shot in (x for x in shots if x["scene"] == sc["id"]):
            own = shot["params"]
            for r in data["routes"]:
                q = (r["overrides"].get(shot["id"]) or {}).get("params")
                if q:
                    p = {**own, **q}
                    if "prompt" in q or bool(p.get("_shared")) != bool(own.get("_shared")):
                        q["prompt"] = full(p)
                    if neg and p.get("_shared") and ("prompt_neg" in q or not own.get("_shared")) and not str(p.get("prompt_neg") or "").strip():
                        q["prompt_neg"] = neg
            if own.get("_shared"):
                if str(own.get("prompt") or "").strip() or shot["takes"]:
                    own["prompt"] = full(own)
                if neg and not str(own.get("prompt_neg") or "").strip():
                    own["prompt_neg"] = neg
        s |= {k: v for k, v in (("style", text), ("avoid", neg)) if v}
        if sc["id"] in films:
            s["refs_own"] = True
    if len(data["scenes"]) == 1 and not films:              # one scene: its settings are the project's
        data["defaults"] = {**(data.get("defaults") or {}), **data["scenes"][0]["settings"]}
        data["scenes"][0]["settings"] = {}
    data["version"] = 2
    return data

"""Reads the generation settings out of a ComfyUI workflow, UI or API format (the WebUI's parse-comfy, extended).

Takes over what the first sampling pass uses. Nothing is swapped for something else: a model, LoRA or sampler this
computer or tela does not have is reported and that field stays as it was.
"""
from __future__ import annotations

import json
from typing import Any

SAMPLERS = {"lcm", "euler", "piflow", "euler_ancestral", "res_2s", "res_multistep", "dpmpp_2m", "dpmpp_2m_sde", "er_sde", "dpmpp_3m_sde", "unipc"}
SCHEDULERS = {"beta": "beta_comfy"} | {k: k for k in ("simple", "beta57", "normal", "karras", "exponential", "sgm_uniform", "linear_quadratic", "kl_optimal")}
WIDGETS = {
    "ManualSigmas": ["sigmas"], "KSamplerSelect": ["sampler_name"], "UNETLoader": ["unet_name"], "CLIPLoader": ["clip_name"],
    "LoraLoaderModelOnly": ["lora_name", "strength_model"], "LoraLoader": ["lora_name", "strength_model"],
    "ResolutionSelector": ["aspect_ratio", "megapixels"], "PrimitiveFloat": ["value"], "PrimitiveInt": ["value"], "RandomNoise": ["noise_seed"],
    "PrimitiveStringMultiline": ["value"], "CLIPTextEncode": ["text"], "ModelSamplingAuraFlow": ["shift"], "ModelSamplingSD3": ["shift"],
    "CFGGuider": ["cfg"], "BasicScheduler": ["scheduler", "steps", "denoise"], "MiniMaxH3ReferenceToVideo": ["prompt", "width", "height", "length", "ref_image_size"],
}


class NotAWorkflow(ValueError):
    pass


def _from_ui(doc: dict) -> dict[str, dict]:
    """UI format, subgraphs included. Muted (2) and bypassed (4) nodes do not take part."""
    out: dict[str, dict] = {}
    parts = [("", doc)] + [(f"{s.get('id', i)}:", s) for i, s in enumerate((doc.get("definitions") or {}).get("subgraphs") or [])]
    for prefix, g in parts:
        links = {}
        for l in g.get("links") or []:
            if isinstance(l, dict):
                links[l.get("id")] = l.get("origin_id")
            elif isinstance(l, list) and len(l) > 1:
                links[l[0]] = l[1]
        for n in g.get("nodes") or []:
            if not isinstance(n, dict) or n.get("mode") in (2, 4):
                continue
            kind, vals = str(n.get("type") or ""), n.get("widgets_values")
            inp: dict[str, Any] = {}
            if isinstance(vals, dict):
                inp.update(vals)
            elif isinstance(vals, list):
                inp.update(zip(WIDGETS.get(kind, []), vals))
                names = [x["widget"]["name"] for x in n.get("inputs") or [] if isinstance(x.get("widget"), dict) and "name" in x["widget"]]
                if kind not in WIDGETS and len(names) == len(vals):
                    inp.update(zip(names, vals))
                elif kind == "BlockSparseAttention" and len(vals) >= 6:
                    inp.update(selection=vals[0], tau=vals[1], start_percent=vals[2], min_tokens=vals[5])
                elif kind == "MiniMaxH3SigmaShift" and len(vals) >= 2:
                    inp.update(video_shift=vals[0], audio_shift=vals[1])
            for x in n.get("inputs") or []:                          # a wire wins over the value typed underneath
                src = links.get(x.get("link"))
                if src is not None and f"{prefix}{src}" != f"{prefix}-10":
                    inp[x.get("name")] = [f"{prefix}{src}", 0, inp.get(x.get("name"))]
            out[f"{prefix}{n.get('id')}"] = {"class_type": kind, "inputs": inp, "title": str(n.get("title") or "")}
    return out


def _num(v: Any) -> float | None:
    try:
        return float(v) if not isinstance(v, bool) else None
    except (TypeError, ValueError):
        return None


def parse_workflow(raw: str, models: dict[str, list[dict]]) -> dict:
    """{fields, prompt, name, found: [[field, text]], notes: [{code, ...}]}"""
    try:
        doc = json.loads(raw)
    except ValueError as e:
        raise NotAWorkflow(str(e)) from None
    if not isinstance(doc, dict):
        raise NotAWorkflow("not a workflow")
    if isinstance(doc.get("prompt"), dict) and "nodes" not in doc:   # an API request with its envelope
        doc = doc["prompt"]
    nodes = _from_ui(doc) if isinstance(doc.get("nodes"), list) else {
        str(k): {"class_type": str(n["class_type"]), "inputs": n.get("inputs") or {}, "title": str((n.get("_meta") or {}).get("title") or "")}
        for k, n in doc.items() if isinstance(n, dict) and n.get("class_type")}
    if not nodes:
        raise NotAWorkflow("no nodes")

    def val(v: Any, depth: int = 0) -> Any:
        if isinstance(v, list) and v and depth < 8:
            src = nodes.get(str(v[0]))
            if src:
                for k in ("value", "values.a", "seed", "noise_seed"):
                    if k in src["inputs"]:
                        return val(src["inputs"][k], depth + 1)
            return None if src else (v[2] if len(v) > 2 else None)
        return v

    def of(*kinds: str) -> list[dict]:
        return [n for n in nodes.values() if n["class_type"] in kinds]

    fields: dict[str, Any] = {}
    notes: list[dict] = []
    found: list[list[str]] = []

    def put(text: Any = None, **kw: Any) -> None:
        fields.update(kw)
        k = next(iter(kw))
        found.append([k, str(kw[k] if text is None else text)])

    def installed(kind: str, name: str) -> str:
        n = name.replace("\\", "/").strip()
        rows = [m["name"] for m in models.get(kind, [])]
        base = n.split("/")[-1].lower()
        return next((r for r in rows if r.replace("\\", "/").lower() == n.lower()), "") or next((r for r in rows if r.replace("\\", "/").split("/")[-1].lower() == base), "")

    # --- schedule: the pass that starts from noise; later passes (upscale, refine) start lower
    curves = []
    for n in of("ManualSigmas"):
        nums = [_num(x) for x in str(val(n["inputs"].get("sigmas")) or "").replace(";", ",").split(",") if x.strip()]
        if len(nums) >= 2 and None not in nums and all(a > b for a, b in zip(nums, nums[1:])):
            curves.append(nums)
    curves.sort(key=lambda c: (-c[0], -len(c)))
    plain = []
    for n in of("BasicScheduler"):
        steps, den = _num(val(n["inputs"].get("steps"))), _num(val(n["inputs"].get("denoise")))
        if steps:
            plain.append((1.0 if den is None else den, int(steps), str(val(n["inputs"].get("scheduler")) or "simple")))
    plain.sort(key=lambda x: (-x[0], -x[1]))
    if curves and curves[0][0] >= 0.9:
        put(", ".join(f"{x:g}" for x in curves[0]), knots=",".join(f"{x:g}" for x in curves[0]), scheduler_preset="custom", steps=len(curves[0]) - 1)
        rest = len(curves) - 1
    elif plain and plain[0][0] >= 0.9:
        _, steps, sched = plain[0]
        put(steps=steps)
        if sched in SCHEDULERS:
            put(scheduler_preset=SCHEDULERS[sched])
        else:
            notes.append({"code": "scheduler", "name": sched})
        rest = len(curves) + len(plain) - 1
    else:
        rest = len(curves) + len(plain)
    if rest > 0:
        notes.append({"code": "passes", "n": rest})

    names = list(dict.fromkeys(str(val(n["inputs"].get("sampler_name")) or "") for n in of("KSamplerSelect")))
    names = [n for n in names if n]
    if names:
        (put(sampler=names[0]) if names[0] in SAMPLERS else notes.append({"code": "sampler", "name": names[0]}))
    cfgs = [c for n in of("CFGGuider") if (c := _num(val(n["inputs"].get("cfg")))) is not None]
    if cfgs or of("BasicGuider"):
        put(cfg=round(cfgs[0], 2) if cfgs else 1.0)
    for n in of("MiniMaxH3SigmaShift"):
        i = n["inputs"]
        v = _num(val(i.get("video_shift", i.get("shift"))))
        a = _num(val(i.get("audio_shift")))
        if v:
            put(shift=f"{v:g}/{(3 if a is None else a):g}")
            break
    else:
        for n in of("ModelSamplingAuraFlow", "ModelSamplingSD3"):
            if v := _num(val(n["inputs"].get("shift"))):
                put(shift=f"{v:g}/3")
                break

    spark = of("BlockSparseAttention")
    if spark:
        i = spark[0]["inputs"]
        put("on", spark_mode="on")
        mode = str(val(i.get("selection")) or "")
        tau = _num(val(i.get("selection.tau", i.get("tau"))))
        if tau is not None and (not mode or "sol" in mode):         # other selections put another number in this place
            put(spark_tau=tau)
        if (w := _num(val(i.get("start_percent")))) is not None:
            put(spark_warmup=w)
        if (m := _num(val(i.get("min_tokens")))) is not None:
            put(spark_min_rows=int(m))

    # --- models
    for kind, field, cls, key in (("checkpoint", "checkpoint", "UNETLoader", "unet_name"), ("text_encoder", "text_encoder", "CLIPLoader", "clip_name")):
        wanted = [str(x) for n in of(cls) if (x := val(n["inputs"].get(key)))]
        hit = next((h for w in wanted if (h := installed(kind, w))), "")
        if hit:
            put(**{field: hit})
        elif wanted:
            notes.append({"code": "noModel", "name": wanted[0].replace("\\", "/").split("/")[-1]})
    loras = []
    for n in of("LoraLoaderModelOnly", "LoraLoader"):
        name, st = str(val(n["inputs"].get("lora_name")) or ""), _num(val(n["inputs"].get("strength_model")))
        st = 1.0 if st is None else round(st, 3)
        if not name or st == 0:
            continue
        hit = installed("lora", name)
        if hit:
            loras.append({"file": hit, "strength": st, "mode": "auto", "enabled": True})
        else:
            notes.append({"code": "noLora", "name": name.replace("\\", "/").split("/")[-1]})
    if loras:
        put(" + ".join(f"{x['file'].split('/')[-1]} ({x['strength']:g})" for x in loras), lora=loras[0]["file"], lora_strength=loras[0]["strength"], lora_mode="auto",
            lora_enabled=True, lora2="", extra_loras=loras[1:])

    # --- picture and length
    h3 = of("MiniMaxH3ReferenceToVideo", "MiniMaxH3ImageToVideo", "EmptyMiniMaxH3LatentVideo")
    sel = of("ResolutionSelector")
    w = h = None
    if h3:
        w, h = _num(val(h3[0]["inputs"].get("width"))), _num(val(h3[0]["inputs"].get("height")))
    if sel and not (w and h):
        asp = str(val(sel[0]["inputs"].get("aspect_ratio")) or "").split(" ")[0]
        mp = _num(val(sel[0]["inputs"].get("megapixels")))
        if ":" in asp and mp:
            known = asp in ("9:16", "16:9", "3:4", "4:3", "1:1", "21:9")
            if known:
                put(f"{asp} · {mp:g} MP", aspect=asp, mp=f"{mp:g}", size="")
            else:
                a, b = (float(x) for x in asp.split(":"))
                hh = (mp * 1e6 * b / a) ** 0.5
                size = f"{max(32, round(hh * a / b / 32) * 32)}x{max(32, round(hh / 32) * 32)}"
                put(size, size=size, aspect="custom")
    elif w and h:
        put(f"{int(w)}x{int(h)}", size=f"{int(w)}x{int(h)}", aspect="custom")
    sec = None
    for n in of("PrimitiveFloat", "PrimitiveInt"):
        t = n["title"].lower()
        if any(x in t for x in ("时长", "秒", "sec", "duration")) and (v := _num(val(n["inputs"].get("value")))) and v <= 300:
            sec = v
            break
    if sec is None and h3 and (n_frames := _num(val(h3[0]["inputs"].get("length")))) and n_frames >= 22:
        sec = round(n_frames / 24, 2)
    if sec:
        put(seconds=sec)

    for n in of("RandomNoise"):
        s = _num(val(n["inputs"].get("noise_seed")))
        if s and 0 < s < 2**63:
            put(seed=int(s))
            break
    prompt = ""
    for n in [*h3, *of("PrimitiveStringMultiline", "CLIPTextEncode")]:
        t = str(val(n["inputs"].get("prompt", n["inputs"].get("value", n["inputs"].get("text")))) or "").strip()
        if len(t) > 10:
            prompt = t
            break
    if not fields and not prompt:
        raise NotAWorkflow("nothing to take over")
    return {"fields": fields, "prompt": prompt, "found": found, "notes": notes}

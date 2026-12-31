"""Picture parameters -> tela command, for H3-Image and Ideogram 4.6 (ported from our Tela WebUI).

The engine is the one of the chosen checkpoint. As with shots, nothing left on "auto" is passed on, and nothing is chosen
for the user; only outpaint is a fixed recipe, because its LoRA knows a single prompt.
"""
from __future__ import annotations

import re
import secrets
from functools import partial
from pathlib import Path
from typing import Any, Callable

from PIL import Image

from . import image_ops as ops
from ..models import checkpoint_role
from .compile_video import Ctx, _dial_spec, _latent_spec, _mask_spec, _refmod_spec, _upscaler_spec, budget_arg, extra_loras, facefix_size, format_refs, latent_split_sizes, lora_specs, \
    model_flags, parse_custom_size, parse_ref, preview_arg, split_args, split_steps, splits, upscale_run, valid_knots, with_split
from .params import ImageParams

IMAGE_SIZE_MAP: dict[str, dict[str, str]] = {
    "1mp": {"9:16": "768x1344", "3:4": "896x1184", "4:3": "1184x896", "16:9": "1344x768", "21:9": "1536x672", "1:1": "1024x1024"},
    "2mp": {"9:16": "1056x1920", "3:4": "1248x1664", "4:3": "1664x1248", "16:9": "1920x1056", "21:9": "2208x928", "1:1": "1440x1440"},
    "4mp": {"9:16": "1536x2720", "3:4": "1728x2304", "4:3": "2304x1728", "16:9": "2560x1440", "21:9": "3040x1312", "1:1": "2048x2048"},
    "6mp": {"9:16": "1856x3296", "3:4": "2144x2848", "4:3": "2848x2144", "16:9": "3296x1856", "21:9": "3744x1600", "1:1": "2464x2464"},
    "8mp": {"9:16": "2144x3808", "3:4": "2432x3264", "4:3": "3264x2432", "16:9": "3840x2176", "21:9": "4320x1856", "1:1": "2816x2816"},
    "16mp": {"9:16": "3072x5440", "3:4": "3456x4608", "4:3": "4608x3456", "16:9": "5120x2880", "21:9": "6112x2624", "1:1": "4096x4096"},
}


def image_size(aspect: str, megapixels: str, size: str = "") -> str:
    a, m = (aspect or "").strip(), (megapixels or "").strip().lower()
    if a.lower() == "custom":
        return parse_custom_size(size, 256, 6144) or IMAGE_SIZE_MAP["4mp"]["9:16"]
    return IMAGE_SIZE_MAP.get(m, IMAGE_SIZE_MAP["4mp"]).get(a) or parse_custom_size(size, 256, 6144) or IMAGE_SIZE_MAP["4mp"]["9:16"]


def sized_as(w: int, h: int, tier: str, most: int = 6144) -> str:
    """The shape of a picture at another number of pixels, on the grid of 32."""
    a, b = map(int, IMAGE_SIZE_MAP.get(tier, IMAGE_SIZE_MAP["4mp"])["1:1"].split("x"))
    k = min((a * b / (w * h)) ** 0.5, most / max(w, h))
    return "x".join(str(max(256, min(most, round(x * k / 32) * 32))) for x in (w, h))


def picture_of(p: ImageParams) -> str:
    """The picture whose shape "source" means."""
    refs = [x for x in p.ref_images if x.strip()]
    return p.canvas_path if tool_of(p) == "inpaint" else parse_ref(refs[0])["path"] if refs else ""


def asked_size(p: ImageParams, dims: tuple[int, int] | None, ideogram: bool) -> str:
    """The size the form asks for. "": the model goes by the picture itself, or there is none to go by. dims: of that picture."""
    if (p.aspect or "").strip().lower() != "source":
        return image_size(p.aspect, p.megapixels, p.size)
    tier = (p.source_mp or "source").strip().lower()
    if not dims or tier == "source":
        return "" if ideogram or not dims else parse_custom_size("x".join(map(str, dims)), 256, 6144)      # H3 needs a size
    return sized_as(*dims, tier, 4096 if ideogram else 6144)


def ideogram_size(size: str) -> str:
    snap = lambda v: max(256, min(4096, round(v / 32) * 32))      # noqa: E731
    w, h = (snap(int(x)) for x in size.split("x"))
    return f"{w}x{h}"


def is_ideogram(checkpoint: str, ctx: Ctx | None = None) -> bool:
    name = (ctx.resolve("checkpoint", checkpoint) if ctx else "") or checkpoint
    return "ideogram" in re.split(r"[\\/]", name or "")[-1].lower()


def is_image_model(checkpoint: str, ctx: Ctx) -> bool:
    f = Path(ctx.resolve("checkpoint", checkpoint) or checkpoint)
    return f.is_file() and checkpoint_role(f) == "image"


def missing_image_inputs(p: ImageParams) -> list[str]:
    out = []
    ideogram = is_ideogram(p.checkpoint)
    if (p.checkpoint or "").strip().lower() in ("", "auto") or (tool_of(p) in ("outpaint", "box") and not ideogram):
        out.append("checkpoint")
    if tool_of(p) != "outpaint" and not p.prompt.strip() and not (tool_of(p) == "layout" and ops.layout_prompt(p.layout_boxes)):
        out.append("prompt")
    if not ideogram and float(p.cfg or 1) > 1 and not p.prompt_neg.strip():
        out.append("prompt_neg")
    if not ideogram and splits(p) and split_steps(p) is None:
        out.append("steps")
    if tool_of(p) == "inpaint":
        if not p.canvas_path.strip():
            out.append("canvas_path")
        if p.facefix and not p.mask_path.strip():
            out.append("mask_path")
    if tool_of(p) == "outpaint" and not (p.outpaint or {}).get("src"):
        out.append("outpaint")
    if tool_of(p) == "box" and not ((b := p.box_edit or {}).get("src") and b.get("mask" if by_outline(b) else "box")):
        out.append("box_edit")
    return out


def tool_of(p: ImageParams) -> str:
    """standard | inpaint | outpaint | box | layout"""
    sub = (p.image_submode or "standard").strip().lower()
    return sub if sub in ("inpaint", "outpaint", "box", "layout") else "inpaint" if p.canvas_path.strip() else "standard"


def by_outline(spec: dict | None) -> bool:
    """An edit of one part goes by a painted or clicked outline instead of a box."""
    return (spec or {}).get("way") == "outline"


def _loras(p: ImageParams, ctx: Ctx) -> list[str]:
    first = "" if p.lora_enabled is False or p.lora in ("", "none", "auto") else p.lora
    rows = [{"file": first, "strength": p.lora_strength, "mode": p.lora_mode, "when": p.lora_when, "blocks": p.lora_blocks}] if first else []
    return [spec for x in [*rows, *extra_loras(p, first)] for spec in lora_specs((ctx.resolve("lora", x["file"]) or x["file"]).replace("\\", "/"), x["strength"], x["mode"], "", x.get("when"), x.get("blocks"), ctx.tela_version, 33 if is_ideogram(p.checkpoint, ctx) else 49)]


REF_AREA = 20480 * 32 * 32                                   # what all references of an Ideogram picture may have together


def fit_refs(refs: list[str], stem: str, whole: bool = False) -> tuple[list[str], list[str]]:
    """(references, new files). Several people in one place are more than Ideogram reads, and tela takes no sizes there:
    the large ones are made smaller until they fit. whole: the first one is being edited and stays as it is."""
    paths = [parse_ref(r)["path"] for r in refs]
    try:
        area = [min(4 << 20, w * h) for w, h in map(ops.size_of, paths)]
    except OSError:
        return refs, []
    if sum(area) <= REF_AREA:
        return refs, []
    free = sorted(range(int(whole), len(refs)), key=area.__getitem__)
    left, cap = REF_AREA * .98 - (area[0] if whole else 0), 0.0
    for n, i in enumerate(free):                             # small ones keep their size and leave more to the others
        cap = left / (len(free) - n)
        if area[i] > cap:
            break
        left -= area[i]
    out, made = list(refs), []
    for i in free:
        if area[i] > cap > 0:
            made.append(f"{stem}_ref{i}.png")
            with Image.open(paths[i]) as im:
                k = (cap / (im.width * im.height)) ** .5
                im.convert("RGB").resize((int(im.width * k), int(im.height * k)), Image.Resampling.LANCZOS).save(made[-1], compress_level=1)
            out[i] = made[-1] + refs[i][len(paths[i]):]
    return out, made


def sized(ref: str, out: str) -> str:
    """tela before 0.6.1 measures a reference of no stated size once for each pass and stops when a picture gets a second one: say the size."""
    r = parse_ref(ref)
    if r["prompt_only"] or r["size"] not in ("", "match"):
        return ref
    w, h = map(int, out.split("x")) if out else (0, 0)
    return f"{r['path']}:{w * h / 1048576:.3f}mp" if r["size"] and w else f"{r['path']}:1024"


def compile_image(p: ImageParams, ctx: Ctx, out: str, *, refs: list[str], size: str, prompt_file: str, neg_file: str = "") -> list[str]:
    """`size` "" = as the canvas or the first reference."""
    ideogram = is_ideogram(p.checkpoint, ctx)
    inpaint = tool_of(p) == "inpaint"
    p = with_split(p)
    size, large = latent_split_sizes(p, size) if size and not ideogram else (size, "")
    cmd = [ctx.tela_exe, "render"]
    if ctx.gpu_device > 0 or ctx.gpu_count > 1:
        cmd += ["--device", str(max(0, ctx.gpu_device))]
    cmd += ["--checkpoint", ctx.resolve("checkpoint", p.checkpoint) or p.checkpoint]
    if ideogram:                                             # no CFG, no negative prompt, its own sampler and text encoder
        if p.steps > 0:
            cmd += ["--steps", str(p.steps)]
        if p.dit_quant in ("int8", "bf16"):                  # the two it can be read in
            cmd += ["--quant", f"dit={p.dit_quant}"]
        te = p.text_encoder_8b.strip()
        if te and te != "auto":
            cmd += ["--text-encoder", ctx.resolve("text_encoder", te) or te]
        for spec in _loras(p, ctx):
            cmd += ["--lora", spec]
        if ctx.vram_budget_gb > 0:
            cmd += ["--vram-budget", budget_arg(ctx.vram_budget_gb)]
        cmd += ctx.ram_flags
        if (limit := int(p.gpu_limit or ctx.gpu_limit or 0)) >= 10:
            cmd += ["--gpu-limit", f"{min(100, limit)}%"]
    else:
        vae = (p.image_vae or "auto").strip()
        if vae.lower() != "auto":
            cmd += ["--image-vae", vae if vae.lower() == "off" else ctx.resolve("vae", vae) or vae]
        cmd += [*model_flags(p, ctx, knots=valid_knots(p.knots), still=True), "--frames", "1", "--audio", "none"]
        if p.prompt_neg.strip():
            cmd += ["--prompt-neg", f"@{neg_file}" if neg_file else p.prompt_neg]
        for rm in p.refmods or []:
            if spec := _refmod_spec(rm, ctx):
                cmd += ["--refmod", spec]
    if size:
        cmd += ["--size", size]
    cmd += ["--seed", str(p.seed)]
    if inpaint:
        mask = _mask_spec(p)
        cmd += ["--canvas", p.canvas_path.strip(), *(["--mask", mask] if mask else []), "--denoise", f"{float(p.denoise):g}"]
        if (dd := (p.diff_diffusion or "auto").strip().lower()) in ("on", "off"):
            cmd += ["--diff-diffusion", dd]
        if p.facefix:
            cmd += ["--facefix", *facefix_size(p)]
    if not ideogram:                                         # H3-Image has a size of its own for them; other checkpoints take "as the output", far too much for a large picture
        cap = "" if is_image_model(p.checkpoint, ctx) else "0.92mp" if len(refs) <= 2 else "0.5mp"
        refs = [r["path"] + (f":{x}" if (x := r["size"] or cap) else "") + (":prompt" if r["prompt_only"] else "") for r in map(parse_ref, refs)]
    second = "" if ideogram else _latent_spec(p, ctx, large)
    for r in format_refs([sized(x, large or size) for x in refs] if second else refs, ctx):
        cmd += ["--ref", r]
    snap = (p.snapback or "auto").strip().lower()
    if ideogram and refs and snap in ("on", "off"):
        cmd += ["--snapback", snap]
    if second:
        cmd += ["--latent-upscaler", second]
    if (up := _upscaler_spec(p, ctx)) and not second and not (ideogram and tool_of(p) in PUT_BACK):
        cmd += ["--upscaler", up]
    if not ideogram:
        if (p.spectral or "off").strip().lower() in ("on", "speed"):
            cmd += ["--spectral", p.spectral.strip().lower()]
        for d in p.dials or []:
            if spec := _dial_spec(d, ctx):
                cmd += ["--dial", spec]
        for flag, v in (("--guidance", p.guidance), ("--slg", p.slg)):
            if (v or "").strip().lower() not in ("", "off", "none", "linear"):
                cmd += [flag, v.strip()]
        if (p.refiner_residency or "auto").strip().lower() == "host":
            cmd += ["--refiner-residency", "host"]
    if (p.metadata_mode or "embed").strip().lower() in ("sidecar", "none"):
        cmd += ["--metadata", p.metadata_mode.strip().lower()]
    cmd += split_args(p.extra_args)
    if "--preview" not in cmd:
        cmd += ["--preview", preview_arg("on" if ideogram else ctx.preview, ctx.preview_fps)]
    return [*cmd, "--prompt", f"@{prompt_file}", "-o", out]


FILES = ("canvas_path", "mask_path")
PUT_BACK = ("outpaint", "box")                               # put back into the picture they came from: enlarged after that, not before


def plan_image(raw: dict[str, Any], *, absolute: Callable[[str], str], ctx: Ctx, tmp_dir: Path, out: str, not_ready: Callable[[list[str]], Exception],
               cast: Callable[[ImageParams], ImageParams] = lambda p: p) -> dict[str, Any]:
    """Job fields for one picture. `cast` puts the characters named in the prompt in place."""
    p = ImageParams(**raw)
    full = lambda x: absolute(parse_ref(x)["path"]) + x.strip()[len(parse_ref(x)["path"]):]      # noqa: E731
    upd: dict[str, Any] = {k: full(v) for k in FILES if (v := getattr(p, k))}
    upd["ref_images"] = [full(x) for x in [*p.ref_images, *([p.ref_image] if p.ref_image and not p.ref_images else [])] if x.strip()][:9]
    upd["ref_image"] = ""
    for k in ("outpaint", "box_edit"):
        if (spec := getattr(p, k)) and spec.get("src"):
            upd[k] = {**spec, **{f: absolute(spec[f]) for f in ("src", "mask") if spec.get(f)}}
    if p.seed < 1:
        upd["seed"] = 1 + secrets.randbelow(2**31 - 1)
    p = asked = p.model_copy(update=upd)
    p = cast(p)
    if p.ref_images and not asked.ref_images and (p.snapback or "auto").lower() == "auto":
        p = p.model_copy(update={"snapback": "off"})      # characters to go by, no picture that is edited: the size is the one asked for
    if missing := missing_image_inputs(p):
        raise not_ready(missing)

    tool, ideogram = tool_of(p), is_ideogram(p.checkpoint, ctx)
    tmp_dir.mkdir(parents=True, exist_ok=True)
    stem = str(tmp_dir / f"img_{secrets.token_hex(5)}")
    temp, post = [f"{stem}.txt"], []
    refs, prompt = [x for x in p.ref_images if x.strip()][:9], p.prompt.strip()
    source = picture_of(p)
    size = asked_size(p, ops.size_of(source) if source and (p.aspect or "").strip().lower() == "source" else None, ideogram)
    if ideogram:
        size = ideogram_size(size) if size else ""
        # an edit keeps the exact size of its first picture, which snapping back pixel by pixel needs
        if tool == "inpaint" or (refs and (p.snapback or "auto").lower() != "off"):
            size = ""
    if tool == "outpaint":
        if not ctx.resolve("lora", ops.OUTPAINT_LORA):
            raise ops.ImageOpError(f"outpaint_lora:{ops.OUTPAINT_LORA}")
        o = ops.outpaint_prepare(p.outpaint, stem)
        refs, size, prompt = [o["canvas"]], o["size"], f"{ops.OUTPAINT_PROMPT} {prompt}".strip()
        rows = [x for x in p.extra_loras if str(x.get("file", "")).split("/")[-1] != ops.OUTPAINT_LORA]
        p = p.model_copy(update={"snapback": "off", "extra_loras": [*rows, {"file": ops.OUTPAINT_LORA, "strength": float(0.5 if p.outpaint.get("strength") is None else p.outpaint["strength"])}]})
        temp += [o["canvas"], o["keep"]]
        post.append(partial(ops.outpaint_stitch, out, o["canvas"], o["keep"]))
        source = ""
    elif tool == "box":
        b = (ops.outline_prepare if by_outline(p.box_edit) else ops.box_prepare)(p.box_edit, stem)
        refs = [b["piece"], *[r for r in refs if parse_ref(r)["path"] != b["src"]]][:9]
        size = b["size"] if (p.snapback or "auto").lower() == "off" else ""
        temp += [b["piece"], *([b["mask"]] if by_outline(p.box_edit) else [])]
        post.append(partial(ops.outline_stitch if by_outline(p.box_edit) else ops.box_stitch, out, b))
        source = b["src"]
    elif tool == "layout":
        prompt = ops.with_layout(prompt, p.layout_boxes)
    if ideogram and refs:
        refs, small = fit_refs(refs, stem, whole=(p.snapback or "auto").lower() != "off")
        temp += small
    if (p.color_match or "off").lower() in ("reinhard", "mean") and source:
        post.append(partial(ops.color_match, out, source))
    if ideogram and tool in PUT_BACK and (whole := _upscaler_spec(p, ctx)):
        large = f"{stem}_large.png"
        post += [[*upscale_run(p, ctx, out, whole), "--preview", "off", "-o", large], ["<replace>", large, out]]
        temp.append(large)
    Path(f"{stem}.txt").write_text(prompt, encoding="utf-8", newline="\n")
    neg = ""
    if p.prompt_neg.strip() and not ideogram:
        neg = f"{stem}_neg.txt"
        Path(neg).write_text(p.prompt_neg, encoding="utf-8", newline="\n")
        temp.append(neg)
    up = "" if ideogram or not _latent_spec(p, ctx, "") else _upscaler_spec(p, ctx)
    small = f"{stem}.png" if up else out                     # tela takes no pixel upscaler next to a second pass: it gets a run of its own
    cmd = compile_image(p, ctx, small, refs=refs, size=size, prompt_file=f"{stem}.txt", neg_file=neg)
    temp += [small] if up else []
    return {"command": cmd, "stage2": [*upscale_run(p, ctx, small, up), "--preview", "off", "-o", out] if up else [], "post": post, "temp_files": temp, "params": asked.model_dump()}

"""Generation parameters, field for field the same as Tela WebUI's requests.

Same names and defaults on purpose: WebUI recipes and render records load
unchanged, and the parity tests hand one parameter set to both compilers.
(The field list is the WebUI's public interface, rewritten here; no code
taken.) Our own additions are marked.
"""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class _Base(BaseModel):
    model_config = ConfigDict(extra="ignore")   # unknown keys from old records are dropped quietly


class PostUpscaler(_Base):
    upscaler: str = "off"
    upscaler_scale: float = 2.0
    upscaler_quant: str = "int8"
    upscaler_detail: float = 1.0
    upscaler_interval: int = 15
    upscaler_color_fix: str = "lab"
    upscaler_tile: int = 0


class LatentUpscaler(_Base):
    latent_upscaler: str = "off"            # off | <file> | lms_v01 | 3d_conv_v1 | same_size
    latent_upscaler_mode: str = "split"     # split | refine | upscale_only
    latent_upscaler_s1: int = 0
    latent_upscaler_s2: int = 0
    latent_upscaler_split_sigma: float | None = None
    latent_upscaler_denoise: float = 0.45
    latent_upscaler_scale: float = 2.0
    latent_upscaler_size: str = ""
    latent_upscaler_ratio: float = 0.5      # stage 1 = output size x ratio
    latent_upscaler_steps: int = 0
    latent_upscaler_sampler: str = ""
    latent_upscaler_checkpoint: str = ""    # refine, videos: another model for the second pass; "" the same
    latent_upscaler_loras: list[dict[str, Any]] | None = None      # its LoRAs; None: as the first pass


class ControlNet(_Base):
    controlnet: str = "off"
    control_media: str = ""
    controlnet_strength: float = 1.0
    controlnet_start: float = 0.0
    controlnet_end: float = 1.0


class Common(PostUpscaler):
    checkpoint: str = ""
    lora: str = "none"
    lora_strength: float = 1.0
    lora_mode: str = "auto"
    lora_when: list[dict[str, Any]] = Field(default_factory=list)      # the noise levels it works at: {lo, hi, strength}; none: all of them
    lora_blocks: str = ""                  # the blocks of the model it works on, "0..41" or "0,5..12"; "": all
    lora2: str = ""
    lora2_strength: float = 1.0
    extra_loras: list[dict[str, Any]] = Field(default_factory=list)
    lora_enabled: bool = True
    lora2_enabled: bool = True
    plato_key: str = ""
    audio_lock_start: float | None = None
    audio_lock_end: float | None = None
    text_encoder: str = ""
    dit_quant: str = "auto"
    attn_quant: str = "auto"
    cuda_graph: str = "auto"
    prompt_neg: str = ""
    refmods: list[Any] = Field(default_factory=list)
    gpu_limit: int | None = None
    aspect: str = "16:9"
    size: str = ""
    sampler: str = "auto"
    steps: int = 0
    cfg: float = 1.0
    shift: str = ""
    knots: str = ""
    scheduler_preset: str = ""
    seed: int = -1
    out_name: str = ""
    batch_count: int = 1
    batch_seed_mode: str = "random"         # random | increment | same
    dials: list[Any] = Field(default_factory=list)
    guidance: str = ""
    slg: str = ""
    refiner_residency: str = "auto"         # auto | host
    metadata_mode: str = "embed"            # embed | sidecar | none
    extra_args: str = ""


class Speed(_Base):
    ref_vlm_drop: str = "auto"
    ref_cache: str = "off"                  # off | auto | dna
    spark_mode: str = "on"                  # on | off
    spark_tau: float | None = None
    spark_warmup: float | None = None
    spark_min_rows: int | None = None
    spark_reblock_reuse: str = "on"
    spectral: str = "off"                   # off | on | speed
    step_cache: str = "off"                 # off | tea | taylor | reuse | reuse+tea | reuse+taylor | liteca
    step_cache_thresh: float | None = None
    step_cache_alpha: float | None = None   # taylor only


class VideoShared(Common, LatentUpscaler, ControlNet, Speed):
    vae_enc_quant: str = "auto"
    vae_dec_quant: str = "auto"
    crf: int = 16
    pix_fmt: str = "yuv420p"
    mp: str = "0.98"
    audio_mode: str = "generate"            # generate | forced | custom_file | none | auto
    window_mode: str = "off"                # manual: a long shot in windows, see engines/windows.py; anything else: one pass
    window_frames: int = 141
    window_overlap: int | None = 22         # empty: tela's own
    window_blend: str = "auto"
    window_rope: str = "local"              # local | global


class Relay(_Base):
    """Two passes at one size: the first makes the early steps, the second goes on from there with its own LoRAs and sampling."""
    brief_ref: str = ""                     # one of the reference videos: only the first steps see it. It settles where things are and how they move; what they look like is made without it
    brief_steps: int = 0                    # how many steps that is; 0: half of them
    relay: bool = False
    relay_at: int = 0                       # steps of the first pass; 0: half of them
    relay_loras: list[dict[str, Any]] | None = None        # None: the same as the first pass
    relay_sampler: str = ""                 # "": as the first pass
    relay_cfg: float | None = None
    relay_spark: str = ""                   # "" | on | off


class PromptInpaint(_Base):
    prompt: str = ""
    ref_image: str = ""
    canvas_path: str = ""
    mask_path: str = ""
    mask_invert: bool = False
    mask_grow: int = 0
    mask_feather: int = 0
    denoise: float = 0.75
    diff_diffusion: str = "auto"
    facefix: bool = False
    facefix_mp: float | None = None          # how large the face is redrawn, in megapixels; empty: tela's own choice
    color_match: str = "off"


class Reframe(BaseModel):
    """A clip in another shape, or with things in it taken out or replaced; see reframe.py."""
    rf_tool: str = "outpaint"               # outpaint | paint
    rf_src: str = ""
    rf_start: float = 0.0
    rf_aspect: str = "9:16"
    rf_short: int = 768                     # the shorter side of the new picture
    rf_x: float = 0.5                       # where the clip stands in it: 0 left / top, 1 right / bottom
    rf_y: float = 0.5
    rf_scale: float = 1.0                   # 1: as large as it fits whole
    rf_regions: list[dict[str, Any]] = Field(default_factory=list)      # painted parts: {mask, from, to}, seconds of the shot; no times: all of it
    rf_act: str = "remove"                  # remove | replace, for painted parts
    rf_first: str = ""                      # the finished picture of the first moment
    rf_lora: str = ""                       # "": the ReFrame LoRA; "off": none
    rf_lora_strength: float = 1.0


class Parts(_Base):
    """A clip that is swapped or edited: which part of it is used, and how it is divided (engines/segments.py)."""
    guide_in: float = 0.0                   # seconds of the clip: only what lies between is used
    guide_out: float | None = None
    seg_mode: str = "off"                   # off | manual | cuts | fixed
    seg_cuts: list[dict[str, Any]] = Field(default_factory=list)          # manual: {at: second of the clip, hard: a scene cut}
    seg_scenes: list[float] = Field(default_factory=list)                 # cuts: the scene cuts that were found
    seg_seconds: float = 5.0                # fixed: how long a part is; cuts: how long at most
    seg_carry: int = 22                     # frames a part takes over from the one before
    seg_level: bool = True
    seg_review: bool = False                # one part, then it waits to be looked at


class VideoParams(VideoShared, PromptInpaint, Relay, Reframe, Parts):
    dwd_adapter: str = ""
    video_submode: str = "standard"         # standard | multiref | fl2va | inpaint | shots | dub | extend | reframe
    dub_video: str = ""
    dub_voices: list[str] = Field(default_factory=list)      # recordings whose voices the dubbed sound takes
    dub_out: str = "video"                  # video | wav | flac | mp3: only the sound
    stop_after: int = 0                     # stop after this step and show the clip as it is by then; it can be gone on with
    ref_tokens: str = "full"                # full | codec | pcrg, for a reference video
    ref_mask: str = ""
    ref_trims: dict[str, list[float | None]] = {}    # {reference file: [from, to] seconds}: only that part is used
    material: dict[str, dict[str, Any]] = {}         # {file: what the user says about it}, see material.py
    place_views: dict[str, list[str]] = {}           # {place: the sides of it the shot is given}, see places.py
    explain: bool = True                    # what is said about the material goes into the prompt
    audio_start: float = 0.0                # the chosen sound file plays from this second of it
    extend_clip: str = ""
    extend_frames: int = 0
    extend_at: int | None = None
    extend_no_audio: bool = False
    extend_soft: bool = False
    extend_join: bool = True                # the clip and the new part in one video
    ref_items: list[str] = Field(default_factory=list)
    first_frame: str = ""
    last_frame: str = ""
    mid_frames: list[dict[str, Any]] = Field(default_factory=list)    # [{file, at}]: pictures the shot passes through, at in seconds
    face_motion: dict[str, Any] = Field(default_factory=dict)         # see engines/face_motion.py
    audio_file: str = ""
    denoise: float = 0.85
    shots: list[dict[str, Any]] = Field(default_factory=list)
    shots_follow_first: bool = True
    shots_split_export: bool = False
    aspect: str = "16:9"
    mp: str = "0.98"
    size: str = ""
    seconds: float = 5.0
    sampler: str = "auto"
    steps: int = 0
    cfg: float = 1.0
    spark_topk: float | None = None
    audio_mode: str = "generate"


class ImageParams(Common, PromptInpaint, LatentUpscaler, Speed):
    spark_mode: str = "off"
    image_submode: str = "standard"         # standard | inpaint | outpaint | box | layout
    text_encoder_8b: str = ""               # Ideogram reads another text encoder than H3
    outpaint: dict[str, Any] | None = None
    box_edit: dict[str, Any] | None = None
    layout_boxes: list[dict[str, Any]] | None = None
    lora: str = "none"
    image_vae: str = "auto"
    snapback: str = "auto"
    aspect: str = "9:16"
    megapixels: str = "4mp"
    source_mp: str = "source"                # with aspect "source": how large; "source": exactly as the picture is
    size: str = ""
    ref_images: list[str] = Field(default_factory=list)
    place_views: dict[str, list[str]] = {}
    denoise: float = 0.75
    sampler: str = "auto"
    steps: int = 0
    cfg: float = 1.0


class SwapParams(VideoShared, Parts):
    spark_mode: str = "auto"                # auto | on | off; auto is on
    swap_engine: str = "ref2va"             # ref2va | viggle_swap | viggle_edit
    motion: str = ""                        # ref2va, what the movement is taken from: "" the clip | grey | depth (beside the clip) | lora | swap (the clip with whoever is replaced blurred), see engines/motion.py
    motion_video: str = ""                  # grey, depth: that video; swap: white where the person is who is replaced
    motion_clip: str = ""                   # depth: the clip with nothing but the people in it, in place of the clip
    motion_from: float = 0.0                # the second of the clip at which those two begin
    motion_colors: list[str] = Field(default_factory=list)      # grey with several people: the colour of the body each one takes, as they are listed; "" goes by the place
    motion_lora: str = ""                   # lora: "" the first one that is found
    motion_strength: float = 1.0
    motion_cut: str = ""                    # swap: what that video shows, person | head; "" when it was made elsewhere
    motion_role: str = ""                   # swap: the new character cut out on grey, and the picture that was made from
    motion_role_of: str = ""
    swap_scope: str = "outfit"              # swap: outfit (the whole person as in the picture) | body (the clip's clothes, redrawn) | head (nothing but face and hair)
    swap_wear: str = ""                     # swap: the clothes in words, of the picture or of the clip; one text for each part, as in a prompt
    swap_match: bool = True                 # swap: light and colours as in the clip
    pins: str = ""
    keyframe_until: float = 0.9
    use_codecopsd: bool = False
    ref_tokens: str = "full"                # full | codec | pcrg
    ref_mask: str = ""
    role_image: str = ""
    extra_ref_images: list[str] = Field(default_factory=list)
    extra_ref_roles: list[str] = Field(default_factory=list)
    guide_video: str = ""
    role_desc: str = ""
    target_desc: str = ""
    swap_people: list[dict[str, Any]] = Field(default_factory=list)      # the 2nd to 7th person: {who, desc, image}; without a picture they are on the one before
    custom_prompt: str = ""
    swap_scene_note: str = ""
    char_type: str = "realistic"
    prompt_style: str = "concise"
    is_turnaround: bool = False
    keep_bg: bool = True
    blur_mode: str = "none"
    guide_mp: str = "auto"
    duration_mode: str = "preview_5s"       # preview_5s | full
    start_sec: float = 0.0
    aspect: str = "auto"
    mp: str = "0.98"
    size: str = ""
    sampler: str = "auto"
    steps: int = 0
    cfg: float = 1.0
    audio_mode: str = "auto"


class UpscaleParams(_Base):
    input_path: str = ""
    upscaler: str = "relayvsr"              # relayvsr | relayvsr-x2 | relayvsr-x4 | seedvr2-3b | seedvr2-7b | rife | refvsr | <file>
    scale: float = 2.0
    quant: str = "int8"
    detail: float = 1.0
    interval: int = 15
    color_fix: str = "lab"
    batch_size: int = 0
    overlap: int = 2
    tile: int = 0
    tile_overlap: int = 64
    noise: float = 1.0
    crf: int = 16
    pix_fmt: str = "yuv420p"
    seed: int = -1
    out_name: str = ""
    batch_count: int = 1
    batch_seed_mode: str = "random"
    gpu_limit: int | None = None
    extra_args: str = ""
    interp_fps: int = 60                    # 48 | 60 | 2: twice the clip's own rate
    then_fps: int = 0                       # the enlarged clip is interpolated right after: like interp_fps, 0: no
    parts: str = "auto"                     # RelayVSR in parts: auto (long clips on a tela before 0.5.26) | custom | off
    part_sec: float = 30.0
    part_overlap: int = 8                   # frames over which one part fades into the next
    refvsr_checkpoint: str = ""
    refvsr_prompt: str = ""
    refvsr_ref: str = ""
    refvsr_steps: int = 2
    refvsr_denoise: float = 0.5

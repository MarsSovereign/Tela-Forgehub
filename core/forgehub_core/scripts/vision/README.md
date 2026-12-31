Three models of ComfyUI (https://github.com/comfyanonymous/ComfyUI, GPL-3.0, licence next to this file) that run here without it:
SAM 3.1 (`fhm/ldm/sam3`), SAM 3D Body (`fhm/ldm/sam3d_body`, `body_run.py`) and BiRefNet (`fhm/background_removal`).
The model files are theirs; marked with "Forgehub:" where a line was changed. `ops`, `model_management`, `utils`, `attention`,
`common`, `math`, `layers` and `dino2` are short stand-ins with just what these files ask for.
`depth/` is Video-Depth-Anything (https://github.com/DepthAnything/Video-Depth-Anything, Apache-2.0, licence in the folder), without torchvision, einops and easydict.
`words.py` is ours: the text side of SAM 3.1, with CLIP's list of merges (`clip_merges.txt.gz`, https://github.com/openai/CLIP, MIT).

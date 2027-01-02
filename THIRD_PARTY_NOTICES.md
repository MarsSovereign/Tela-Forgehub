# Third-party notices

## Tela-H3-Studio
Parts of the core were ported from Tela-H3-Studio v0.5.1 and reworked, among them the command compiler, the swap prompts and the
writing requests (`core/forgehub_core/engines`, `core/forgehub_core/writer`). Copyright (c) 2026 Shawll (panxxpan),
https://github.com/panxxpan/Tela-H3-Studio
These parts remain under their own license, the Source-Available Community License 1.0: `licenses/Tela-H3-Studio.txt`.

## H3-Character-Sheet-Designer
Layout and wording of the character sheets (`core/forgehub_core/character_sheet.py`) come from
https://github.com/ukr8b3g-cmyk/H3-Character-Sheet-Designer
MIT License, Copyright (c) 2026 ukr8b3g-cmyk: `core/forgehub_core/assets/licenses/H3-Character-Sheet-Designer.txt`.

## RIFE
Frame interpolation uses the weights of Practical-RIFE 4.26 (`core/forgehub_core/weights/rife426.onnx`, converted to 16-bit ONNX) by hzwer,
https://github.com/hzwer/Practical-RIFE
MIT License.

## MiniMaxH3-Director
The layout of the settings windows for reference pictures, videos and sounds was modelled on its Context nodes. No code was used.

## Tela Workspace
Parts of the interface design (and any code marked as taken from it) come from
Tela Workspace, https://github.com/mangfufu/tela-workspace
Licensed under the Apache License, Version 2.0: https://www.apache.org/licenses/LICENSE-2.0

## YUZU Creator Studio (h3-creator-studio)
Parts of the music video / short video pipeline, editing and scheduling (and any code marked as taken from it) come from
https://github.com/animede/h3-creator-studio
Licensed under the Apache License, Version 2.0: https://www.apache.org/licenses/LICENSE-2.0

## ComfyUI-MFM
Head tracking and drawing for face motion (`core/forgehub_core/scripts/gnm`, unchanged files) come from
https://github.com/alisson-anjos/ComfyUI-MFM
Licensed under the Apache License, Version 2.0; the licence lies next to the files.

The instructions for writing face motion prompts (`core/forgehub_core/writer/face.py`) come from the same author's workflow.

## ComfyUI
Finding and following people (SAM 3.1), their bodies (SAM 3D Body) and cutting out pictures (BiRefNet)
(`core/forgehub_core/scripts/vision`; changed lines are marked "Forgehub:") come from
https://github.com/comfyanonymous/ComfyUI
Licensed under the GNU General Public License v3.0; the licence lies next to the files. They run as a separate program.

## Video Depth Anything
Depth of a video (`core/forgehub_core/scripts/vision/depth`) comes from
https://github.com/DepthAnything/Video-Depth-Anything
Copyright (2025) Bytedance Ltd. and/or its affiliates. Licensed under the Apache License, Version 2.0; the licence lies next to the files.

## Microsoft Visual C++ runtime
The packed program contains unchanged files of the Visual C++ Redistributable (`msvcp140.dll`, `vcruntime140.dll` and others in `core/python`),
Copyright (c) Microsoft Corporation, shipped along under the Visual Studio redistribution terms.

## Ideas only (no code used)
- ComfyUI H3 Editor, https://github.com/igorls/comfyui-h3-editor (GPL-3.0): features were studied from its documentation
  and re-implemented independently; none of its code is used.

## Separate programs this application calls (not included, not modified)
- Tela engine, https://github.com/sfumato-ai/tela (its own license)
- ACE Music V1 Flash, https://github.com/ACE-Music/ACE-Music-V1-Flash (Apache-2.0; model terms apply)
- VoiceStudio, https://github.com/debpalash/VoiceStudio (AGPL-3.0, used only through its local API)
- FFmpeg (LGPL/GPL, separate executable)
- Blender, https://github.com/blender/blender (GPL-3.0, installed by the user, runs as a program of its own)
- Poly Haven, https://github.com/Poly-Haven/Public-API: models, materials and surroundings for finely made places are fetched from there on demand (CC0)

## three.js

The 3D stage is drawn with [three.js](https://github.com/mrdoob/three.js), MIT License, Copyright © 2010-2026 three.js authors.

"""The text side of SAM 3.1: words -> what the detector looks for. A CLIP text model of 24 layers from the same file."""
import gzip
import re
from pathlib import Path

import torch
import torch.nn.functional as F

LONG, HEADS, START, END = 32, 16, 49406, 49407
PART = "detector.backbone.language_backbone.encoder."
CUT = re.compile(r"'s|'t|'re|'ve|'m|'ll|'d|[^\W\d_]+|\d|(?:[^\s\w]|_)+")


def _vocabulary() -> tuple[dict, dict, dict]:
    """(byte -> letter, pair -> rank, piece -> number) of CLIP's own list of merges."""
    plain = [*range(33, 127), *range(161, 173), *range(174, 256)]
    odd = [b for b in range(256) if b not in plain]
    letter = {b: chr(b) for b in plain} | {b: chr(256 + i) for i, b in enumerate(odd)}
    with gzip.open(Path(__file__).with_name("clip_merges.txt.gz"), "rt", encoding="utf-8") as f:
        pairs = [tuple(x.split()) for x in f.read().split("\n")[1:49152 - 256 - 2 + 1]]
    single = [letter[b] for b in (*plain, *odd)]
    pieces = [*single, *(x + "</w>" for x in single), *("".join(p) for p in pairs)]
    return letter, {p: i for i, p in enumerate(pairs)}, {x: i for i, x in enumerate(pieces)}


def tokens(text: str, known=None) -> list[int]:
    letter, rank, number = known or _vocabulary()
    out = []
    for word in CUT.findall(" ".join(text.lower().split())):
        parts = [letter[b] for b in word.encode("utf-8")]
        parts[-1] += "</w>"
        while len(parts) > 1:
            best = min(zip(parts, parts[1:]), key=lambda p: rank.get(p, 1 << 30))
            if best not in rank:
                break
            new, i = [], 0
            while i < len(parts):
                pair = tuple(parts[i:i + 2]) == best
                new.append("".join(best) if pair else parts[i])
                i += 2 if pair else 1
            parts = new
        out += [number[x] for x in parts]
    return [START, *out[:LONG - 2], END]


@torch.inference_mode()
def read(path: str, texts: list[str], dev) -> list[tuple[torch.Tensor, torch.Tensor]]:
    """(embeddings, mask) for each text."""
    from models import tensors
    sd = {k[len(PART):]: v.to(dev, torch.float32) for k, v in tensors(path).items() if k.startswith(PART)}
    known, rows = _vocabulary(), []
    for t in texts:
        ids = tokens(t, known)
        rows.append(ids + [0] * (LONG - len(ids)))
    ids = torch.tensor(rows, device=dev)
    there = torch.tensor([[i < r.index(END) + 1 for i in range(LONG)] for r in rows], device=dev)
    x = sd["token_embedding.weight"][ids] + sd["positional_embedding"]
    n, width = len(rows), x.shape[-1]
    seen = torch.ones(LONG, LONG, dtype=torch.bool, device=dev).tril()[None, None] & there[:, None, None]
    norm = lambda v, k: F.layer_norm(v, (width,), sd[f"{k}.weight"], sd[f"{k}.bias"])      # noqa: E731
    line = lambda v, k: F.linear(v, sd[f"{k}.weight"], sd[f"{k}.bias"])                       # noqa: E731
    for i in range(24):
        k = f"transformer.resblocks.{i}."
        q = F.linear(norm(x, k + "ln_1"), sd[k + "attn.in_proj_weight"], sd[k + "attn.in_proj_bias"]).view(n, LONG, 3, HEADS, -1).permute(2, 0, 3, 1, 4)
        x = x + line(F.scaled_dot_product_attention(*q, attn_mask=seen).transpose(1, 2).reshape(n, LONG, width), k + "attn.out_proj")
        x = x + line(F.gelu(line(norm(x, k + "ln_2"), k + "mlp.c_fc")), k + "mlp.c_proj")
    x = norm(x, "ln_final")
    return [(x[i:i + 1], there[i:i + 1].long()) for i in range(n)]

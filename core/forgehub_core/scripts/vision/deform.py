"""torchvision's deform_conv2d in plain PyTorch, for a square kernel, one group and dilation 1."""
import torch
import torch.nn.functional as F


def deform_conv2d(input, offset, weight, bias=None, stride=(1, 1), padding=(0, 0), mask=None):
    b, c, h, w = input.shape
    n, _, kh, kw = weight.shape
    (sy, sx), (py, px) = stride, padding if isinstance(padding, tuple) else (padding, padding)
    _, _, oh, ow = offset.shape
    like = dict(device=input.device, dtype=torch.float32)
    y0, x0 = torch.arange(oh, **like)[:, None] * sy - py, torch.arange(ow, **like)[None] * sx - px
    out = 0
    for k in range(kh * kw):
        y, x = y0 + k // kw + offset[:, 2 * k].float(), x0 + k % kw + offset[:, 2 * k + 1].float()
        grid = torch.stack([(2 * x + 1) / w - 1, (2 * y + 1) / h - 1], dim=-1)
        at = F.grid_sample(input.float(), grid, mode="bilinear", padding_mode="zeros", align_corners=False).to(input.dtype)
        if mask is not None:
            at = at * mask[:, k:k + 1]
        out = out + F.conv2d(at, weight[:, :, k // kw, k % kw][:, :, None, None])
    return out if bias is None else out + bias.view(1, -1, 1, 1)

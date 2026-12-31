import torch


def rope(pos, dim, theta):
    omega = 1.0 / (theta ** torch.linspace(0, (dim - 2) / dim, steps=dim // 2, dtype=torch.float64, device=pos.device))
    a = torch.einsum("...n,d->...nd", pos.to(torch.float64), omega)
    return torch.stack([torch.cos(a), -torch.sin(a), torch.sin(a), torch.cos(a)], dim=-1).reshape(*a.shape, 2, 2).float()


def apply_rope1(x, freqs):
    y = x.to(freqs.dtype).reshape(*x.shape[:-1], -1, 1, 2)
    if y.shape[2] != 1 and freqs.shape[2] != 1 and y.shape[2] != freqs.shape[2]:
        freqs = freqs[:, :, :y.shape[2]]
    return (freqs[..., 0] * y[..., 0] + freqs[..., 1] * y[..., 1]).reshape(x.shape).type_as(x)


def apply_rope(q, k, freqs):
    return apply_rope1(q, freqs), apply_rope1(k, freqs)

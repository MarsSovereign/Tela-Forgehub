import torch


def optimized_attention(q, k, v, heads, mask=None, skip_reshape=False, skip_output_reshape=False, **_):
    if not skip_reshape:
        q, k, v = (x.reshape(x.shape[0], -1, heads, x.shape[-1] // heads).transpose(1, 2) for x in (q, k, v))
    if mask is not None and mask.ndim < 4:
        mask = mask[None] if mask.ndim == 2 else mask
        mask = mask[:, None]
    out = torch.nn.functional.scaled_dot_product_attention(q, k, v, attn_mask=mask)
    return out if skip_output_reshape else out.transpose(1, 2).reshape(out.shape[0], -1, heads * out.shape[-1])


def optimized_attention_for_device(device, mask=False, small_input=False):
    return optimized_attention

"""Layers that follow the type and place of what comes in, like ComfyUI's manual_cast."""
import torch
import torch.nn.functional as F


def cast_to_input(weight, input, non_blocking=False, copy=True):
    return weight.to(device=input.device, dtype=input.dtype, non_blocking=non_blocking)


def _w(m, x):
    return cast_to_input(m.weight, x), None if m.bias is None else cast_to_input(m.bias, x)


class CastBiasWeightContext:
    def __init__(self, layer, x, offloadable=True):
        self.pair = _w(layer, x)

    def __enter__(self):
        return self.pair

    def __exit__(self, *_):
        pass


class manual_cast:
    class Linear(torch.nn.Linear):
        def reset_parameters(self):
            pass

        def forward(self, x):
            return F.linear(x, *_w(self, x))

    class Conv2d(torch.nn.Conv2d):
        def reset_parameters(self):
            pass

        def forward(self, x):
            return self._conv_forward(x, *_w(self, x))

    class ConvTranspose2d(torch.nn.ConvTranspose2d):
        def reset_parameters(self):
            pass

        def forward(self, x, output_size=None):
            return F.conv_transpose2d(x, *_w(self, x), self.stride, self.padding, self.output_padding, self.groups, self.dilation)

    class LayerNorm(torch.nn.LayerNorm):
        def forward(self, x):
            w, b = (None, None) if self.weight is None else _w(self, x)
            return F.layer_norm(x, self.normalized_shape, w, b, self.eps)

    class GroupNorm(torch.nn.GroupNorm):
        def forward(self, x):
            return F.group_norm(x, self.num_groups, *_w(self, x), self.eps)

    class BatchNorm2d(torch.nn.BatchNorm2d):
        def forward(self, x):
            return F.batch_norm(x, cast_to_input(self.running_mean, x), cast_to_input(self.running_var, x), *_w(self, x), False, 0.0, self.eps)

    class Embedding(torch.nn.Embedding):
        def reset_parameters(self):
            pass

        def forward(self, x, out_dtype=None):
            out = super().forward(x)
            return out if out_dtype is None else out.to(out_dtype)

def LayerNorm2d_op(operations):
    class LayerNorm2d(operations.LayerNorm):
        def forward(self, x):
            return super().forward(x.permute(0, 2, 3, 1)).permute(0, 3, 1, 2)
    return LayerNorm2d

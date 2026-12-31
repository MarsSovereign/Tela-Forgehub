import torch


class ProgressBar:
    def __init__(self, total, told=None):
        self.total, self.done, self.told = max(1, total), 0, told

    def update(self, n=1):
        self.done += n
        if self.told:
            self.told(min(1.0, self.done / self.total))


def common_upscale(samples, width, height, method, crop="disabled"):
    return torch.nn.functional.interpolate(samples, size=(height, width), mode=method)

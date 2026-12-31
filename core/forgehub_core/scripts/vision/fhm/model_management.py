import torch


def get_torch_device():
    return torch.device("cuda" if torch.cuda.is_available() else "cpu")


def intermediate_device():
    return torch.device("cpu")


def is_device_cuda(device):
    return torch.device(device).type == "cuda"


def get_data_stream(device):
    return torch.cuda.Stream(device)


def cast_to_device(x, device, dtype, copy=False):
    return x.to(device=device, dtype=dtype)

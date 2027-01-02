"""The sampler that came with tela 0.6.4."""
import pytest

from forgehub_core.engines.compile_video import Ctx, compile_video
from forgehub_core.engines.params import VideoParams


def ctx(version):
    return Ctx(tela_exe="tela", resolve=lambda k, n: n, probe=lambda f: {}, tela_version=version)


@pytest.mark.parametrize("field", ["sampler", "latent_upscaler_sampler"])
def test_an_older_tela_is_named(field):
    with pytest.raises(ValueError, match="tela_old:0.6.4"):
        compile_video(VideoParams(prompt="a", checkpoint="m", **{field: "unipc"}), ctx((0, 6, 3)), "o.mp4")


def test_it_goes_out_as_chosen():
    cmd = compile_video(VideoParams(prompt="a", checkpoint="m", sampler="unipc"), ctx((0, 6, 4)), "o.mp4").cmd
    assert cmd[cmd.index("--sampler") + 1] == "unipc"

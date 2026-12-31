"""Finding and getting the CUDA files a tela without them needs."""
from forgehub_core import repair as R


def test_what_a_tela_names_is_what_is_looked_for(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", str(tmp_path / "none"))
    exe = tmp_path / "tela.exe"
    exe.write_bytes(b"..cublasLt64_13.dll..")                             # tela 0.6.3 names this one only
    assert R.cuda_missing(str(exe)) == [("cublasLt64_13.dll", "nvidia-cublas")]
    (tmp_path / "cublasLt64_13.dll").write_bytes(b"")
    assert R.cuda_missing(str(exe)) == []
    exe.write_bytes(b"cudart64_12.dll cublasLt64_12.dll")
    assert [p for _, p in R.cuda_missing(str(exe))] == ["nvidia-cuda-runtime-cu12", "nvidia-cublas-cu12"]


def test_the_newest_version_that_has_files_for_windows():
    f = lambda name, **k: [{"filename": name, "url": name, **k}]        # noqa: E731
    info = {"releases": {"12.9.2.10": f("a-win_amd64.whl"), "12.9.3.13": f("b-manylinux_x86_64.whl"), "12.10.0": f("y-win_amd64.whl", yanked=True), "12.9.1": f("c-win_amd64.whl"), "13.0.0": f("d-win_amd64.whl"), "12.99rc1": f("e-win_amd64.whl")}}
    assert R._wheel(info, "12") == "a-win_amd64.whl" and R._wheel(info, "13") == "d-win_amd64.whl"

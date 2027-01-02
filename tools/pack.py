"""Builds the program as a folder that runs anywhere: release/Tela Forgehub/ (window, own Python, core).

    python tools/pack.py [--zip]

`data`, `models` and `tela` in there are what the user of that copy made, set and downloaded: they stay where they are, and are never in the zip.
"""
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# --out <name>: another folder in release/, for when the usual one is open
OUT = ROOT / "release" / (sys.argv[sys.argv.index("--out") + 1] if "--out" in sys.argv else "Tela Forgehub")
KEEP = ("data", "models", "tela")
SKIP = shutil.ignore_patterns("__pycache__", "*.pyc", "test", "tests", "idlelib", "tkinter", "turtledemo", "ensurepip", "lib2to3", "tcl", "include", "libs", "Scripts", "site-packages", "*.pdb", "EXTERNALLY-MANAGED")


def run(*cmd, cwd=ROOT, **kw):
    print(">", *cmd, flush=True)
    return subprocess.run([shutil.which(str(cmd[0])) or str(cmd[0]), *map(str, cmd[1:])], cwd=cwd, check=True, **kw)


def runtime() -> Path:
    """Microsoft's C++ runtime as Visual Studio has it for shipping along with a program."""
    found = [d for root in ("C:/Program Files", "C:/Program Files (x86)") for d in Path(root).glob("Microsoft Visual Studio/*/*/VC/Redist/MSVC/*/x64/Microsoft.VC*.CRT")]
    if not found:
        raise SystemExit("no redistributable C++ runtime: install the C++ build tools of Visual Studio")
    return max(found, key=lambda d: [int(x) for x in d.parts[-3].split(".")])


def main() -> None:
    home = Path(os.environ.get("CARGO_HOME") or Path.home() / ".cargo")                     # else the program names the folders of whoever built it
    run("npm", "run", "tauri", "build", "--", "--no-bundle", cwd=ROOT / "app", env={**os.environ, "CARGO_ENCODED_RUSTFLAGS": f"--remap-path-prefix={home}=cargo\x1f--remap-path-prefix={Path.home()}=home"})
    for old in OUT.iterdir() if OUT.exists() else ():
        if old.name not in KEEP:
            shutil.rmtree(old) if old.is_dir() else old.unlink()
    core, py = OUT / "core", OUT / "core" / "python"
    venv = ROOT / "core" / ".venv" / "Scripts" / "python.exe"
    base = subprocess.run([venv, "-c", "import sys; print(sys.base_prefix)"], capture_output=True, text=True, check=True).stdout.strip()
    shutil.copytree(base, py, ignore=SKIP)
    for f in runtime().glob("*.dll"):
        shutil.copy2(f, py / f.name)
    need = ROOT / "release" / "requirements.txt"
    run("uv", "export", "--project", "core", "--no-dev", "--no-hashes", "-q", "-o", need)
    run("uv", "pip", "install", "-q", "--python", venv, "--target", py / "Lib" / "site-packages", "-r", need)
    need.unlink()
    shutil.copytree(ROOT / "core" / "forgehub_core", core / "forgehub_core", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copy2(ROOT / "app" / "src-tauri" / "target" / "release" / "tela-forgehub.exe", OUT / "Tela Forgehub.exe")
    for f in ("LICENSE", "COMMERCIAL.md", "README.md", "README.zh-CN.md", "CHANGELOG.md", "THIRD_PARTY_NOTICES.md"):
        if (ROOT / f).is_file():
            shutil.copy2(ROOT / f, OUT / f)
    shutil.copytree(ROOT / "licenses", OUT / "licenses")
    shutil.copytree(ROOT / "docs" / "images", OUT / "docs" / "images")                       # what the README shows and links to
    shutil.copytree(ROOT / "docs" / "manual", OUT / "docs" / "manual")                       # the program opens it
    shutil.copytree(ROOT / "skills", OUT / "skills")                                         # what an AI reads before it works here
    for f in ("KNOWN_ISSUES.md", "DEVELOPMENT.md"):
        shutil.copy2(ROOT / "docs" / f, OUT / "docs" / f)
    files = [f for f in OUT.rglob("*") if f.is_file() and f.relative_to(OUT).parts[0] not in KEEP]
    size = sum(f.stat().st_size for f in files)
    print(f"{OUT}  {size / 2**20:.0f} MB")
    if "--zip" in sys.argv:
        dst = ROOT / "release" / "Tela-Forgehub-win64.zip"
        with zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as z:
            for f in files:
                z.write(f, Path("Tela Forgehub") / f.relative_to(OUT))
        print(dst)


if __name__ == "__main__":
    main()

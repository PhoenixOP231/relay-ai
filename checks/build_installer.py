"""Build the self-contained Windows x64 installer from a clean, allowlisted stage."""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from zipfile import ZipFile

import httpx
from build_desktop import build
from native import LOCAL, ROOT

CACHE = LOCAL / "offline"
MODEL = Path("manifests/registry.ollama.ai/library/qwen3/1.7b")
PYTHON_PATHS = r"""python313.zip
.
..\..
Lib\site-packages
Lib\site-packages\win32
Lib\site-packages\win32\lib
Lib\site-packages\pythonwin
"""


def verify(path: Path, digest: str):
    with path.open("rb") as source:
        if hashlib.file_digest(source, "sha256").hexdigest() != digest:
            raise ValueError(f"Unexpected SHA256 for {path}")


def download(name, url, digest):
    path = CACHE / name
    if not path.exists():
        with httpx.stream("GET", url, follow_redirects=True, timeout=120) as response:
            response.raise_for_status()
            with path.open("wb") as output:
                for data in response.iter_bytes():
                    output.write(data)
    verify(path, digest)
    return path


def prerequisites():
    CACHE.mkdir(parents=True, exist_ok=True)
    installer = download(
        "inno.exe",
        "https://github.com/jrsoftware/issrc/releases/download/is-7_1_1/innosetup-7.1.1-x64.exe",
        "8a5a6711c3766a6e5fb74f280ba0e3551e719ce94538d901fdbd1f8f9920b3f0",
    )
    compiler = CACHE / "inno/ISCC.exe"
    if not compiler.exists():
        subprocess.run(
            [
                installer,
                "/VERYSILENT",
                "/SUPPRESSMSGBOXES",
                "/NORESTART",
                "/PORTABLE=1",
                "/CURRENTUSER",
                "/NOICONS",
                f"/DIR={compiler.parent}",
            ],
            check=True,
        )
    download(
        "webview.exe",
        "https://msedge.sf.dl.delivery.mp.microsoft.com/filestreamingservice/files/"
        "dce095bb-66f3-4fd6-b0f0-fe4592ee7bc4/MicrosoftEdgeWebView2RuntimeInstallerX64.exe",
        "3676000d661ef2532b384d985c4e508862f3f7c0426a9e7c66895c28d9f0c8ac",
    )
    return compiler


def python_runtime(stage):
    embed = download(
        "embed.zip",
        "https://www.python.org/ftp/python/3.13.7/python-3.13.7-embed-amd64.zip",
        "f6cca216a359be84797cabb54149ce5e062afb16cc7567eb7fc51cacb2d86b65",
    )
    runtime = stage / ".venv/Scripts"
    with ZipFile(embed) as bundle:
        bundle.extractall(runtime)
    (runtime / "python313._pth").write_text(PYTHON_PATHS, encoding="ascii")
    packages = runtime / "Lib/site-packages"
    lock = CACHE / "requirements.txt"
    subprocess.run(
        ["uv", "export", "--locked", "--no-dev", "--no-emit-project", "-o", lock, "--quiet"],
        check=True,
    )
    subprocess.run(
        [
            "uv",
            "pip",
            "install",
            "--target",
            packages,
            "--require-hashes",
            "--only-binary=:all:",
            "--no-compile-bytecode",
            "--link-mode",
            "copy",
            "-r",
            lock,
            "--quiet",
        ],
        check=True,
    )
    # Wheel console wrappers reference the builder's Python. Relay runs modules directly.
    for wrapper in (packages / "bin").glob("*"):
        wrapper.unlink()
    for dll in (packages / "pywin32_system32").glob("*.dll"):
        shutil.copyfile(dll, runtime / dll.name)
    # Some native wheels require the C++ runtime even on CPU-only systems.
    shutil.copyfile(LOCAL / "ollama/lib/ollama/vulkan/msvcp140.dll", runtime / "msvcp140.dll")
    subprocess.run(
        [
            runtime / "python.exe",
            "-B",
            "-c",
            "import win32api, win32job, django, mcp, sqlite3, uvicorn, httpx2, argon2, cryptography",
        ],
        cwd=stage,
        check=True,
    )


def stage_files(stage, *, cpu_only=False, lite=False):
    # Never copy .local, the working venv, browser state, or a developer database.
    for pattern in (
        "LICENSE",
        "manage.py",
        "agent/*.py",
        "agent/migrations/*.py",
        "relay/*.py",
        "checks/native.py",
    ):
        for source in ROOT.glob(pattern):
            if not source.name.startswith("test_"):
                target = stage / source.relative_to(ROOT)
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source, target)
    shutil.copytree(ROOT / "web/dist", stage / "web/dist")
    private = stage / ".local"
    build(private / "desktop")
    python_runtime(stage)
    # Overwrite the edition on upgrades without deleting existing models or user data.
    (stage / "relay/edition.txt").write_text("lite" if lite else "full", encoding="ascii")
    ollama = LOCAL / "ollama"
    verify(ollama / "ollama.exe", "7d8d05b2dad1811fe0b4a7a5b9372e78f8775e74233d99c635ebd0586bba625e")
    libraries = ollama / "lib/ollama"
    # CPU backends live at the root. GPU-specific redistributables occupy subdirectories.
    files = libraries.glob("*") if cpu_only or lite else libraries.rglob("*")
    for file in [ollama / "ollama.exe", *files]:
        if file.is_file() and (file.suffix in {".dll", ".exe"} or file.name.endswith("_LICENSE")):
            target = private / file.relative_to(LOCAL)
            target.parent.mkdir(parents=True, exist_ok=True)
            os.link(file, target)
    license_file = download(
        "ollama-license.txt",
        "https://raw.githubusercontent.com/ollama/ollama/v0.40.26/LICENSE",
        "5934ed2ce0d15154bcdb9c85203210abac0da4314af34081e36df4599f90b226",
    )
    shutil.copyfile(license_file, private / "ollama/LICENSE.txt")
    if lite:
        return
    manifest = LOCAL / "models" / MODEL
    verify(manifest, "0f45bae8cd2fec097cf09b400b078cf42388a1f5702f4058d2d6d641a09db46d")
    spec = json.loads(manifest.read_bytes())
    target = private / "models" / MODEL
    target.parent.mkdir(parents=True)
    shutil.copyfile(manifest, target)
    blobs = private / "models/blobs"
    blobs.mkdir()
    for layer in [spec["config"], *spec["layers"]]:
        file = LOCAL / "models/blobs" / layer["digest"].replace(":", "-")
        verify(file, layer["digest"].removeprefix("sha256:"))
        os.link(file, blobs / file.name)
        if layer["mediaType"].endswith(".license"):
            shutil.copyfile(file, private / "models/Qwen3-LICENSE.txt")


def compile_setup(compiler, stage, *, cpu_only=False, lite=False):
    suffix = "-standard" if lite else "-cpu" if cpu_only else ""
    name = f"Relay-Setup-x64{suffix}"
    subprocess.run(
        [
            compiler,
            "/Q",
            f"/O{CACHE}",
            f"/F{name}",
            f"/DStage={stage}",
            *(["/DLite"] if lite else []),
            ROOT / "desktop/Relay.iss",
        ],
        check=True,
    )
    built = CACHE / f"{name}.exe"
    with built.open("rb") as source:
        digest = hashlib.file_digest(source, "sha256").hexdigest()
    setup = ROOT / "dist" / built.name
    setup.parent.mkdir(exist_ok=True)
    built.replace(setup)
    setup.with_suffix(".sha256").write_text(f"{digest}  {setup.name}\n", encoding="ascii")
    print(setup, setup.stat().st_size, digest)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    variants = parser.add_mutually_exclusive_group()
    variants.add_argument("--cpu-only", action="store_true", help="Omit CUDA and Vulkan libraries")
    variants.add_argument(
        "--no-model", dest="lite", action="store_true", help="Bundle CPU Ollama without model weights"
    )
    args = parser.parse_args()
    os.chdir(ROOT)
    compiler = prerequisites()
    with tempfile.TemporaryDirectory(dir=CACHE, prefix="payload-") as temp:
        stage_files(Path(temp), cpu_only=args.cpu_only, lite=args.lite)
        compile_setup(compiler, temp, cpu_only=args.cpu_only, lite=args.lite)


if __name__ == "__main__":
    main()

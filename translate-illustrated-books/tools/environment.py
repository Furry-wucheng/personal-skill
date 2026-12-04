"""Discover local tools or install one isolated runtime for the requested features."""

import argparse
import importlib.util
import json
import os
import platform
import shutil
import subprocess
import sys
import venv
from pathlib import Path

from weights import MODELS, cache_dir, fetch


PYPI_INDEXES = (
    "https://pypi.org/simple",
    "https://mirrors.tuna.tsinghua.edu.cn/pypi/web/simple",
)
PIP_SOURCE_OPTIONS = {"index-url", "pypi-url", "extra-index-url", "no-index", "find-links"}
ONNX_PACKAGES = {"cpu": "onnxruntime", "gpu": "onnxruntime-gpu", "directml": "onnxruntime-directml"}


def index_has_packages(pip, index, packages):
    for specifier in packages:
        name = specifier.partition(">=")[0]
        try:
            probe = subprocess.run([*pip, "index", "versions", name, "--index-url", index,
                                    "--no-cache-dir", "--disable-pip-version-check", "--retries", "0", "--timeout", "5"],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)
        except subprocess.TimeoutExpired:
            return False
        if probe.returncode:
            return False
    return True


def install_packages(python, packages):
    pip = [python, "-m", "pip"]
    config = subprocess.check_output([*pip, "config", "list"], text=True, errors="replace")
    configured_keys = {line.partition("=")[0] for line in config.splitlines()}
    source_keys = {f"{section}.{option}" for section in ("global", "install", ":env:")
                   for option in PIP_SOURCE_OPTIONS}
    if configured_keys & source_keys:
        subprocess.run([*pip, "install", *packages], check=True)
        return

    offline = subprocess.run([*pip, "install", "--dry-run", "--no-index", "--disable-pip-version-check", *packages],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if offline.returncode == 0:
        return

    for index in PYPI_INDEXES:
        if index_has_packages(pip, index, packages):
            print(f"Selected package index: {index}", file=sys.stderr)
            subprocess.run([*pip, "install", "--index-url", index, "--disable-pip-version-check", *packages],
                           check=True)
            return

    raise RuntimeError(f"No package index passed the network check: {', '.join(PYPI_INDEXES)}")


def onnx_runtime_info():
    if importlib.util.find_spec("onnxruntime") is None:
        return None
    try:
        import onnxruntime as ort
    except (ImportError, OSError, RuntimeError) as exc:
        return {"error": str(exc)}
    return {"version": ort.__version__, "providers": ort.get_available_providers()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", type=Path, metavar="NEW_OR_SKILL_VENV")
    parser.add_argument("--pdf", action="store_true", help="Add PyMuPDF for PDF input/output")
    parser.add_argument("--paper", action="store_true", help="Add CPU ink removal for uneven scanned paper")
    parser.add_argument("--onnx", action="store_true", help="Add standalone inference for LaMa or CTD")
    parser.add_argument("--fetch", choices=MODELS, help="Fetch one model and verify its SHA-256")
    parser.add_argument("--models", type=Path, default=cache_dir(), help="Model download directory")
    parser.add_argument("--engine", type=Path, help="Install the full backend from this checkout")
    parser.add_argument("--profile", choices=["auto", *ONNX_PACKAGES, "amd", "metal"], default="auto",
                        help="Standalone ONNX: cpu, gpu (CUDA), directml; full engine also supports amd and metal")
    args = parser.parse_args()
    if args.fetch:
        print(fetch(args.fetch, args.models))
        if not args.install:
            return
    if not args.install:
        print(json.dumps({
            "python": sys.executable, "version": platform.python_version(), "platform": platform.platform(),
            "architecture": platform.machine(), "onnx_runtime": onnx_runtime_info(),
            "modules": {m: bool(importlib.util.find_spec(m)) for m in ["PIL", "pymupdf", "cv2", "onnxruntime", "torch"]},
            "model_cache": str(args.models),
            "tools": {t: shutil.which(t) for t in ["uv", "pdfinfo", "pdftoppm", "pdftotext", "nvidia-smi",
                                                "rocminfo", "amd-smi", "lspci", "system_profiler"]},
        }, ensure_ascii=False, indent=2))
        return
    if sys.version_info[:2] != (3, 12) and args.engine:
        parser.error("Use Python 3.12 for the project engine")
    profile = args.profile
    if args.onnx and (args.engine or profile in {"amd", "metal"}):
        parser.error("Use the standalone --onnx profile auto, cpu, gpu or directml, or the separate --engine route")
    if profile == "directml" and (not args.onnx or sys.platform != "win32"):
        parser.error("The directml profile requires Windows and --onnx")
    if args.engine and profile == "auto" and sys.platform == "darwin" and platform.machine() == "arm64":
        profile = "metal"
    env = args.install.resolve()
    spec = {"python": list(sys.version_info[:2]), "engine": str(args.engine.resolve()) if args.engine else None,
            "profile": profile}
    stamp = env / "illustrated-book-runtime.json"
    if stamp.exists():
        if json.loads(stamp.read_text(encoding="utf-8")) != spec:
            parser.error("Choose a separate runtime directory for each engine/profile")
    elif env.exists() and any(env.iterdir()):
        parser.error("Use a new directory or an environment created by this installer")
    else:
        env.mkdir(parents=True, exist_ok=True)
        stamp.write_text(json.dumps(spec), encoding="utf-8")
    python = env / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if not python.exists():
        venv.EnvBuilder(with_pip=True).create(env)
    if args.engine:
        root = args.engine.resolve()
        requirements = "auto" if profile == "auto" else f"requirements_{profile}.txt"
        subprocess.run([python, root / "packaging/launch.py", "--install-deps-only",
                        "--requirements", requirements], cwd=root, check=True)
        subprocess.run([python, "-c", "import torch; from manga_translator import detection, inpainting; "
                        "print('CUDA/ROCm:', torch.cuda.is_available(), 'Metal:', torch.backends.mps.is_available())"],
                       cwd=root, check=True)
    else:
        packages = ["Pillow>=10.1,<13"]
        if args.pdf:
            packages.append("PyMuPDF>=1.25,<2")
        if args.paper:
            packages.append("opencv-python-headless>=4.8,<6")
        if args.onnx:
            packages.append(f"{ONNX_PACKAGES[profile if profile != 'auto' else 'cpu']}>=1.20,<2")
        install_packages(python, packages)
    print(python)


if __name__ == "__main__":
    main()

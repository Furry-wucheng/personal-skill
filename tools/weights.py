"""Individually downloadable ONNX exports used by manga-translator-ui."""

import hashlib
import http.client
import os
import shutil
import sys
import tempfile
import urllib.parse
import urllib.request
from pathlib import Path


MODELS = {
    "lama": (
        "lamalarge.onnx", "107c8306ac1d27c83638d6535846986542dfe2707f1498b1ac9be25b4a963864",
        "https://github.com/frederik-uni/manga-image-translator-rust/releases/download/lama_large_512px/model.onnx",
        "https://www.modelscope.cn/models/hgmzhn/manga-translator-ui/resolve/master/lama_large_512px_inpainting.onnx",
    ),
    "ctd": (
        "comictextdetector.pt.onnx", "1a86ace74961413cbd650002e7bb4dcec4980ffa21b2f19b86933372071d718f",
        "https://github.com/zyddnys/manga-image-translator/releases/download/beta-0.3/comictextdetector.pt.onnx",
        "https://www.modelscope.cn/models/hgmzhn/manga-translator-ui/resolve/master/comictextdetector.pt.onnx",
    ),
}


def cache_dir():
    return Path(os.getenv("ILLUSTRATED_BOOK_MODELS", Path.home() / ".cache" / "illustrated-books"))


def checksum(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def select_model_source(filename, urls):
    errors = []
    for url in urls:
        host = urllib.parse.urlsplit(url).netloc
        request = urllib.request.Request(url, headers={"Range": "bytes=0-0"})
        try:
            with urllib.request.urlopen(request, timeout=5) as response:
                if response.headers.get_content_type() in {"text/html", "application/json"} or not response.read(1):
                    raise ValueError("Expected a nonempty model file")
            return url
        except (OSError, http.client.HTTPException, ValueError) as exc:
            errors.append(f"{host}: {exc}")
    raise RuntimeError(f"No source passed the network check for {filename}: {' / '.join(errors)}")


def fetch(name, folder):
    filename, expected, *urls = MODELS[name]
    path = folder / filename
    if path.is_file() and checksum(path) == expected:
        return path
    url = select_model_source(filename, urls)
    host = urllib.parse.urlsplit(url).netloc
    folder.mkdir(parents=True, exist_ok=True)
    print(f"Downloading {filename} from {host}", file=sys.stderr)
    fd, tmp = tempfile.mkstemp(dir=folder, suffix=".part")
    try:
        with os.fdopen(fd, "wb") as stream, urllib.request.urlopen(url, timeout=45) as response:
            shutil.copyfileobj(response, stream)
        if checksum(Path(tmp)) != expected:
            raise ValueError(f"Unexpected SHA-256 for {filename}")
        os.replace(tmp, path)
        return path
    except (OSError, http.client.HTTPException, ValueError) as exc:
        raise RuntimeError(f"Could not download {filename} from {host}: {exc}") from exc
    finally:
        Path(tmp).unlink(missing_ok=True)

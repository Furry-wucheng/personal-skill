"""Normalize a source into immutable numbered page images and a work manifest."""

import json
import math
import os
import re
import shutil
import subprocess
import tempfile
import zipfile
from contextlib import ExitStack
from pathlib import Path

from PIL import Image, ImageOps

EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"}


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def numbers(spec, count):
    if not spec:
        return list(range(1, count + 1))
    chosen = set()
    for part in spec.split(","):
        if not re.fullmatch(r"[1-9]\d*(?:-[1-9]\d*)?", part):
            raise ValueError(f"Invalid page range: {part}")
        ends = [int(n) for n in part.split("-")]
        if not 1 <= ends[0] <= ends[-1] <= count:
            raise ValueError(f"Page range {part} outside 1..{count} or reversed")
        chosen.update(range(ends[0], ends[-1] + 1))
    return sorted(chosen)


def natural(name):
    return [int(s) if s.isdigit() else s.casefold() for s in re.split(r"(\d+)", str(name))]


def picture(name):
    p = Path(name)
    return p.suffix.lower() in EXTENSIONS and not any(
        s.startswith(".") or s.casefold() in {"__macosx", "manga_translator_work"} for s in p.parts
    )


def poppler(*cmd):
    return subprocess.check_output(cmd, env={**os.environ, "LC_ALL": "C"})


def prepare(args):
    source = args.input.resolve(strict=True)
    job = args.job.resolve()
    if job.exists() or job.is_relative_to(source):
        raise ValueError("Prepare needs a new job directory outside the input. Resume an existing job with its manifest.")
    if args.dpi <= 0:
        raise ValueError("DPI must be positive")
    job.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=job.parent) as temp, ExitStack() as resources:
        work = Path(temp) / "job"
        for folder in ["pages", "plans", "output", "hints"]:
            (work / folder).mkdir(parents=True)
        pdf = source.is_file() and source.suffix.lower() == ".pdf"
        backend = "images"
        if pdf:
            backend = args.pdf_backend
            if backend == "auto":
                backend = "poppler" if shutil.which("pdftoppm") and shutil.which("pdfinfo") else "pymupdf"
            if backend == "poppler":
                info = poppler("pdfinfo", str(source)).decode(errors="replace")
                match = re.search(r"^Pages:\s+(\d+)", info, re.M)
                if not match:
                    raise ValueError("Could not read PDF page count from pdfinfo")
                count = int(match[1])
            else:
                import pymupdf

                document = resources.enter_context(pymupdf.open(source))
                count = len(document)
        elif source.is_file() and source.suffix.lower() in {".zip", ".cbz"}:
            archive = resources.enter_context(zipfile.ZipFile(source))
            items = sorted((f for f in archive.infolist() if not f.is_dir() and picture(f.filename)),
                           key=lambda f: natural(f.filename))
            count = len(items)
            backend = "zip"
        else:
            if source.is_dir():
                items = sorted((p for p in source.rglob("*") if p.is_file() and picture(p.relative_to(source))),
                               key=lambda p: natural(p.relative_to(source)))
            elif picture(source.name):
                items = [source]
            else:
                raise ValueError(f"Unsupported input: {source}")
            count = len(items)
        if not count:
            raise ValueError("No pages found")
        pages = []
        for n in numbers(args.pages, count):
            key = f"{n:06}"
            path = work / "pages" / f"{key}.png"
            hint = ""
            member = str(n)
            if backend == "poppler":
                poppler("pdftoppm", "-cropbox", "-f", str(n), "-l", str(n), "-r", str(args.dpi),
                        "-png", "-singlefile", str(source), str(path.with_suffix("")))
                if shutil.which("pdftotext"):
                    try:
                        hint = poppler("pdftotext", "-f", str(n), "-l", str(n), "-layout", "-enc",
                                       "UTF-8", str(source), "-").decode("utf-8").strip()
                    except (OSError, subprocess.CalledProcessError, UnicodeError) as exc:
                        print(f"Page {n}: text hint unavailable ({exc}); use the page image")
            elif backend == "pymupdf":
                page = document[n - 1]
                pixmap = page.get_pixmap(dpi=args.dpi, colorspace=pymupdf.csRGB, alpha=False)
                pixmap.save(str(path))
                hint = page.get_text("text").strip()
                if hint:
                    scale = args.dpi / 72
                    lines = []
                    for block in page.get_text("dict", flags=pymupdf.TEXTFLAGS_DICT & ~pymupdf.TEXT_PRESERVE_IMAGES)["blocks"]:
                        for line in block.get("lines", []):
                            rect = pymupdf.Rect(line["bbox"]) * page.rotation_matrix
                            rect &= page.rect
                            if rect.is_empty:
                                continue
                            coords = [math.floor(rect.x0 * scale), math.floor(rect.y0 * scale),
                                      min(pixmap.width, math.ceil(rect.x1 * scale)),
                                      min(pixmap.height, math.ceil(rect.y1 * scale))]
                            lines.append({"box": coords, "text": "".join(s["text"] for s in line["spans"]),
                                          "pdf_wmode": line.get("wmode"), "pdf_dir": line.get("dir")})
                    write_json(work / "hints" / f"{key}.pdf-lines.json", lines)
            else:
                with ExitStack() as handles:
                    item = items[n - 1]
                    if backend == "zip":
                        member = item.filename
                        item = handles.enter_context(archive.open(item))
                    else:
                        member = str(item.relative_to(source)) if source.is_dir() else source.name
                    img = handles.enter_context(Image.open(item))
                    if getattr(img, "n_frames", 1) != 1:
                        raise ValueError(f"Split multi-frame image first: {member}")
                    rgba = ImageOps.exif_transpose(img).convert("RGBA")
                    flat = Image.new("RGB", rgba.size, "white")
                    flat.paste(rgba, mask=rgba.getchannel("A"))
                    flat.save(path)
            if hint:
                (work / "hints" / f"{key}.txt").write_text(hint, encoding="utf-8")
            with Image.open(path) as img:
                dims = list(img.size)
            pages.append({"id": key, "member": member, "size": dims})
            write_json(work / "plans" / f"{key}.json",
                       {"page": key, "size": dims, "status": "draft", "regions": []})
        write_json(work / "manifest.json", {"version": 1, "source": str(source), "backend": backend,
                   "page_count": count, "dpi": args.dpi, "pages": pages})
        work.rename(job)
    print(f"{len(pages)} of {count} pages prepared in {job}")

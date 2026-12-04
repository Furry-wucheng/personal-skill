"""Prepare, inspect, render and export an illustrated-book translation job."""

import argparse
import os
import shutil
import tempfile
import zipfile
from contextlib import contextmanager
from itertools import count
from pathlib import Path

from PIL import Image, ImageDraw, PngImagePlugin

from layout import box, detect, digest, render, validate
from pages import numbers, prepare, read_json, write_json
from portable_vision import ONNX_DEVICES


DIRECTORY_FORMATS = ("png", "plans")
EXPORT_FORMATS = ("png", "cbz", "pdf", "md", "txt", "plans")


@contextmanager
def output_file(destination):
    fd, name = tempfile.mkstemp(dir=destination.parent, suffix=destination.suffix)
    os.close(fd)
    temp = Path(name)
    try:
        yield temp
        temp.replace(destination)
    finally:
        temp.unlink(missing_ok=True)


def export_directory(destination, paths):
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(f"Choose a new delivery directory: {destination}")
    with tempfile.TemporaryDirectory(dir=destination.parent) as temp:
        staged = Path(temp) / "delivery"
        staged.mkdir()
        for path in paths:
            shutil.copyfile(path, staged / path.name)
        staged.rename(destination)


def text_content(plan):
    parts = []
    for region in plan["regions"]:
        if region["action"] == "translate":
            parts.append(region["translation"])
        elif region.get("text_note"):
            parts.append(region["text_note"])
    return "\n\n".join(parts)


def png_destination(source):
    name = source.name if source.is_dir() else source.stem
    base = source.with_name(f"{name}-translated")
    for n in count(1):
        destination = base if n == 1 else base.with_name(f"{base.name}-{n}")
        if not destination.exists() and not destination.is_symlink():
            return destination


def export(job, manifest, fmt, destination=None):
    out = job / "output"
    pages = manifest["pages"]
    source = Path(manifest["source"])
    if destination is not None:
        destination = destination.absolute()
        if destination.resolve() == source.resolve():
            raise ValueError("Choose a delivery path different from the source")
    elif fmt == "png":
        destination = png_destination(source)
    else:
        destination = out / f"book.{fmt}"

    visual = fmt in {"cbz", "pdf", "png"}
    content = []
    paths = []
    for page in pages:
        key = page["id"]
        plan_path = job / "plans" / f"{key}.json"
        plan = read_json(plan_path)
        validate(plan, page, visual)
        if visual:
            path = out / f"{key}.png"
            with Image.open(path) as img:
                if list(img.size) != page["size"] or img.info.get("plan") != digest(plan):
                    raise ValueError(f"Render {key} again before export")
            paths.append(path)
        elif fmt == "plans":
            paths.append(plan_path)
        else:
            text = text_content(plan)
            if fmt == "md":
                text = f"## {int(key)}\n\n{text}"
            content.append(text)
    destination.parent.mkdir(parents=True, exist_ok=True)
    if fmt in DIRECTORY_FORMATS:
        export_directory(destination, paths)
        print(destination)
        return

    with output_file(destination) as tmp:
        if fmt in {"md", "txt"}:
            separator = "\n\n" if fmt == "md" else "\n\f\n"
            tmp.write_text(separator.join(content).rstrip() + "\n", encoding="utf-8")
        elif fmt == "cbz":
            with zipfile.ZipFile(tmp, "w") as archive:
                for path in paths:
                    archive.write(path, path.name)
        else:
            import pymupdf

            with pymupdf.open() as doc:
                for page, path in zip(pages, paths):
                    width, height = (pixels * 72 / manifest["dpi"] for pixels in page["size"])
                    pdf_page = doc.new_page(width=width, height=height)
                    pdf_page.insert_image(pdf_page.rect, filename=str(path))
                doc.save(str(tmp), deflate=True)
    print(destination)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    sub = cli.add_subparsers(dest="command", required=True)
    p = sub.add_parser("prepare")
    p.add_argument("input", type=Path)
    p.add_argument("--pdf-backend", choices=["auto", "poppler", "pymupdf"], default="auto")
    p.add_argument("--dpi", type=int, default=144)
    p.add_argument("--pages", help="Physical pages, e.g. 2-4,7")
    p.add_argument("job", type=Path, help="Private working directory for prepared pages and plans")
    for command in ["preview", "detect", "render", "export"]:
        p = sub.add_parser(command)
        p.add_argument("job", type=Path)
        if command == "export":
            p.add_argument("formats", nargs="*", metavar="FORMAT",
                           help=f"Export formats: {', '.join(EXPORT_FORMATS)} (default: png next to the source)")
            p.add_argument("--output", type=Path,
                           help="Deliver one format to this file or new directory (png, plans)")
        else:
            p.add_argument("--pages", help="Subset of prepared pages")
        if command in {"detect", "render"}:
            backend = p.add_mutually_exclusive_group()
            backend.add_argument("--engine", type=Path, help="Reuse an existing full project installation")
            backend.add_argument("--model", type=Path, help="Standalone CTD (detect) or LaMa (render) ONNX file")
            p.add_argument("--device", choices=["auto", *ONNX_DEVICES, "mps"], default="auto",
                           help="Inference backend (mps is available with --engine)")
        if command == "render":
            p.add_argument("--font", type=Path)
        if command == "preview":
            p.add_argument("--crop", type=int, nargs=4, metavar=("L", "T", "R", "B"))
            p.add_argument("--max-side", type=int, default=1400)
    args = cli.parse_args()
    if args.command in {"detect", "render"} and args.engine and args.device not in {"auto", "cpu", "cuda", "mps"}:
        cli.error("--engine supports --device auto, cpu, cuda or mps")
    if args.command == "export":
        args.formats = args.formats or ["png"]
        for fmt in args.formats:
            if fmt not in EXPORT_FORMATS:
                cli.error(f"Unknown export format {fmt!r}; choose from {', '.join(EXPORT_FORMATS)}")
        if args.output is not None and len(args.formats) != 1:
            cli.error("--output requires exactly one format")
        if args.output is None and "plans" in args.formats:
            cli.error("plans requires --output with a new delivery directory")
    if args.command == "prepare":
        prepare(args)
        return
    job = args.job
    manifest = read_json(job / "manifest.json")
    if args.command == "export":
        for fmt in args.formats:
            export(job, manifest, fmt, args.output)
        return
    selected = {int(p["id"]) for p in manifest["pages"]}
    if args.pages:
        requested = set(numbers(args.pages, manifest["page_count"]))
        if not requested <= selected:
            raise ValueError(f"Pages outside prepared job: {sorted(requested - selected)}")
        selected = requested
    for page in manifest["pages"]:
        key = page["id"]
        if int(key) not in selected:
            continue
        candidates = job / "hints" / f"{key}.boxes.json"
        pdf_lines = job / "hints" / f"{key}.pdf-lines.json"
        with Image.open(job / "pages" / f"{key}.png") as image:
            if args.command == "detect":
                if args.engine:
                    boxes = detect(image, args.engine, args.device)
                elif not args.model and pdf_lines.exists() and (lines := read_json(pdf_lines)):
                    boxes = [line["box"] for line in lines]
                else:
                    from portable_vision import text_blocks

                    boxes = text_blocks(image, args.model, args.device)
                with output_file(candidates) as tmp:
                    write_json(tmp, boxes)
                print(f"{key}: {len(boxes)} candidate boxes")
            elif args.command == "preview":
                crop = box(args.crop, image.size) if args.crop else (0, 0, *image.size)
                preview = image.crop(crop).convert("RGB")
                preview.thumbnail((args.max_side, args.max_side))
                if candidates.exists() or pdf_lines.exists():
                    boxes = read_json(candidates) if candidates.exists() else [r["box"] for r in read_json(pdf_lines)]
                    draw = ImageDraw.Draw(preview)
                    sx, sy = preview.width / (crop[2] - crop[0]), preview.height / (crop[3] - crop[1])
                    for i, (x, y, r, b) in enumerate(boxes, 1):
                        rect = ((x-crop[0])*sx, (y-crop[1])*sy, (r-crop[0])*sx, (b-crop[1])*sy)
                        draw.rectangle(rect, outline="red", width=2)
                        draw.text(rect[:2], str(i), fill="yellow", stroke_width=1, stroke_fill="black")
                path = job / "hints" / f"{key}.preview.png"
                with output_file(path) as tmp:
                    preview.save(tmp)
                print(f"{path} crop={crop} preview={preview.size} original={image.size}")
            else:
                plan = read_json(job / "plans" / f"{key}.json")
                validate(plan, page, True)
                output = render(image, plan, args)
                meta = PngImagePlugin.PngInfo()
                meta.add_text("plan", digest(plan))
                path = job / "output" / f"{key}.png"
                with output_file(path) as tmp:
                    output.save(tmp, pnginfo=meta)
                print(path)


if __name__ == "__main__":
    main()

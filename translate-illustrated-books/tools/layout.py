"""Validate page plans, remove lettering and fit new text within approved rectangles."""

import asyncio
import hashlib
import json
import os
import re
import sys

from PIL import Image, ImageColor, ImageDraw, ImageFont

from vertical import direction, draw_vertical


def engine_device(root, device):
    if not (root / "manga_translator/config.py").is_file():
        raise ValueError("Expected a manga-translator-ui source checkout")
    sys.path.insert(0, str(root.resolve()))
    os.environ.setdefault("PYTORCH_ALLOC_CONF", "expandable_segments:True")
    import torch

    if device == "auto":
        if torch.cuda.is_available():
            return "cuda"
        return "mps" if torch.backends.mps.is_available() else "cpu"
    return device


def digest(plan):
    return hashlib.sha256(json.dumps(plan, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def box(values, size):
    if not isinstance(values, list) or len(values) != 4 or any(type(i) is not int for i in values):
        raise ValueError(f"Expected [left,top,right,bottom] in original image pixels, got {values}")
    x, y, r, b = values
    if not (0 <= x < r <= size[0] and 0 <= y < b <= size[1]):
        raise ValueError(f"Invalid rectangle {values} for page {size}")
    return x, y, r, b


def validate(plan, page, visual):
    if plan.get("page") != page["id"] or plan.get("size") != page["size"] or plan.get("status") != "ready":
        raise ValueError(f"Page {page['id']} needs matching size, ID and ready status")
    regions = plan.get("regions")
    if not isinstance(regions, list) or (not regions and not plan.get("note")):
        raise ValueError("Provide regions, or document why this page is unchanged in note")
    seen = set()
    for reg in regions:
        key = reg.get("id")
        if not isinstance(key, str) or not key.strip() or key in seen:
            raise ValueError(f"Empty or duplicate region ID: {key}")
        seen.add(key)
        if reg.get("action") == "keep":
            if not reg.get("reason"):
                raise ValueError(f"{key}: explain keep in reason")
            continue
        if reg.get("action") != "translate" or not all(isinstance(reg.get(k), str) and reg[k].strip()
                                                       for k in ["source", "translation"]):
            raise ValueError(f"{key}: expected source and translation or an explicit keep decision")
        if visual:
            box(reg.get("place"), page["size"])
            if not isinstance(reg.get("erase"), list) or not reg["erase"]:
                raise ValueError(f"{key}: specify original lettering in erase")
            for rectangle in reg["erase"]:
                box(rectangle, page["size"])
            if reg.get("align", "center") not in {"left", "center", "right"}:
                raise ValueError(f"{key}: invalid alignment")
            if reg.get("valign", "top") not in {"top", "center", "bottom"}:
                raise ValueError(f"{key}: invalid vertical alignment")
            direction(reg)


def wrap(draw, text, font, width):
    lines = []
    for paragraph in text.split("\n"):
        # Keep paired ellipses and punctuation with the adjacent word or CJK character.
        units = []
        opening = ""
        for token in re.findall(r"[A-Za-z0-9]+(?:['’-][A-Za-z0-9]+)*|…+|—+|[^\n]", paragraph):
            if token in "（《〈【「『〔“‘(":
                opening += token
            elif units and (token[0] in "，。！？；：、）》〉】」』〕”’…,.!?:;%)]" or token.startswith("—")):
                units[-1] += token
            else:
                units.append(opening + token)
                opening = ""
        if opening:
            units.append(opening)
        line = ""
        for token in units:
            if line and draw.textlength(line + token, font=font) > width:
                lines.append(line.rstrip())
                line = ""
            if not line and token.isspace():
                continue
            line += token
        lines.append(line.rstrip())
    return "\n".join(lines)


def fit(draw, reg, font_path):
    x, y, right, bottom = reg["place"]
    width, height = right - x, bottom - y
    low = reg.get("min_font", 10)
    high = min(reg.get("max_font", 64), height)
    if type(low) is not int or type(high) is not int or low < 1:
        raise ValueError(f"{reg['id']}: invalid font limits")
    align = reg.get("align", "center")
    result = None
    while low <= high:
        size = (low + high) // 2
        font = ImageFont.truetype(str(font_path), size)
        text = wrap(draw, reg["translation"], font, width)
        spacing = max(1, size // 6)
        bounds = draw.multiline_textbbox((0, 0), text, font=font, spacing=spacing, align=align)
        w, h = bounds[2] - bounds[0], bounds[3] - bounds[1]
        if w <= width and h <= height:
            offset = {"left": 0, "center": (width - w) // 2, "right": width - w}[align]
            result = ((x + offset - bounds[0], y + (height - h) // 2 - bounds[1]), text, font, spacing)
            low = size + 1
        else:
            high = size - 1
    if result is None:
        raise ValueError(f"{reg['id']}: translation exceeds its placement box at minimum font size")
    return result


def paper_repair(image, reg):
    """Interpolate dark ink inside tight lettering bounds on light scanned stock."""
    import cv2
    import numpy as np

    threshold = reg.get("ink_below", 150)
    if type(threshold) is not int or not 1 <= threshold <= 255:
        raise ValueError(f"{reg['id']}: ink_below must be an integer between 1 and 255")
    for x, y, r, b in reg["erase"]:
        crop = (max(0, x-12), max(0, y-12), min(image.width, r+12), min(image.height, b+12))
        patch = np.array(image.crop(crop))
        left, top = x - crop[0], y - crop[1]
        roi = np.s_[top:top+b-y, left:left+r-x]
        gray = cv2.cvtColor(patch, cv2.COLOR_RGB2GRAY)
        ink = (gray[roi] < threshold).astype(np.uint8) * 255
        mask = np.zeros(gray.shape, dtype=np.uint8)
        mask[roi] = cv2.dilate(ink, np.ones((3, 3), np.uint8))
        if mask.any():
            repaired = cv2.inpaint(patch, mask, 3, cv2.INPAINT_TELEA)
            image.paste(Image.fromarray(repaired), crop, mask=Image.fromarray(mask))


def render(image, plan, args):
    out = image.convert("RGB")
    regions = [r for r in plan["regions"] if r["action"] == "translate"]
    if not regions:
        return out
    if not args.font:
        raise ValueError("Pass --font pointing to a font covering the target language")
    mask = Image.new("L", out.size, 0)
    for reg in regions:
        color = reg.get("background", "#ffffff")
        if color == "paper":
            paper_repair(out, reg)
            continue
        draw = ImageDraw.Draw(mask if color == "inpaint" else out)
        fill = 255 if color == "inpaint" else ImageColor.getrgb(color)
        for x, y, r, b in reg["erase"]:
            draw.rectangle((x, y, r - 1, b - 1), fill=fill)
    if mask.getbbox():
        if args.engine:
            device = engine_device(args.engine, args.device)
            import numpy as np
            from manga_translator.config import Inpainter, InpainterConfig
            from manga_translator.inpainting import dispatch

            repaired = asyncio.run(dispatch(Inpainter.lama_large, np.array(out), np.array(mask),
                                            InpainterConfig(), device=device))
            repaired = Image.fromarray(repaired)
        else:
            from portable_vision import lama

            repaired = lama(out, mask, args.model, args.device)
        out.paste(repaired, mask=mask)
    draw = ImageDraw.Draw(out)
    for reg in regions:
        flow = direction(reg)
        if flow != "horizontal":
            draw_vertical(out, reg, args.font, flow)
            continue
        point, text, font, spacing = fit(draw, reg, args.font)
        draw.multiline_text(point, text, fill=reg.get("color", "#000000"), font=font,
                            spacing=spacing, align=reg.get("align", "center"))
    return out


def detect(image, root, device):
    device = engine_device(root, device)
    import numpy as np
    from manga_translator.config import Detector
    from manga_translator.detection import dispatch

    lines, _, _ = asyncio.run(dispatch(Detector.default, np.array(image.convert("RGB")),
                                       1536, 0.5, 0.7, 2.3, device=device))
    result = []
    for line in lines:
        pts = line.pts
        x, y = pts.min(axis=0)
        r, b = pts.max(axis=0)
        result.append([max(0, int(x)), max(0, int(y)), min(image.width, int(r) + 1), min(image.height, int(b) + 1)])
    return result

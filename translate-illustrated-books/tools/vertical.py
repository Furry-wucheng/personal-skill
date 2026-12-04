"""Vertical CJK composition for Pillow builds with or without libraqm."""

import math
import re
import unicodedata

from PIL import Image, ImageDraw, ImageFont


OPEN = "（《〈【「『〔“‘(［["
CLOSE = "，。！？；：、）》〉】」』〕”’…,.!?:;%)]］"
ROTATE = set("（）()［］[]《》〈〉【】「」『』〔〕—…ー～〜：；")
QUOTES = str.maketrans({"“": "「", "”": "」", "‘": "『", "’": "』"})


def direction(region):
    value = region.get("direction", "auto")
    if value == "auto":
        value = region.get("source_direction", "auto")
    if value == "auto":
        # Legacy plans sometimes have one tight erase rectangle per source line.
        votes = []
        for x, y, r, b in region["erase"]:
            if b - y >= 2 * (r - x):
                votes.append("vertical-rl")
            elif r - x >= 2 * (b - y):
                votes.append("horizontal")
        if votes and len(set(votes)) == 1:
            value = votes[0]
        else:
            raise ValueError(f"{region['id']}: inspect source lettering and set source_direction")
    if value not in {"horizontal", "vertical-rl", "vertical-lr"}:
        raise ValueError(f"{region['id']}: unknown lettering direction {value}")
    return value


def tokens(paragraph):
    for token in re.findall(r"[A-Za-z]+(?:['’-][A-Za-z]+)*|[0-9]+|…+|—+|.", paragraph):
        yield token


def sideways(token):
    return token[0] in ROTATE or (token.isascii() and token.isalnum() and
                                  not (token.isdigit() and len(token) <= 2))


def columns(text, font, height):
    output = []
    for paragraph in text.translate(QUOTES).split("\n"):
        groups = []
        opening = []
        for token in tokens(paragraph):
            if token in OPEN:
                opening.append(token)
            elif groups and not opening and token[0] in CLOSE:
                groups[-1].append(token)
            elif unicodedata.combining(token[0]) and groups:
                groups[-1][-1] += token
            else:
                groups.append(opening + [token])
                opening = []
        if opening:
            groups.append(opening)
        column = []
        used = 0
        for group in groups:
            cells = [(t, max(font.size, math.ceil(font.getlength(t))) if sideways(t) else font.size) for t in group]
            length = sum(advance for _, advance in cells)
            if length > height:
                return None
            if column and used + length > height:
                output.append((column, used))
                column, used = [], 0
            column.extend(cells)
            used += length
        output.append((column, used))
    return output


def glyph(font, token, advance):
    size = font.size
    cell = Image.new("L", (size, advance))
    if token.isspace():
        return cell
    l, t, r, b = font.getbbox(token)
    ink = Image.new("L", (max(1, r-l), max(1, b-t)))
    ImageDraw.Draw(ink).text((-l, -t), token, font=font, fill=255)
    bounds = ink.getbbox()
    if bounds:
        ink = ink.crop(bounds)
    if sideways(token):
        ink = ink.transpose(Image.Transpose.ROTATE_270)
    ink.thumbnail((size, advance), Image.Resampling.LANCZOS)
    offset = ((size - ink.width) // 2, (advance - ink.height) // 2)
    if token in "，。、,.":
        offset = (size - ink.width, 0)
    cell.paste(ink, offset)
    return cell


def draw_vertical(image, reg, font_path, flow):
    x, y, right, bottom = reg["place"]
    width, height = right-x, bottom-y
    low = reg.get("min_font", 10)
    high = min(reg.get("max_font", 64), height, width)
    result = None
    while low <= high:
        size = (low + high) // 2
        font = ImageFont.truetype(str(font_path), size)
        cols = columns(reg["translation"], font, height)
        gap = max(1, size // 6)
        if cols is not None and len(cols) * (size + gap) - gap <= width:
            result = font, gap, cols
            low = size + 1
        else:
            high = size - 1
    if result is None:
        raise ValueError(f"{reg['id']}: vertical lettering exceeds placement box at minimum font size")
    font, gap, cols = result
    group_width = len(cols) * (font.size + gap) - gap
    dx = {"left": 0, "right": width-group_width, "center": (width-group_width)//2}[reg.get("align", "center")]
    cache = {}
    for index, (column, length) in enumerate(cols):
        col = len(cols)-1-index if flow == "vertical-rl" else index
        px = x + dx + col * (font.size + gap)
        py = y + {"top": 0, "bottom": height-length, "center": (height-length)//2}[reg.get("valign", "top")]
        for token, advance in column:
            if token not in cache:
                cache[token] = glyph(font, token, advance)
            mask = cache[token]
            image.paste(reg.get("color", "#000000"), (px, py, px+mask.width, py+mask.height), mask)
            py += advance

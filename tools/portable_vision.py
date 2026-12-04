"""Standalone inference for the CTD text-block and LaMa Large ONNX exports."""

from functools import lru_cache

from PIL import Image

from weights import MODELS, cache_dir


@lru_cache(maxsize=2)
def session(name, path, device):
    path = path or cache_dir() / MODELS[name][0]
    if not path.is_file():
        raise FileNotFoundError(f"Missing {path}. Pass --model FILE or run environment.py --fetch {name}")
    try:
        import onnxruntime as ort
    except ImportError as exc:
        raise RuntimeError("Install the standalone runtime with environment.py --install ENV --onnx") from exc
    providers = ["CPUExecutionProvider"]
    if device == "mps":
        raise ValueError("Use --device cpu with this ONNX runtime or --engine for the project's MPS backend")
    cuda = "CUDAExecutionProvider"
    if device in {"auto", "cuda"} and cuda in ort.get_available_providers():
        providers.insert(0, cuda)
    engine = ort.InferenceSession(str(path), providers=providers)
    if device == "cuda" and cuda not in engine.get_providers():
        raise RuntimeError("CUDA provider unavailable. Check onnxruntime-gpu and its CUDA libraries")
    print(f"{name}: {path.name}, session providers: {engine.get_providers()}")
    return engine


def lama(image, mask, path, device):
    import numpy as np

    engine = session("lama", path, device)
    small = image.copy()
    small.thumbnail((1024, 1024), Image.Resampling.LANCZOS)
    w, h = small.size
    rgb = np.asarray(small, dtype=np.float32) / 255
    # Preserve thin letters when an original page is downsampled.
    binary = (np.asarray(mask.resize((w, h), Image.Resampling.BOX)) > 0).astype(np.float32)
    pad = ((0, -h % 64), (0, -w % 64))
    rgb = np.pad(rgb, (*pad, (0, 0)), mode="symmetric")
    binary = np.pad(binary, pad, mode="symmetric")
    output = engine.run(["inpainted"], {"image": rgb.transpose(2, 0, 1)[None], "mask": binary[None, None]})[0]
    pixels = output[0, :, :h, :w].transpose(1, 2, 0)
    restored = Image.fromarray((pixels.clip(0, 1) * 255).astype(np.uint8))
    return restored.resize(image.size, Image.Resampling.BICUBIC)


def text_blocks(image, path, device):
    import numpy as np

    engine = session("ctd", path, device)
    input_meta = engine.get_inputs()[0]
    height, width = input_meta.shape[-2:]
    if not isinstance(height, int) or not isinstance(width, int):
        height = width = 1024
    scale = min(width / image.width, height / image.height)
    raster = image.convert("RGB").resize((max(1, round(scale * image.width)), max(1, round(scale * image.height))),
                                         Image.Resampling.BILINEAR)
    # CTD uses a BGR blob with black padding on the right and bottom.
    canvas = np.zeros((height, width, 3), np.float32)
    canvas[:raster.height, :raster.width] = np.asarray(raster)[:, :, ::-1] / 255.0
    block_output = next(v.name for v in engine.get_outputs() if len(v.shape) == 3)
    rows = engine.run([block_output], {input_meta.name: canvas.transpose(2, 0, 1)[None]})[0][0]
    scores = rows[:, 4] * rows[:, 5:].max(axis=1)
    selected = np.flatnonzero(scores >= 0.4)
    order = selected[np.argsort(scores[selected])[::-1]]
    centers, halves = rows[:, :2], rows[:, 2:4] / 2
    boxes = np.concatenate((centers - halves, centers + halves), axis=1).clip(0, None) / scale
    boxes[:, ::2] = np.minimum(boxes[:, ::2], image.width)
    boxes[:, 1::2] = np.minimum(boxes[:, 1::2], image.height)
    area = (boxes[:, 2] - boxes[:, 0]) * (boxes[:, 3] - boxes[:, 1])
    order = order[area[order] > 0]
    result = []
    while order.size:
        i, others = order[0], order[1:]
        left, top, right, bottom = boxes[i]
        result.append([int(left), int(top), int(np.ceil(right)), int(np.ceil(bottom))])
        overlap = (np.minimum(boxes[i, 2:], boxes[others, 2:]) -
                   np.maximum(boxes[i, :2], boxes[others, :2])).clip(0, None).prod(axis=1)
        order = others[overlap / (area[i] + area[others] - overlap) <= 0.35]
    return result

"""Render documents locally. Boxes use normalized page coordinates."""

import io
from functools import lru_cache
import numpy as np
from PIL import Image, ImageOps
import pypdfium2 as pdfium


@lru_cache(maxsize=1)
def engine():
    from rapidocr_onnxruntime import RapidOCR

    return RapidOCR(intra_op_num_threads=3, inter_op_num_threads=1)


def pages(blob):
    if blob.startswith(b"%PDF"):
        with pdfium.PdfDocument(blob) as pdf:
            if not 1 <= len(pdf) <= 5:
                raise ValueError("仅支持 1 至 5 页的 PDF")
            for page in pdf:
                w, h = page.get_size()
                if not 1 <= min(w, h) <= max(w, h) <= 20000:
                    raise ValueError("PDF 页面尺寸异常")
                yield (
                    page.render(scale=min(3, 1800 / max(w, h))).to_pil().convert("RGB")
                )
    else:
        with Image.open(io.BytesIO(blob), formats=["JPEG", "PNG", "WEBP"]) as img:
            if img.width * img.height > 20_000_000:
                raise ValueError("图片请控制在 2000 万像素以内")
            img.thumbnail((1800, 1800))
            im = ImageOps.exif_transpose(img).convert("RGBA")
            white = Image.new("RGB", im.size, "white")
            white.paste(im, mask=im.getchannel("A"))
            yield white


def lines(image):
    w, h = image.size
    raw, _ = engine()(np.asarray(image)[:, :, ::-1].copy(), use_cls=False)
    out = []
    for poly, txt, score in raw or []:
        xs, ys = zip(*poly)
        box = [
            max(0, min(xs) / w),
            max(0, min(ys) / h),
            min(1, max(xs) / w),
            min(1, max(ys) / h),
        ]
        if not txt.strip():
            continue
        out.append(dict(text=txt.strip(), box=box, confidence=round(float(score), 3)))
    out.sort(key=lambda x: x["box"][1])
    merged = []
    for item in out:
        x, y, r, b = item["box"]
        for prev in reversed(merged):
            a, t, c, d = prev["box"]
            if (
                min(b, d) - max(y, t) > 0.55 * max(d - t, b - y)
                and max(x - c, a - r) * w < 2 * (b - y) * h
            ):
                chunks = [prev["text"], item["text"]]
                prev.update(
                    text=" ".join(chunks if a < x else chunks[::-1]),
                    box=[min(x, a), min(y, t), max(r, c), max(b, d)],
                    confidence=min(prev["confidence"], item["confidence"]),
                )
                break
        else:
            merged.append(item)
    return merged

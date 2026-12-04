"""Take the one scanned image out of each page of a scan PDF, without resampling.

The image is decoded by MuPDF from its own stream (Flate, CCITT, JBIG2, DCT, ...), so the pixels
are the scan's pixels. Each page is also rendered at the image's own resolution and compared with
the extracted image, which catches a wrong orientation, an inverted Decode array or a mask.
"""

import numpy as np
import pymupdf


def _gray(pix: pymupdf.Pixmap) -> np.ndarray:
    if pix.alpha or pix.n != 1:
        pix = pymupdf.Pixmap(pymupdf.csGRAY, pix)
    a = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.stride)
    return a[:, : pix.width].copy()


def extract(doc: pymupdf.Document, index: int) -> tuple[np.ndarray, dict]:
    """Greyscale pixels of page `index` (0-based) and facts about the page and its image."""
    page = doc[index]
    images = page.get_images(full=True)
    if len(images) != 1:
        raise ValueError(f"page {index + 1} holds {len(images)} images, expected one")
    xref, smask, w, h, bpc, cs, _, _, filt = images[0][:9]
    info = page.get_image_info(xrefs=True)
    t = info[0]["transform"]  # (a, b, c, d, e, f): unit square -> page, y down
    upright = page.rotation == 0 and abs(t[1]) < 1e-6 and abs(t[2]) < 1e-6 and t[0] > 0 and t[3] > 0
    if not upright or smask:
        raise ValueError(f"page {index + 1}: image is rotated, flipped or masked; not handled")
    gray = _gray(pymupdf.Pixmap(doc, xref))
    if gray.shape != (h, w):
        raise ValueError(f"page {index + 1}: decoded {gray.shape}, header says {(h, w)}")
    bbox = info[0]["bbox"]
    facts = {
        "width": w,
        "height": h,
        "source_bits": bpc,
        "colorspace": cs,
        "filter": filt,
        "dpi_x": w / (bbox[2] - bbox[0]) * 72,
        "dpi_y": h / (bbox[3] - bbox[1]) * 72,
        "png_bits": 8,
        "levels": int(np.unique(gray).size),
    }
    facts["render_agree"] = render_agreement(page, gray, bbox)
    return gray, facts


def render_agreement(page: pymupdf.Page, gray: np.ndarray, bbox) -> float:
    """Overlap (intersection over union) of the ink of the extracted image and of a render of the
    page at the image's resolution, at the best shift within 2 px of the expected one."""
    h, w = gray.shape
    zx, zy = w / (bbox[2] - bbox[0]), h / (bbox[3] - bbox[1])
    pix = page.get_pixmap(matrix=pymupdf.Matrix(zx, zy), colorspace=pymupdf.csGRAY, alpha=False)
    r = _gray(pix) < 128
    e = gray < 128
    ox, oy = round((bbox[0] - page.rect.x0) * zx), round((bbox[1] - page.rect.y0) * zy)
    best = 0.0
    for dy in range(-2, 3):
        for dx in range(-2, 3):
            # extracted pixel (y, x) lands on render pixel (y + oy + dy, x + ox + dx)
            y0, x0 = oy + dy, ox + dx
            ys, xs = max(0, -y0), max(0, -x0)
            ye, xe = min(h, r.shape[0] - y0), min(w, r.shape[1] - x0)
            if ye - ys < h // 2 or xe - xs < w // 2:
                continue
            a = e[ys:ye:2, xs:xe:2]
            b = r[ys + y0 : ye + y0 : 2, xs + x0 : xe + x0 : 2]
            best = max(best, float((a & b).sum() / max((a | b).sum(), 1)))
    return best

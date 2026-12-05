"""Page images from an uploaded file: a PNG, JPEG or TIFF image, or a PDF (nothing else).

A PDF page whose only visible content is one scanned image is taken at the image's own
resolution, decoded from its stream without resampling (as `scripts/real_pages/pdfimages.py`
does); any other PDF page (vector engraving, text, or more than one image) is rasterised at
`PDF_DPI`.

The size of every page is known before it is decoded (image headers, the PDF's image
dictionary or page box), so the whole upload is checked against `MAX_PAGES`,
`MAX_PAGE_PIXELS` and `MAX_TOTAL_PIXELS` first, and pages are then decoded one at a time
(`pages` is a generator), so memory holds one page.
"""

from __future__ import annotations

import io
from collections.abc import Iterator

import numpy as np
from PIL import Image

PDF_DPI = 300  # about 20 px per staff space for common engravings
MAX_PAGES = 400
MAX_PAGE_PIXELS = 150_000_000  # a 600 dpi A3 scan is 70 million
MAX_TOTAL_PIXELS = 4_000_000_000
FORMATS = ("PNG", "JPEG", "MPO", "TIFF")  # MPO: a JPEG with a second image (phone cameras)


class Upload:
    """An uploaded file's pages: `sizes` (known without decoding), then `pages()`."""

    def __init__(self, data: bytes, content_type: str = ""):
        """`content_type` is not trusted: what the file is comes from its content (a PDF
        header in the first 1024 bytes, as readers accept it, else an image's own format)."""
        self.pdf = b"%PDF-" in data[:1024]
        if self.pdf:
            import pymupdf

            try:
                self.doc = pymupdf.open(stream=data, filetype="pdf")
            except Exception as e:  # pymupdf raises its own error types
                raise ValueError(f"not a readable PDF: {e}") from e
            if self.doc.needs_pass:
                raise ValueError("the PDF is encrypted: it opens only with a password")
            if not self.doc.is_pdf:
                raise ValueError("not a readable PDF: it is not a PDF document")
            n = len(self.doc)
            if n > MAX_PAGES:
                raise ValueError(f"{n} pages; at most {MAX_PAGES} per upload")
            self.plans = [_pdf_plan(page) for page in self.doc]
        else:
            try:
                self.image = Image.open(io.BytesIO(data))
                if self.image.format not in FORMATS:
                    raise ValueError(f"a {self.image.format} image; send PDF, PNG, JPEG or TIFF")
                n = getattr(self.image, "n_frames", 1)
                if n > MAX_PAGES:
                    raise ValueError(f"{n} pages; at most {MAX_PAGES} per upload")
                self.plans = []
                for k in range(n):
                    self.image.seek(k)
                    self.plans.append(("frame", k, self.image.size))
            except (OSError, Image.DecompressionBombError) as e:
                raise ValueError(f"not an image or PDF the service can read: {e}") from e
        if not self.plans:
            raise ValueError("the file has no pages")
        for k, (_, _, (w, h)) in enumerate(self.plans):
            if w * h > MAX_PAGE_PIXELS:
                raise ValueError(f"page {k + 1} is {w} x {h} px; at most {MAX_PAGE_PIXELS} px")
        total = sum(w * h for _, _, (w, h) in self.plans)
        if total > MAX_TOTAL_PIXELS:
            raise ValueError(f"the pages hold {total} px; at most {MAX_TOTAL_PIXELS} per upload")

    def __len__(self) -> int:
        return len(self.plans)

    def pages(self) -> Iterator[Image.Image]:
        """The pages as 8-bit grey images, decoded one at a time."""
        for kind, ref, _ in self.plans:
            if kind == "frame":
                self.image.seek(ref)
                yield grey(self.image)
            else:
                yield _pdf_render(self.doc, kind, ref)


def grey(image: Image.Image) -> Image.Image:
    """An 8-bit grey image. 16- and 32-bit grey (as from 16-bit TIFF scans) is scaled to
    0-255 from its type's range (Pillow's own conversion clips it at 255)."""
    if image.mode.startswith("I;16") or image.mode == "I":
        a = np.asarray(image, dtype=np.float64)
        top = 65535.0 if image.mode.startswith("I;16") or a.max(initial=0) <= 65535 else 2**31 - 1
        return Image.fromarray(np.clip(np.rint(a * 255 / top), 0, 255).astype(np.uint8), "L")
    if image.mode == "F":
        a = np.asarray(image, dtype=np.float64)
        scale = 255.0 if a.max(initial=0) <= 1.0 else 1.0
        return Image.fromarray(np.clip(np.rint(a * scale), 0, 255).astype(np.uint8), "L")
    return image.convert("L")


def _pdf_plan(page) -> tuple:
    """How to take one PDF page and its size in pixels: ("image", xref) or ("render", n).
    The sizes are checked before anything of the page's images is decoded: from the images'
    dictionaries and the page box."""
    k = PDF_DPI / 72
    render = (round(page.rect.width * k), round(page.rect.height * k))
    images = page.get_images(full=True)
    for size in [render, *((im[2], im[3]) for im in images)]:
        if size[0] * size[1] > MAX_PAGE_PIXELS:
            raise ValueError(
                f"page {page.number + 1} is {size[0]} x {size[1]} px; at most {MAX_PAGE_PIXELS} px"
            )
    if len(images) != 1:
        return ("render", page.number, render)
    info = page.get_image_info(xrefs=True)
    if (
        len(images) == 1
        and len(info) == 1
        and page.rotation == 0
        and not images[0][1]  # no soft mask
        and abs(info[0]["transform"][1]) < 1e-6
        and abs(info[0]["transform"][2]) < 1e-6
        and info[0]["transform"][0] > 0
        and info[0]["transform"][3] > 0
        and _covers(info[0]["bbox"], page.rect)
        and not page.get_drawings()
        and not page.get_text("text").strip()
    ):
        return ("image", images[0][0], (images[0][2], images[0][3]))
    return ("render", page.number, render)


def _pdf_render(doc, kind: str, ref: int) -> Image.Image:
    import pymupdf

    if kind == "image":
        pix = pymupdf.Pixmap(doc, ref)
    else:
        pix = doc[ref].get_pixmap(dpi=PDF_DPI, colorspace=pymupdf.csGRAY, alpha=False)
    if pix.alpha or pix.n != 1:
        pix = pymupdf.Pixmap(pymupdf.csGRAY, pix)
    return Image.frombytes("L", (pix.width, pix.height), pix.samples, "raw", "L", pix.stride)


def page_images(data: bytes, content_type: str = "") -> list[Image.Image]:
    """All pages of an upload as grey images (for small files and tests)."""
    return list(Upload(data, content_type).pages())


def _covers(bbox, rect) -> bool:
    """Whether an image's box covers most of the page (a scan, not a figure)."""
    w = max(0.0, min(bbox[2], rect.x1) - max(bbox[0], rect.x0))
    h = max(0.0, min(bbox[3], rect.y1) - max(bbox[1], rect.y0))
    return w * h >= 0.8 * rect.width * rect.height

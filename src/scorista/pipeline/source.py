"""Page images from an uploaded file: a PNG, JPEG or TIFF image, or a PDF.

A PDF page that is one scanned image is taken at the image's own resolution, decoded from its
stream without resampling (as `scripts/real_pages/pdfimages.py` does); any other PDF page
(vector engraving, or more than one image) is rasterised at `PDF_DPI`.
"""

from __future__ import annotations

import io

from PIL import Image

PDF_DPI = 300  # about 20 px per staff space for common engravings
MAX_PIXELS = 20000 * 20000


def page_images(data: bytes, content_type: str = "") -> list[Image.Image]:
    """The pages of an uploaded file as 8-bit grey images. Raises ValueError."""
    if data[:5] == b"%PDF-" or content_type == "application/pdf":
        return pdf_pages(data)
    try:
        im = Image.open(io.BytesIO(data))
        if im.width * im.height > MAX_PIXELS:
            raise ValueError(f"image of {im.width}x{im.height} px is too large")
        pages = []
        for k in range(getattr(im, "n_frames", 1)):
            im.seek(k)
            pages.append(im.convert("L"))
        return pages
    except (OSError, Image.DecompressionBombError) as e:
        raise ValueError(f"not an image or PDF the service can read: {e}") from e


def pdf_pages(data: bytes) -> list[Image.Image]:
    import pymupdf

    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
    except Exception as e:  # pymupdf raises its own error types
        raise ValueError(f"not a readable PDF: {e}") from e
    pages = []
    with doc:
        for page in doc:
            images = page.get_images(full=True)
            info = page.get_image_info(xrefs=True)
            one_scan = (
                len(images) == 1
                and len(info) == 1
                and page.rotation == 0
                and not images[0][1]  # no soft mask
                and abs(info[0]["transform"][1]) < 1e-6
                and abs(info[0]["transform"][2]) < 1e-6
                and info[0]["transform"][0] > 0
                and info[0]["transform"][3] > 0
                and _covers(info[0]["bbox"], page.rect)
            )
            if one_scan:
                pix = pymupdf.Pixmap(doc, images[0][0])
            else:
                pix = page.get_pixmap(dpi=PDF_DPI, colorspace=pymupdf.csGRAY, alpha=False)
            if pix.alpha or pix.n != 1:
                pix = pymupdf.Pixmap(pymupdf.csGRAY, pix)
            im = Image.frombytes("L", (pix.width, pix.height), pix.samples, "raw", "L", pix.stride)
            pages.append(im)
    if not pages:
        raise ValueError("the PDF has no pages")
    return pages


def _covers(bbox, rect) -> bool:
    """Whether an image's box covers most of the page (a scan, not a figure)."""
    w = max(0.0, min(bbox[2], rect.x1) - max(bbox[0], rect.x0))
    h = max(0.0, min(bbox[3], rect.y1) - max(bbox[1], rect.y0))
    return w * h >= 0.8 * rect.width * rect.height

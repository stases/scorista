"""Find mutual nearest neighbours of a printed label on other systems."""

import math

import cv2
import numpy as np
from PIL import Image

from scorista.pipeline.staves import ink_mask


def _ink(image, box):
    left, top, right, bottom = box
    box = (
        max(0, math.floor(left)),
        max(0, math.floor(top)),
        min(image.width, math.ceil(right)),
        min(image.height, math.ceil(bottom)),
    )
    if box[2] <= box[0] or box[3] <= box[1]:
        return None
    gray = image.crop(box).convert("L")
    low, high = gray.getextrema()
    if low == high:
        return None
    ink = Image.fromarray(ink_mask(np.asarray(gray)).astype(np.uint8) * 255)
    bounds = ink.getbbox()
    return ink.crop(bounds) if bounds else None


def _normalise(ink, size):
    # The common grid aligns both ends of a word despite rounding of its ink bounds.
    pixels = cv2.resize(np.asarray(ink, dtype=np.float32), size, interpolation=cv2.INTER_AREA)
    return pixels / np.linalg.norm(pixels)


def _similarity(a, b):
    # Full cross-correlation allows translations. The norm includes all the ink
    # in both words, even where a long word extends past a short one.
    h, w = b.shape
    padded = np.pad(a, ((h - 1, h - 1), (w - 1, w - 1)))
    return cv2.matchTemplate(padded, b, cv2.TM_CCORR).max()


def _crops(pixels_of, page, owner):
    pid, layout, *_ = page
    blocks = [
        b for b in layout["text_blocks"] if b["role"] == "instrument_name" and b["owner"] in owner
    ]
    if not blocks:
        return {}
    image = pixels_of(pid)
    crops = {}
    for b in blocks:
        ink = _ink(image, b["box"])
        if ink is not None:
            system = owner[b["owner"]]
            match = dict(page=pid, system=system, staff=b["owner"], block=b["id"], box=b["box"])
            crops.setdefault(system, []).append((match, ink))
    return crops


def match_labels(pixels_of, pages, page, block, *, systems=None) -> list[dict]:
    """Compare every label in the selected system with every label in each other system.

    The grid uses the median ink width and height of the two systems. A tied best match
    in either direction lacks a unique partner. Pixel comparisons use no transcription.
    """
    owners = {}
    if systems is None:
        for pid, layout, *_ in pages:
            owners[pid] = {st["id"]: s["id"] for s in layout["systems"] for st in s["staves"]}
    else:
        # Use the same joined or split systems that the stitcher shows in the window.
        for s in systems:
            owner = owners.setdefault(pages[s["page"]][0], {})
            owner.update((st["staff_id"], s["system"]) for st in s["staves"])
    source = next((p for p in pages if p[0] == page), None)
    if source is None:
        return []
    crops = _crops(pixels_of, source, owners.get(page, {}))
    for labels in crops.values():
        row = next((i for i, (m, _) in enumerate(labels) if m["block"] == block), None)
        if row is not None:
            break
    else:
        return []
    matches = []
    for p in pages:
        groups = crops if p is source else _crops(pixels_of, p, owners.get(p[0], {}))
        for targets in groups.values():
            if targets is labels:
                continue
            sizes = [ink.size for group in (labels, targets) for _, ink in group]
            size = tuple(np.median(sizes, axis=0).round().astype(int))
            reference = [_normalise(ink, size) for _, ink in labels]
            candidates = [_normalise(ink, size) for _, ink in targets]
            # Only the selected row and its best candidate's column need comparing.
            scores = [_similarity(reference[row], x) for x in candidates]
            best = max(scores)
            if scores.count(best) == 1:
                col = scores.index(best)
                if all(
                    _similarity(ref, candidates[col]) < best
                    for i, ref in enumerate(reference)
                    if i != row
                ):
                    matches.append(targets[col][0])
    return matches

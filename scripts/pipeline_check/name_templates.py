"""Whole-word shape baseline. Only the measurement uses the synthesised templates."""

import cv2
import numpy as np
import pymupdf

from scorista.stitch.instruments import ALIASES, instrument


def shape(gray):
    _, ink = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    x, y, w, h = cv2.boundingRect(ink)
    if not w or not h:
        return None
    v = cv2.resize(ink[y : y + h, x : x + w], (64, 20), interpolation=cv2.INTER_AREA).flatten()
    v = v.astype(np.float32)
    return w / h, v / max(np.linalg.norm(v), 1)


def candidates():
    for family, aliases in ALIASES.items():
        for word in aliases.title().split():
            for base in [word, word + "."] if len(word) <= 3 else [word]:
                forms = [base]
                if family in ("clarinet", "horn", "trumpet"):
                    for key in ("A", "B", "B♭", "Bb", "E♭", "Es", "F", "E", "C"):
                        forms += [f"{key} {base}", f"{base} in {key}", f"{base} en {key}"]
                    forms += [f"{base} en si bémol", f"{base} en la"]
                for form in forms:
                    for suffix in ("", " I", " II", " 1", " 2", " 3", " 4"):
                        yield form + suffix


class Templates:
    def __init__(self):
        # Both faces are in MuPDF, already installed in the private engine.
        labels = sorted(set(candidates()))
        self.labels, shapes = [], []
        for font in ("tiro", "tibo"):
            with pymupdf.open() as doc:
                for start in range(0, len(labels), 64):
                    batch = labels[start : start + 64]
                    page = doc.new_page(width=400, height=len(batch) * 40)
                    for k, s in enumerate(batch):
                        page.insert_text((3, k * 40 + 30), s, fontname=font, fontsize=24)
                    pix = page.get_pixmap(colorspace=pymupdf.csGRAY)
                    gray = np.frombuffer(pix.samples, np.uint8).reshape(-1, pix.width)
                    shapes.extend(shape(gray[k * 40 : (k + 1) * 40]) for k in range(len(batch)))
                    self.labels.extend(batch)
        self.ratios = np.array([s[0] for s in shapes])
        self.vectors = np.stack([s[1] for s in shapes])
        # A dotted abbreviation and its full name support the same part.
        keys = [instrument(s) for s in self.labels]
        ids = {key: i for i, key in enumerate(dict.fromkeys(keys))}
        self.identities = np.array([ids[k] for k in keys])

    def read(self, crop):
        s = shape(np.asarray(crop))
        if s is None:
            return "", 0.0
        ratio, v = s
        scores = self.vectors @ v - 0.5 * abs(np.log(ratio / self.ratios))
        first = scores.argmax()
        other = scores[self.identities != self.identities[first]].max()
        if scores[first] < 0.85 or scores[first] - other < 0.025:
            return "", 0.0
        return self.labels[first], float(scores[first])

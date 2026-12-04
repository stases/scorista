"""Needs OpenCV and PyMuPDF (the script's environment); skipped in the project environment."""

import numpy as np
import pytest

cv2 = pytest.importorskip("cv2")
pymupdf = pytest.importorskip("pymupdf")

import pagematch as pm  # noqa: E402
from pagegeom import apply, compose, resize_map  # noqa: E402
from pdfimages import extract  # noqa: E402


def small_version(full, angle=0.25, shift=(6.0, -4.0), width=500):
    """Rotate and shift the full page slightly, then reduce it: the map is known exactly."""
    h, w = full.shape
    rot = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1.0)
    rot[:, 2] += shift
    moved = cv2.warpAffine(full, rot, (w, h), borderValue=255)
    small = pm.resize_w(moved, width)
    # small px -> moved px -> full px
    inv = cv2.invertAffineTransform(rot)
    return small, compose(inv, resize_map((w, h), small.shape[::-1]))


def test_coarse_and_fine_map(synthetic_page):
    full, other = synthetic_page(0), synthetic_page(1)
    small, truth = small_version(full)
    s_true, arg = pm.coarse_score(pm.coarse(small), pm.coarse(full))
    s_wrong, _ = pm.coarse_score(pm.coarse(small), pm.coarse(other))
    assert s_true > s_wrong
    mid = pm.resize_w(full, small.shape[1])
    ecc, w = pm.refine(small, mid, pm.initial_warp(arg, small.shape[1], mid.shape[1]))
    m = compose(resize_map(full.shape[::-1], mid.shape[::-1]), w)
    pts = np.array([(10, 10), (480, 20), (30, 330), (490, 340)], float)
    err = np.abs(apply(m, pts) - apply(truth, pts)).max()
    assert ecc > 0.9
    assert err < 2.0  # full-page pixels; one small-page pixel is four


def test_extract_is_lossless(tmp_path):
    rng = np.random.default_rng(0)
    bits = (rng.random((300, 200)) < 0.2).astype(np.uint8)
    png = tmp_path / "page.png"
    cv2.imwrite(str(png), np.where(bits, 0, 255).astype(np.uint8))
    doc = pymupdf.open()
    page = doc.new_page(width=144, height=216)
    page.insert_image(page.rect, filename=str(png))
    gray, facts = extract(doc, 0)
    assert facts["width"] == 200 and facts["height"] == 300
    assert np.array_equal(gray, np.where(bits, 0, 255))
    assert facts["render_agree"] > 0.95

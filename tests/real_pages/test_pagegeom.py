import math

import numpy as np
import pytest
from pagegeom import (
    apply,
    compose,
    describe,
    format_affine,
    line_stats,
    pair_pages,
    parse_affine,
    resize_map,
)


def test_resize_map_pixel_centres():
    m = resize_map((1000, 800), (250, 200))  # four times smaller
    assert apply(m, [(0, 0)]) == pytest.approx(np.array([[1.5, 1.5]]))
    assert apply(m, [(-0.5, -0.5)]) == pytest.approx(np.array([[-0.5, -0.5]]))
    assert apply(m, [(249.5, 199.5)]) == pytest.approx(np.array([[999.5, 799.5]]))


def test_compose_and_describe():
    a = math.radians(0.3)
    rot = np.array([[math.cos(a), -math.sin(a), 0], [math.sin(a), math.cos(a), 0]])
    m = compose(np.array([[4.0, 0, 10], [0, 4.0, -3]]), rot)
    d = describe(m)
    assert d["scale_x"] == pytest.approx(4.0)
    assert d["scale_y"] == pytest.approx(4.0)
    assert d["rotation_deg"] == pytest.approx(0.3)
    assert d["shear"] == pytest.approx(0.0, abs=1e-12)
    assert parse_affine(format_affine(m)) == pytest.approx(m, rel=1e-5)


def test_line_stats():
    x = np.linspace(0, 4000, 81)
    y = 100 + math.tan(math.radians(0.2)) * x + 5e-6 * (x - 2000) ** 2
    skew, bend = line_stats(x, y)
    assert skew == pytest.approx(0.2, abs=1e-3)
    sag = 5e-6 * 2000**2  # 20 px from middle to ends; straight fit splits it
    assert 0.4 * sag < bend < 0.8 * sag


def scores_for(true_pdf_index: list[int], n: int) -> np.ndarray:
    s = np.full((len(true_pdf_index), n), 0.6)
    for k, j in enumerate(true_pdf_index):
        s[k, j] = 0.99
    return s


def test_pair_pages_by_number():
    pairs, failed = pair_pages(scores_for([0, 1, 2], 3), [1, 2, 3])
    assert pairs == {0: (0, "number"), 1: (1, "number"), 2: (2, "number")}
    assert failed == []


def test_pair_pages_by_content_when_pdf_has_a_cover_page():
    pairs, failed = pair_pages(scores_for([1, 2, 3], 4), [1, 2, 3])
    assert pairs == {1: (0, "content"), 2: (1, "content"), 3: (2, "content")}
    assert failed == []


def test_pair_pages_refuses_ambiguous_and_conflicting_pairs():
    s = scores_for([0, 1], 3)
    s[1] = [0.7, 0.6, 0.75]  # page 2 matches nothing clearly
    assert pair_pages(s, [1, 2]) == ({0: (0, "number")}, [2])
    s = scores_for([0, 0], 2)  # two LEGATO pages claim the same PDF page
    assert pair_pages(s, [1, 5]) == ({}, [1, 5])

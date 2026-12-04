"""Throughput benchmark: pages/second for layout, SVG, label parse and rasterisation.

    python bench.py SCORE [SCORE ...]

Single process, no pixel checks, no overlays.  Rasterises each page with both
resvg and cairosvg and also times PNG encoding.
"""

from __future__ import annotations

import io
import statistics
import sys
import time

import cairosvg
import resvg_py

import svglabels
from run_spike import TARGET_WIDTH_PX, load, make_toolkit


def main(paths):
    rows = []
    for font in ("Leipzig", "Bravura"):
        for path in paths:
            tk = make_toolkit(font)
            t0 = time.perf_counter()
            load(tk, path)
            n = tk.getPageCount()
            t_layout = (time.perf_counter() - t0) / n
            for p in range(1, n + 1):
                t0 = time.perf_counter(); svg = tk.renderToSVG(p); t_svg = time.perf_counter() - t0
                zoom = TARGET_WIDTH_PX / float(svg.split('width="', 1)[1].split("px", 1)[0])
                t0 = time.perf_counter(); page = svglabels.parse_page(svg, zoom); t_parse = time.perf_counter() - t0
                clean = page.svg()
                t0 = time.perf_counter(); png = resvg_py.svg_to_bytes(svg_string=clean, zoom=zoom, background="white"); t_resvg = time.perf_counter() - t0
                t0 = time.perf_counter(); cairosvg.svg2png(bytestring=clean.encode(), scale=zoom, background_color="white"); t_cairo = time.perf_counter() - t0
                rows.append(dict(layout=t_layout, svg=t_svg, parse=t_parse, resvg=t_resvg, cairo=t_cairo,
                                 labels=len(page.labels), png_kb=len(png) / 1024))
    print(f"pages={len(rows)}  mean labels/page={statistics.mean(r['labels'] for r in rows):.0f}  "
          f"mean PNG size={statistics.mean(r['png_kb'] for r in rows):.0f} KiB (resvg, RGBA, 2480 px wide)")
    for k in ("layout", "svg", "parse", "resvg", "cairo"):
        v = [r[k] for r in rows]
        print(f"{k:7s} mean={statistics.mean(v) * 1000:7.1f} ms  median={statistics.median(v) * 1000:7.1f} ms  max={max(v) * 1000:7.1f} ms")
    tot = statistics.mean(r["layout"] + r["svg"] + r["parse"] + r["resvg"] for r in rows)
    print(f"end-to-end (layout+svg+parse+resvg) = {tot * 1000:.0f} ms/page = {1 / tot:.2f} pages/s per core")


if __name__ == "__main__":
    main(sys.argv[1:])

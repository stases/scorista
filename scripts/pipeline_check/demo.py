"""Demo projects for the editor, and a picture of what came out of each.

`project` (one GPU): a project folder read by the pipeline through the service's own code
(`Service.add_pages`, so assembly, checks and the project files are as the service makes
them), from image files, or from real validation pages (through realguard).
`pictures` (CPU): the project's MusicXML (`GET /musicxml`'s code) exported to OUT, and its
first system engraved by Verovio stacked under the scan's first system, as OUT/<name>.png.

    python scripts/pipeline_check/demo.py project DIR --images a.png [b.png ...] \
        --layout-weights L --reader-weights R
    python scripts/pipeline_check/demo.py project DIR --real Haydn_Op76No2:2,3,4,5 ...
    python scripts/pipeline_check/demo.py pictures DIR --out OUT
"""

from __future__ import annotations

import argparse
import io
import os
import sys
from pathlib import Path

from PIL import Image

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scan_look"))
import realguard  # noqa: E402

from scorista.service.app import Service  # noqa: E402
from scorista.service.project import Project  # noqa: E402


def png_bytes(image: Image.Image) -> bytes:
    buf = io.BytesIO()
    image.save(buf, "PNG")
    return buf.getvalue()


def project(args) -> None:
    from scorista.pipeline.read import Models

    images = []
    for path in args.images or []:
        images.append((Path(path).name, Image.open(path).convert("L")))
    if args.real:
        pages = realguard.manifest(Path(os.environ["SCORISTA_DATA"]))
        work, numbers = args.real.split(":")
        for n in numbers.split(","):
            p = pages[(work, int(n))]
            img = realguard.read_real(p.full, pages, lambda f: Image.open(f).convert("L"))
            images.append((f"{work} page {n}", img))
    service = Service(
        Project(args.dir, title=args.dir.name), Models(args.layout_weights, args.reader_weights)
    )
    for name, image in images:
        answer = service.add_pages(png_bytes(image), "image/png", name)
        job = service.jobs.wait(answer["job"]["id"], timeout=1800)
        print(name, job["state"], job["seconds"], job["result"] or job["error"], flush=True)


def pictures(args) -> None:
    from scorista import formats
    from scorista.generator.render import load, make_toolkit, rasterise, render_page

    service = Service(Project(args.dir), None)
    xml = service.musicxml()
    args.out.mkdir(parents=True, exist_ok=True)
    path = args.out / f"{args.dir.name}.musicxml"
    path.write_text(xml)
    first = service.project.pages()[0]["id"]
    layout = formats.load(args.dir / "pages" / first / "layout.json")
    system = layout["systems"][0]
    staff = system["staves"][0]
    bars = sum(c["staff"] == staff["id"] for c in layout["cells"])
    tk = make_toolkit("Leipzig", {"breaks": "none", "adjustPageHeight": True})
    load(tk, path)
    tk.select({"measureRange": f"1-{bars}"})
    tk.redoLayout()
    svg, zoom = render_page(tk, 1)
    engraved = rasterise(svg, zoom).convert("L")
    xs = [p[0] for st in system["staves"] for p in st["lines"][0]]
    ys = [p[1] for st in system["staves"] for line in st["lines"] for p in line]
    s = staff["staff_space"]
    with Image.open(args.dir / "pages" / first / "page.png") as im:
        scan = im.convert("L").crop(
            (
                max(0, int(min(xs) - 6 * s)),
                max(0, int(min(ys) - 6 * s)),
                int(max(xs) + 2 * s),
                int(max(ys) + 6 * s),
            )
        )
    width = max(scan.width, 1600)
    scan = scan.resize((width, round(scan.height * width / scan.width)))
    engraved = engraved.resize((width, round(engraved.height * width / engraved.width)))
    out = Image.new("L", (width, scan.height + engraved.height + 20), 255)
    out.paste(scan, (0, 0))
    out.paste(engraved, (0, scan.height + 20))
    out.save(args.out / f"{args.dir.name}.png")
    print(path, args.out / f"{args.dir.name}.png", f"{bars} bars in the first system")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="step", required=True)
    p = sub.add_parser("project")
    p.add_argument("dir", type=Path)
    p.add_argument("--images", nargs="*")
    p.add_argument("--real", help="work:page,page,... of the real validation pages")
    p.add_argument("--layout-weights", required=True)
    p.add_argument("--reader-weights", required=True)
    q = sub.add_parser("pictures")
    q.add_argument("dir", type=Path)
    q.add_argument("--out", required=True, type=Path)
    args = ap.parse_args(argv)
    project(args) if args.step == "project" else pictures(args)
    return 0


if __name__ == "__main__":
    sys.exit(main())

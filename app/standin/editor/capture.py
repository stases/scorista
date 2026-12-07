"""Record fixed editor responses from a local project made from our rendered pages."""

import argparse
import json
from pathlib import Path
from shutil import copyfile

from scorista.service.app import Service
from scorista.service.project import Project


def capture(project, dest):
    svc = Service(Project(project), None)
    try:
        doc = svc.editor_document()
        snap = svc.snapshot()
        bars, pages = [], {}
        dest.mkdir(exist_ok=True, parents=True)
        for page, files in snap.effective.items():
            layout = files["layout"]
            pages[page] = dict(
                staves={s["id"]: s["lines"] for sy in layout["systems"] for s in sy["staves"]},
                edges={b["id"]: b for sy in layout["systems"] for b in sy["barlines"]},
                cells={c["id"]: [c["left"], c["right"]] for c in layout["cells"]},
                marks=[
                    {k: m[k] for k in ("id", "cls", "box", "by", "cell")}
                    for m in files["symbols"]["marks"]
                ],
            )
            copyfile(svc.project.folder(page) / "page.png", dest / f"{page}.png")
        for part, idx in sorted({(c["part"], c["bar"]) for c in doc["cells"]}):
            bar = svc.editor_bar(part, idx, 0)
            changes = [
                m for m in snap.stitched()["measures"] if m["part"] == part and m["bar"] > idx
            ]
            bar["next_change"] = {
                k: next(
                    (m["bar"] for m in changes if any(c["kind"] == k for c in m["changes"])), None
                )
                for k in ("clef", "key", "time")
            }
            bars.append(bar)
        (dest / "reading.json").write_text(
            json.dumps(
                dict(doc=doc, bars=bars, pages=pages), separators=(",", ":"), ensure_ascii=False
            )
        )
        print(project.name, len(doc["parts"]), len(bars), flush=True)
    finally:
        svc.project.close()


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("project", type=Path)
    args.add_argument("dest", type=Path)
    p = args.parse_args()
    capture(p.project, p.dest)

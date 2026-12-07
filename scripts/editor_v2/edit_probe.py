"""Time actual service saves of single gestures, using disposable one-page validation projects."""

from __future__ import annotations

import json
import os
import sys
import tempfile
from copy import deepcopy
from io import BytesIO
from pathlib import Path

from measure import MODELS, name, realguard, run_folder, sample_ms
from PIL import Image

from scorista import infer
from scorista.formats.geometry import LayoutIndex
from scorista.pipeline import edit
from scorista.pipeline.read import page_file
from scorista.service.app import Service
from scorista.service.project import Project, new_page_entry


def move_edges(layout, cid, both):
    result = deepcopy(layout)
    idx = LayoutIndex(result)
    cell = idx.cells[cid]
    for b in (cell["left"], cell["right"]) if both else (cell["right"],):
        for crossing in idx.barlines[b]["crossings"]:
            if not both or crossing["staff"] == cell["staff"]:
                crossing["x"] = round(
                    crossing["x"] + 0.25 * idx.staves[crossing["staff"]]["staff_space"], 2
                )
    return result


def probe(service, layout, symbols):
    pid = "0001"
    idx = LayoutIndex(layout)
    cell = next(
        c
        for c in idx.cells.values()
        if c["left"]
        and c["right"]
        and idx.barlines[c["left"]]["kind"] == "single"
        and idx.barlines[c["right"]]["kind"] == "single"
    )
    cid, sid = cell["id"], cell["staff"]
    st = idx.staves[sid]
    new_marks = deepcopy(symbols)
    m = next(m for m in new_marks["marks"] if m["cls"].startswith("notehead.") and m["cell"])
    m["position"] += 1
    lines = deepcopy(layout)
    for line in LayoutIndex(lines).staves[sid]["lines"]:
        for xy in line:
            xy[1] = round(xy[1] + 0.25 * st["staff_space"], 2)

    def layout_edit(body):
        reply = service.put_layout(pid, body)
        if "job" in reply:
            job = service.jobs.wait(reply["job"]["id"])
            if job["state"] != "done":
                raise ValueError(job["error"])
            return job["result"]
        return reply

    rows = []
    service._pixels(pid)
    for label, fn, args in (
        ("oneMark", service.put_symbols, (pid, new_marks)),
        ("barBox", layout_edit, (move_edges(layout, cid, True),)),
        ("barline", layout_edit, (move_edges(layout, cid, False),)),
        ("refitLines", layout_edit, (lines,)),
    ):
        ms, reply = sample_ms(fn, *args)
        if not reply.get("assembled") or not reply["edit"]:
            raise ValueError(reply.get("note") or "gesture produced no edit")
        stages = service.stage(pid, "layout"), service.stage(pid, "symbols")
        changed = edit.cells_changed(layout, stages[0], symbols, stages[1])
        rows.append(dict(op=label, ms=ms, reread=reply.get("reread", []), changed=len(changed)))
        service.undo(reply["edit"])
        if service.stage(pid, "symbols") != symbols or service.stage(pid, "layout") != layout:
            raise ValueError(f"{label} undo failed")
    return rows


def main():
    data = Path(os.environ["SCORISTA_DATA"])
    root = run_folder(data, sys.argv[1])
    models = infer.load(data / "models" / MODELS, provider="cpu", threads=8)
    pages = realguard.manifest(data)
    rows = []
    for work in sorted(realguard.ALLOWED.values()):
        for number in (1, 8, 16):
            p = pages[work, number]
            data_row = json.loads((root / (name(p) + ".json")).read_text())
            layout, events, _, symbols = data_row["stages"]
            png = realguard.read_real(p.full, pages, lambda f: Path(f).read_bytes())
            with Image.open(BytesIO(png)) as image:
                page = page_file(layout["page"], image.size, number)
            with tempfile.TemporaryDirectory(dir=root) as temp:
                project = Project(Path(temp) / "gestures")
                project.ensure()
                files = {
                    "page.json": page,
                    "layout.json": layout,
                    "symbols.json": symbols,
                    "events.json": events,
                }
                project.stage_page("benchmark", "0001", files, png)
                project.add_pages("benchmark", [new_page_entry("0001", [])])
                result = probe(Service(project, models), layout, symbols)
                rows.extend(dict(r, page=name(p)) for r in result)
                print(name(p), result, flush=True)
                project.close()
    (root / "edit-times.json").write_text(json.dumps(rows))


if __name__ == "__main__":
    main()

"""Read the acceptance projects once with the app's models, into the job's private scratch."""

import json
import os
import sys
from pathlib import Path
from xml.etree import ElementTree as ET

from scorista.export import musicxml
from scorista.service.__main__ import load_models
from scorista.service.app import Service
from scorista.service.project import Project

ROOT = Path(__file__).resolve().parents[3]


def project(root, name, models, inputs):
    p = Project(root / name, name)
    try:
        service = Service(p, models)
        for filename, image in inputs:
            mime = "application/pdf" if filename.endswith(".pdf") else "image/png"
            job = service.add_pages(image, mime, filename)["job"]
            result = service.jobs.wait(job["id"], timeout=300)
            if result["state"] != "done" or result["result"]["not_read"]:
                raise RuntimeError(f"{name}: {result.get('error') or result['result']}")
        print(f"Prepared {name}: {len(p.pages())} pages", flush=True)
    finally:
        p.close()


def main(out):
    data = Path(os.environ["SCORISTA_DATA"])
    if not out.resolve().is_relative_to(Path(os.environ["TMPDIR"]).resolve()):
        raise ValueError("Acceptance material belongs in the job temporary directory")
    out.mkdir()
    models = load_models(Path(os.environ["E2E_MODELS"]))
    if not getattr(models, "label_reader", None):
        raise RuntimeError("The app models must include the latin-v5 part-name reader")
    trio = ROOT / "tests/data/fixtures/trio"
    render = data / "tmp/orch/rendered/a4"
    orch = render / "beethoven21_1/clean"
    hidden = render / "beethoven21_1h/clean"
    refs = out / "reference"
    refs.mkdir()
    for name, folder, count in [("trio", trio, 6), ("orchestra", orch, 4)]:
        xml = ET.fromstring(musicxml(json.loads((folder / "score.json").read_bytes())))
        for part in xml.findall("part"):
            for measure in part.findall("measure")[count:]:
                part.remove(measure)
        ET.ElementTree(xml).write(refs / f"{name}.musicxml", encoding="utf-8")
        project(out, name, models, [("page.png", (folder / "pages/0001/page.png").read_bytes())])
    sys.path.insert(0, str(ROOT / "scripts/scan_look"))
    import realguard

    pages = realguard.manifest(data)
    quartet = pages["Haydn_Op76No2", 1]
    image = realguard.read_real(quartet.full, pages, lambda filename: Path(filename).read_bytes())
    project(out, "quartet", models, [("page.png", image)])
    project(
        out,
        "hidden",
        models,
        [
            ("page.png", (folder / f"pages/{n:04d}/page.png").read_bytes())
            for folder, n in [(orch, 1), (hidden, 2), (hidden, 3)]
        ],
    )
    parts = json.loads((orch / "score.json").read_bytes())["parts"]
    part_names = {p["id"]: p["name"] for p in parts}
    rows = []
    for folder, n in [(orch, 1), (hidden, 2), (hidden, 3)]:
        layout = json.loads((folder / f"pages/{n:04d}/layout.json").read_bytes())
        rows.append(
            [
                [part_names[staff["part"]] for staff in system["staves"]]
                for system in layout["systems"]
            ]
        )
    (refs / "rows.json").write_text(json.dumps(rows))
    # The validation set keeps printed pages 1, 3 and 5, in this order in the app.
    haydn = render / "haydn104_1/clean"
    inputs = []
    staff_parts = []
    bar_indices = set()
    for printed in ("0001", "0003", "0005"):
        page = haydn / "pages" / printed
        inputs.append((f"{printed}.png", (page / "page.png").read_bytes()))
        layout = json.loads((page / "layout.json").read_bytes())
        staff_parts.append([[s["part"] for s in sys["staves"]] for sys in layout["systems"]])
        for cell in layout["cells"]:
            bar = cell["bar"]
            bar_indices.update(range(bar["index"], bar["index"] + bar["count"]))
    project(out, "haydn104", models, inputs)
    (refs / "haydn104-rows.json").write_text(json.dumps(staff_parts))
    xml = ET.fromstring(musicxml(json.loads((haydn / "score.json").read_bytes())))
    for part in xml.findall("part"):
        for i, measure in enumerate(part.findall("measure")):
            if i not in bar_indices:
                part.remove(measure)
    ET.ElementTree(xml).write(refs / "haydn104.musicxml", encoding="utf-8")
    for name in ("page.png", "pages.pdf", "title-and-music.pdf", "orchestra.png"):
        project(out, name, models, [(name, (ROOT / "packaging/smoke" / name).read_bytes())])


if __name__ == "__main__":
    main(Path(sys.argv[1]))

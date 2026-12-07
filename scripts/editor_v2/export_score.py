"""Time the score builder, writer and service export on the first 40 pages of IMSLP407265."""

from __future__ import annotations

import hashlib
import http.client
import json
import os
import secrets
import subprocess
import sys
import tempfile
from pathlib import Path
from threading import Thread

from measure import MODELS, name, realguard, rss_mib, run_folder, sample_ms

from scorista import formats, infer
from scorista.export import musicxml
from scorista.service.app import Service
from scorista.service.project import Project, new_page_entry
from scorista.service.server import make_server
from scorista.stitch import build_score


def download(service, destination):
    token = secrets.token_hex()
    with make_server(service, 0, token=token) as server:
        worker = Thread(target=server.serve_forever)
        worker.start()
        connection = http.client.HTTPConnection(*server.server_address, timeout=60)
        try:

            def save():
                connection.request("GET", "/musicxml", headers={"X-Scorista-Token": token})
                response = connection.getresponse()
                if response.status != 200:
                    raise RuntimeError(f"export returned {response.status}")
                destination.write_bytes(response.read())

            ms, _ = sample_ms(save)
        finally:
            connection.close()
            server.shutdown()
            worker.join()
    return ms, destination.read_text()


def bench(project_dir, mode):
    data = Path(os.environ["SCORISTA_DATA"])
    models = infer.load(data / "models" / MODELS, provider="cpu", threads=8)
    project = Project(project_dir)
    service = Service(project, models)
    stats = {"mode": mode, "loaded_mib": rss_mib()}
    if mode == "download":
        stats["download_ms"], xml = download(service, project_dir.parent / "result.musicxml")
    elif mode == "service":
        stats["service_ms"], xml = sample_ms(service.musicxml)
    else:
        pages = [
            tuple(
                project.file(p["id"], f)
                for f in ("layout.json", "events.json", "text.json", "symbols.json")
            )
            for p in project.pages()
        ]
        stats["stages_mib"] = rss_mib()
        stats["stitch_ms"], score = sample_ms(build_score, pages)
        stats["after_stitch_mib"] = rss_mib()
        stats["write_ms"], xml = sample_ms(musicxml, score)
        stats["bars"] = len(score["bars"])
    stats.update(
        mib=rss_mib(), xml_bytes=len(xml.encode()), sha256=hashlib.sha256(xml.encode()).hexdigest()
    )
    print(json.dumps(stats))
    project.close()


def main():
    if len(sys.argv) == 3 and sys.argv[2] in ("core", "service", "download"):
        bench(Path(sys.argv[1]), sys.argv[2])
        return
    download_only = sys.argv[2:] == ["--download-only"]
    if len(sys.argv) != 2 and not download_only:
        raise SystemExit("usage: export_score.py RUN [--download-only]")
    modes = ("download",) if download_only else ("core", "service", "download")
    data = Path(os.environ["SCORISTA_DATA"])
    root = run_folder(data, sys.argv[1])
    manifest = realguard.manifest(data)
    pages = [manifest[realguard.ALLOWED["IMSLP407265"], n] for n in range(1, 41)]
    with tempfile.TemporaryDirectory(dir=root) as temp:
        dest = Path(temp) / "export"
        project = Project(dest)
        project.ensure()
        entries = []
        for i, p in enumerate(pages, 1):
            stages = json.loads((root / (name(p) + ".json")).read_text())["stages"]
            pid = f"{i:04d}"
            page = project.staging("bench") / pid
            page.mkdir(parents=True)
            for filename, stage in zip(
                ("layout", "events", "text", "symbols"), stages, strict=True
            ):
                if stage is not None:
                    formats.dump(stage, page / (filename + ".json"))
            entries.append(new_page_entry(pid, []))
        project.add_pages("bench", entries)
        project.close()
        rows = []
        for _ in range(3):
            for mode in modes:
                line = subprocess.check_output(
                    [sys.executable, __file__, str(dest), mode], text=True
                )
                rows.append(json.loads(line))
                print(line.strip(), flush=True)
        if len({r["sha256"] for r in rows}) != 1:
            raise ValueError("the exports differ")
        filename = "download-times.json" if download_only else "export-times.json"
        if download_only:
            previous = json.loads((root / "export-times.json").read_text())
            if rows[0]["sha256"] != previous[0]["sha256"]:
                raise ValueError("the downloaded XML differs from the engine output")
        (root / filename).write_text(json.dumps(rows))


if __name__ == "__main__":
    main()

"""Speed, memory and size of a models folder on ONNX Runtime's CPU provider, and the smaller
variants of its files.

    python scripts/export_models/speed.py time --models DIR --threads N --out FILE [--pages K]
    python scripts/export_models/speed.py variants --models DIR --out ROOT

`time` reads K pages of the parity set (scripts/export_models/parity.py, every fourth page, real
and rendered alternating) with `scorista.pipeline.read_page` and writes per page the seconds of
the whole read and of the two models' calls, and the process's memory peak (models loaded, all
pages read). Run it in a job with N CPUs, so that N cores is what the page gets.

`variants` writes three models folders under ROOT, each with its manifest: `fp16w` (weights
stored as FP16 and cast to FP32 when the session starts: half the size, FP32 arithmetic), `fp16`
(FP16 arithmetic, inputs and outputs FP32; onnxruntime.transformers.float16) and `int8`
(dynamic 8-bit quantisation of the weights; onnxruntime.quantization). Their parity is measured
with parity.py like the FP32 folder.
"""

from __future__ import annotations

import argparse
import json
import resource
import sys
import time
from pathlib import Path

import scorista.infer  # noqa: F401  before onnxruntime: turns its telemetry off

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import parity  # noqa: E402


class Timed:
    def __init__(self, models):
        self.models, self.names, self.seconds = models, models.names, {"layout": 0.0, "reader": 0.0}

    def detect_layout(self, gray, space=None):
        t = time.perf_counter()
        out = self.models.detect_layout(gray, space=space)
        self.seconds["layout"] += time.perf_counter() - t
        return out

    def read(self, gray, staves):
        t = time.perf_counter()
        out = self.models.read(gray, staves)
        self.seconds["reader"] += time.perf_counter() - t
        return out


def peak_mb() -> float:
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024  # Linux: kB


def time_pages(args) -> None:
    import cv2

    from scorista import infer
    from scorista.pipeline.read import read_page

    cv2.setNumThreads(args.threads)
    if args.batch:
        infer.BATCH = args.batch
    before = peak_mb()
    models = infer.load(args.models, threads=args.threads)
    loaded = peak_mb()
    pages = parity.pages()
    real, rendered = pages[:20], pages[20:]
    chosen = [p for pair in zip(real[::4], rendered[::4], strict=True) for p in pair][: args.pages]
    rows = []
    for name, page_id, number, open_page in chosen:
        gray = open_page()
        timed = Timed(models)
        t = time.perf_counter()
        files = read_page(gray, timed, page_id, number)
        rows.append(
            {
                "page": name,
                "size": list(gray.size),
                "staves": sum(len(s["staves"]) for s in files["layout.json"]["systems"]),
                "seconds": round(time.perf_counter() - t, 3),
                **{k: round(v, 3) for k, v in timed.seconds.items()},
                "peak_mb": round(peak_mb(), 1),
            }
        )
        print(json.dumps(rows[-1]), flush=True)
    sizes = {p.name: p.stat().st_size for p in Path(args.models).glob("*.onnx")}
    result = {
        "models": Path(args.models).name,
        "threads": args.threads,
        "batch": infer.BATCH,
        "peak_mb": {"start": round(before, 1), "loaded": round(loaded, 1), "end": peak_mb()},
        "bytes": sizes,
        "pages": rows,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=1) + "\n")


def fp16_weights(model):
    """Every FP32 initializer stored as FP16, with a Cast back to FP32 in front of the graph."""
    import numpy as np
    from onnx import TensorProto, helper, numpy_helper

    casts, keep = [], []
    for init in model.graph.initializer:
        if init.data_type != TensorProto.FLOAT:
            keep.append(init)
            continue
        half = numpy_helper.from_array(numpy_helper.to_array(init).astype(np.float16))
        half.name = init.name + "_fp16"
        keep.append(half)
        casts.append(helper.make_node("Cast", [half.name], [init.name], to=TensorProto.FLOAT))
    del model.graph.initializer[:]
    model.graph.initializer.extend(keep)
    nodes = casts + list(model.graph.node)
    del model.graph.node[:]
    model.graph.node.extend(nodes)
    return model


def variants(args) -> None:
    import onnx
    from onnxruntime.quantization import quantize_dynamic
    from onnxruntime.transformers import float16

    from scorista import infer

    manifest = infer.read_manifest(args.models)
    for name in ("fp16w", "fp16", "int8"):
        out = args.out / name
        if out.exists():
            raise FileExistsError(out)
        out.mkdir(parents=True)
        m2 = json.loads(json.dumps(manifest))
        for kind in ("layout", "reader"):
            src, dst = args.models / manifest[kind]["file"], out / manifest[kind]["file"]
            model = onnx.load(src)
            meta = {p.key: p.value for p in model.metadata_props}
            if name == "fp16w":
                onnx.save(fp16_weights(model), dst)
            elif name == "fp16":
                onnx.save(float16.convert_float_to_float16(model, keep_io_types=True), dst)
            else:
                quantize_dynamic(src, dst)
                q = onnx.load(dst)
                del q.metadata_props[:]
                for k, v in meta.items():
                    q.metadata_props.add(key=k, value=v)
                onnx.save(q, dst)
            m2[kind]["sha256"] = infer.sha256(dst)
            m2[kind]["variant"] = name
        (out / infer.MANIFEST).write_text(json.dumps(m2, indent=1) + "\n")
        infer.load(out, threads=2)  # loads and checks
        print(out, {p.name: p.stat().st_size for p in out.glob("*.onnx")}, flush=True)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="step", required=True)
    t = sub.add_parser("time")
    t.add_argument("--models", required=True, type=Path)
    t.add_argument("--threads", required=True, type=int)
    t.add_argument("--pages", type=int, default=10)
    t.add_argument("--batch", type=int, help="reader windows per call (default: infer.BATCH)")
    t.add_argument("--out", required=True, type=Path)
    v = sub.add_parser("variants")
    v.add_argument("--models", required=True, type=Path)
    v.add_argument("--out", required=True, type=Path)
    args = ap.parse_args(argv)
    time_pages(args) if args.step == "time" else variants(args)
    return 0


if __name__ == "__main__":
    sys.exit(main())

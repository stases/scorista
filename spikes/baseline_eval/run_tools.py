"""Run one OMR tool over every image of the test set and record output path and wall time.

Layout expected under --data:  scan/<id>.png  render/<id>.png  degraded/<id>.jpg  gt/<id>.musicxml
Writes <runs>/<tool>/<condition>/<id>.<ext> (a copy of the input), the tool's MusicXML, a log, and appends
tool, condition, id, gt, pred, seconds  to <runs>/runs.tsv (pred is "-" when no MusicXML was produced).

Usage:
  python -I run_tools.py --tool homr  --exe <venv>/bin/homr  --data <dir> --runs <dir> [--only scan,render]
  python -I run_tools.py --tool oemer --exe <venv>/bin/oemer --data <dir> --runs <dir>
  python -I run_tools.py --tool copisteria --exe <venv>/bin/python --data <dir> --runs <dir>
"""
import argparse
import glob
import os
import shutil
import subprocess
import time

CONDITIONS = {"scan": "png", "render": "png", "degraded": "jpg"}


def command(tool, exe, img, outdir):
    if tool == "homr":
        return [exe, img]                       # writes <img stem>.musicxml next to the image
    if tool == "oemer":
        return [exe, img, "-o", outdir]         # writes <stem>.musicxml in outdir; no --save-cache (pickle)
    if tool == "copisteria":
        return [exe, "-m", "copisteria.pipeline", img, "--out", outdir]
    raise SystemExit(f"unknown tool {tool}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tool", required=True)
    ap.add_argument("--exe", required=True)
    ap.add_argument("--data", required=True)
    ap.add_argument("--runs", required=True)
    ap.add_argument("--only", default="scan,render,degraded")
    ap.add_argument("--ids", default="")
    ap.add_argument("--timeout", type=int, default=900)
    a = ap.parse_args()
    tsv = os.path.join(a.runs, "runs.tsv")
    for cond in a.only.split(","):
        ext = CONDITIONS[cond]
        for src in sorted(glob.glob(os.path.join(a.data, cond, f"*.{ext}"))):
            sid = os.path.splitext(os.path.basename(src))[0]
            if a.ids and sid not in a.ids.split(","):
                continue
            outdir = os.path.join(a.runs, a.tool, cond)
            os.makedirs(outdir, exist_ok=True)
            img = os.path.join(outdir, os.path.basename(src))
            shutil.copyfile(src, img)
            t = time.time()
            try:
                p = subprocess.run(command(a.tool, a.exe, img, outdir), cwd=outdir, capture_output=True,
                                   text=True, timeout=a.timeout)
                rc, log = p.returncode, p.stdout + "\n----stderr----\n" + p.stderr
            except subprocess.TimeoutExpired as e:
                rc, log = "timeout", f"timeout after {a.timeout}s\n{e.stdout or ''}\n{e.stderr or ''}"
            secs = time.time() - t
            with open(os.path.join(outdir, f"{sid}.log"), "w") as f:
                f.write(f"returncode={rc}\n{log}")
            pred = os.path.join(outdir, f"{sid}.musicxml")
            ok = os.path.exists(pred) and os.path.getsize(pred) > 0
            gt = os.path.join(a.data, "gt", f"{sid}.musicxml")
            with open(tsv, "a") as f:
                f.write("\t".join([a.tool, cond, sid, gt, pred if ok else "-", f"{secs:.1f}"]) + "\n")
            print(a.tool, cond, sid, "ok" if ok else f"NO OUTPUT (rc={rc})", f"{secs:.1f}s", flush=True)


if __name__ == "__main__":
    main()

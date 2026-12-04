"""Send one page image to a Claude model through the headless Claude Code CLI
(stream-json input, so the image goes in as a native image content block, no tools).

usage: python -I query_vlm.py <claude_binary> <model> <prompt_id> <page.png> <out.json> [run_tag]
Writes the raw result (text, usage, cost, latency) plus the parsed JSON prediction.
"""
import base64, json, re, subprocess, sys, tempfile, time
from PIL import Image

SYSTEM = "You are a precise document-layout analysis engine. Answer with JSON only."

PROMPTS = {
    # A: full measure boxes, system-spanning
    "measures": (
        "This is a page of engraved sheet music. The image is {W} pixels wide and {H} pixels tall; "
        "the origin (0,0) is the top-left corner, x grows to the right, y grows downward.\n"
        "Find every measure (bar) on the page. A system is a group of staves played together "
        "(joined by a bracket/brace or a common barline at the left). For each system, give each "
        "measure as one bounding box spanning all staves of that system: x0 = the barline (or the "
        "system start) on the left, x1 = the barline on the right, y0 = top line of the top staff, "
        "y1 = bottom line of the bottom staff. Use integer pixel coordinates of this image.\n"
        "Return JSON only, no prose, in this form:\n"
        '{{"systems": [{{"box": [x0,y0,x1,y1], "n_staves": int, "measures": [[x0,y0,x1,y1], ...]}}, ...], '
        '"title": str|null, "instruments": [str]}}'
    ),
    # B: easier formulation: system boxes + barline x positions
    "barlines": (
        "This is a page of engraved sheet music. The image is {W} pixels wide and {H} pixels tall; "
        "the origin (0,0) is the top-left corner, x grows to the right, y grows downward.\n"
        "List the systems from top to bottom. A system is a group of staves played together "
        "(joined by a bracket/brace or a common barline at the left). For each system give: its "
        "bounding box (x0 = left end of the staff lines, x1 = right end, y0 = top line of the top "
        "staff, y1 = bottom line of the bottom staff), the number of staves, and the x positions of "
        "every barline that crosses it from left to right, INCLUDING the final barline at the right "
        "end but NOT the line at the very start of the system. So the number of barlines equals the "
        "number of measures in that system. Use integer pixel coordinates of this image.\n"
        "Return JSON only, no prose, in this form:\n"
        '{{"systems": [{{"box": [x0,y0,x1,y1], "n_staves": int, "barlines_x": [int, ...]}}, ...], '
        '"title": str|null, "instruments": [str]}}'
    ),
    # C: one system crop (from the classical system detector) -> barline x positions in the crop
    "crop": (
        "This image is a crop showing ONE system of engraved sheet music (one or more staves played "
        "together). The image is {W} pixels wide and {H} pixels tall; origin top-left.\n"
        "Give the x pixel position of every barline in this system from left to right, INCLUDING the "
        "final barline at the right end but NOT the line at the very start of the system, so the count "
        "equals the number of measures. Also give the number of staves.\n"
        'Return JSON only: {{"n_staves": int, "barlines_x": [int, ...]}}'
    ),
    # A0: like A but without telling the model the image size (tests coordinate-frame drift)
    "measures_nodims": (
        "This is a page of engraved sheet music. Find every measure (bar) on the page. A system is a "
        "group of staves played together. For each system, give each measure as one bounding box "
        "spanning all staves of that system (left barline to right barline, top line of the top staff "
        "to bottom line of the bottom staff), in pixel coordinates of the image, origin top-left.\n"
        "Return JSON only, no prose, in this form:\n"
        '{"systems": [{"box": [x0,y0,x1,y1], "n_staves": int, "measures": [[x0,y0,x1,y1], ...]}, ...], '
        '"title": str|null, "instruments": [str]}'
    ),
}


def parse_json(text):
    """Last complete JSON object in the reply (models sometimes correct themselves mid-answer)."""
    dec, found, i = json.JSONDecoder(), None, 0
    while True:
        i = text.find("{", i)
        if i < 0:
            return found
        try:
            obj, end = dec.raw_decode(text, i)
            found, i = obj, end
        except json.JSONDecodeError:
            i += 1


def main(binary, model, pid, png, out, tag="", effort=""):
    W, H = Image.open(png).size
    prompt = PROMPTS[pid].format(W=W, H=H) if "{W}" in PROMPTS[pid] else PROMPTS[pid]
    data = base64.standard_b64encode(open(png, "rb").read()).decode()
    mt = "image/png" if png.endswith(".png") else "image/jpeg"
    msg = {"type": "user", "message": {"role": "user", "content": [
        {"type": "image", "source": {"type": "base64", "media_type": mt, "data": data}},
        {"type": "text", "text": prompt}]}}
    cmd = [binary, "-p", "--model", model, "--input-format", "stream-json", "--output-format", "stream-json",
           "--verbose", "--tools", "", "--system-prompt", SYSTEM, "--strict-mcp-config",
           "--no-session-persistence", "--max-budget-usd", "1.0"]
    if effort:
        cmd += ["--effort", effort]
    t0 = time.time()
    p = subprocess.run(cmd, input=json.dumps(msg) + "\n", capture_output=True, text=True, timeout=900,
                       cwd=tempfile.gettempdir())  # neutral dir: no project CLAUDE.md
    dt = time.time() - t0
    result = None
    for line in p.stdout.splitlines():
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        if ev.get("type") == "result":
            result = ev
    text = (result or {}).get("result", "") or ""
    rec = {"model": model, "prompt": pid, "effort": effort or "default", "page": png, "tag": tag, "img_size": [W, H], "wall_s": dt,
           "returncode": p.returncode, "stderr": p.stderr[-2000:], "text": text,
           "usage": (result or {}).get("usage"), "modelUsage": (result or {}).get("modelUsage"),
           "cost_usd": (result or {}).get("total_cost_usd"), "duration_api_ms": (result or {}).get("duration_api_ms"),
           "is_error": (result or {}).get("is_error"), "pred": parse_json(text)}
    json.dump(rec, open(out, "w"), indent=1)
    print(f"{model} {pid} {png.split('/')[-1]} {tag}: {dt:.1f}s cost={rec['cost_usd']} ok={rec['pred'] is not None}")


if __name__ == "__main__":
    main(*sys.argv[1:])

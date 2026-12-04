# /// script
# requires-python = ">=3.12"
# dependencies = [
#     "numpy==2.5.5",
#     "pillow==13.0.0",
#     "torch==2.15.0",
# ]
# ///
"""Detector-free realism test: can a small classifier tell real patches from rendered ones?

Every page is first brought to one staff space (30 px at full scale, 7 px for the grey 1024 px
pages; bilevel pages are thresholded again after resizing), so the staff-space scale is no
cue. Patches are cut where at least three rows are mostly ink (staff lines), at positions drawn
from a generator seeded by the page, so the variants of one rendered page are sampled at the
same places. One split serves both scales: real pages alternate within each work by page
number, renders alternate by score; half trains, half tests. Two classifiers per render
variant: a four-layer convolutional network (three seeds; mean and spread), and logistic
regression on run-length and tone statistics. For the first seed the network's accuracy also
gets a 95% interval from a bootstrap over test pages (pages, not patches, are the units), and
an accuracy within bins of the patches' ink share. Accuracy near 50% means the two are hard to
tell apart. The variant `clean+bilevel` is the tone control: the clean render without its
antialiasing.

For each variant the test patches the network is surest about are saved as montages.

Real pages are opened only through `realguard` (the manifest of the two validation works),
renders only from the derived render folder.

    python realism.py DERIVED_DIR OUT_DIR
"""

from __future__ import annotations

import json
import os
import sys
import zlib
from pathlib import Path

import numpy as np
import torch
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import realguard  # noqa: E402

FULL = {
    "size": 128,
    "space": 30.0,
    "variants": [
        "clean",
        "clean+bilevel",
        "heavy",
        "scan_full",
        "heavy+scan_full",
        "engraved_full",
        "heavy+engraved_full",
    ],
}
LOW = {
    "size": 40,
    "space": 7.0,
    "variants": [
        "clean+downscale",
        "heavy+downscale",
        "scan_low",
        "engraved_low",
        "heavy+engraved_low",
    ],
}
PER_PAGE = 160


def load(path, opener, space, target, size):
    """Darkness in [0, 1] of the page brought to `target` px per staff space."""
    image = opener(path).convert("L")
    bilevel = len(np.unique(np.asarray(image))) <= 2
    f = target / space
    image = image.resize(
        (max(size, round(image.width * f)), max(size, round(image.height * f))), Image.BILINEAR
    )
    grey = np.asarray(image, np.float32)
    if bilevel:
        grey = np.where(grey < 128, 0, 255).astype(np.float32)
    return 1 - grey / 255


def patches(dark, size, n, seed):
    """Up to n patches with at least three rows that are mostly ink, at positions (as shares
    of the page) drawn from `seed`, so variants of one page are sampled at the same places."""
    h, w = dark.shape
    rowink = dark > 0.5
    rng = np.random.default_rng(seed)
    out = []
    for fy, fx in rng.random((n * 30, 2)):
        y, x = int(fy * (h - size)), int(fx * (w - size))
        if (rowink[y : y + size, x : x + size].mean(axis=1) > 0.5).sum() >= 3:
            out.append(dark[y : y + size, x : x + size])
            if len(out) == n:
                break
    return np.stack(out) if out else np.zeros((0, size, size), np.float32)


def runs(binary: np.ndarray, axis: int, bins: np.ndarray) -> np.ndarray:
    """Normalised histogram of run lengths of True along `axis` for a batch of patches."""
    b = np.moveaxis(binary, axis + 1, -1)
    flat = b.reshape(-1, b.shape[-1])
    pad = np.zeros((flat.shape[0], 1), bool)
    d = np.diff(np.concatenate((pad, flat, pad), axis=1).astype(np.int8), axis=1)
    out = np.zeros((binary.shape[0], len(bins) - 1), np.float32)
    rows_per = flat.shape[0] // binary.shape[0]
    s_r, s_c = np.nonzero(d == 1)
    e_r, e_c = np.nonzero(d == -1)
    lengths = e_c - s_c
    which = s_r // rows_per
    for i in range(binary.shape[0]):
        h, _ = np.histogram(lengths[which == i], bins=bins)
        out[i] = h / max(h.sum(), 1)
    return out


def features(x: np.ndarray) -> np.ndarray:
    ink = x > 0.5
    bins = np.unique(np.round(np.geomspace(1, x.shape[1] + 1, 14)).astype(int))
    grey = ((x > 0.02) & (x < 0.98)).mean(axis=(1, 2))
    edges = np.abs(np.diff(ink, axis=1)).mean(axis=(1, 2)) + np.abs(np.diff(ink, axis=2)).mean(
        axis=(1, 2)
    )
    return np.column_stack(
        [
            ink.mean(axis=(1, 2)),
            grey,
            edges,
            runs(ink, 0, bins),
            runs(ink, 1, bins),
            runs(~ink, 0, bins),
            runs(~ink, 1, bins),
        ]
    ).astype(np.float32)


class Net(torch.nn.Module):
    def __init__(self):
        super().__init__()
        c = torch.nn.Conv2d
        self.body = torch.nn.Sequential(
            c(1, 16, 5, 2, 2),
            torch.nn.ReLU(),
            c(16, 32, 3, 2, 1),
            torch.nn.ReLU(),
            c(32, 64, 3, 2, 1),
            torch.nn.ReLU(),
            c(64, 64, 3, 2, 1),
            torch.nn.ReLU(),
            torch.nn.AdaptiveAvgPool2d(1),
            torch.nn.Flatten(),
            torch.nn.Linear(64, 1),
        )

    def forward(self, x):
        return self.body(x).squeeze(1)


def fit(model, x, y, epochs, lr, device):
    opt = torch.optim.Adam(model.parameters(), lr=lr)
    x, y = torch.as_tensor(x).to(device), torch.as_tensor(y).to(device)
    g = torch.Generator().manual_seed(0)
    for _ in range(epochs):
        for idx in torch.randperm(len(x), generator=g).split(128):
            idx = idx.to(device)
            loss = torch.nn.functional.binary_cross_entropy_with_logits(model(x[idx]), y[idx])
            opt.zero_grad()
            loss.backward()
            opt.step()
    return model


def predict(model, x, device):
    with torch.no_grad():
        return torch.cat(
            [
                torch.sigmoid(model(torch.as_tensor(b).to(device))).cpu()
                for b in np.array_split(x, max(1, len(x) // 256))
            ]
        ).numpy()


def ink_matched(p, y, x, bins=5):
    """Balanced accuracy within bins of the patch's ink share (quantiles of the pooled test
    patches), averaged over bins: how well the classifier does when it cannot use how much
    ink a patch holds."""
    ink = (x > 0.5).mean(axis=(1, 2))
    edges = np.quantile(ink, np.linspace(0, 1, bins + 1))
    which = np.clip(np.searchsorted(edges, ink, side="right") - 1, 0, bins - 1)
    scores = []
    for b in range(bins):
        sel = which == b
        real, fake = sel & (y > 0.5), sel & (y < 0.5)
        if real.sum() >= 20 and fake.sum() >= 20:
            scores.append(((p[real] > 0.5).mean() + (p[fake] <= 0.5).mean()) / 2)
    return float(np.mean(scores)) if scores else float("nan")


def montage(x: np.ndarray, path: Path, cols: int = 8):
    n = len(x)
    rows = -(-n // cols)
    s = x.shape[1]
    canvas = np.ones((rows * (s + 4), cols * (s + 4)), np.float32) * 0.5
    for i, p in enumerate(x):
        r, c = divmod(i, cols)
        canvas[r * (s + 4) : r * (s + 4) + s, c * (s + 4) : c * (s + 4) + s] = 1 - p
    Image.fromarray((canvas * 255).astype(np.uint8)).save(path)


def collect(pages, cfg):
    """(patches, page index per patch) for a list of (key, path, opener, staff space)."""
    xs, ids = [], []
    for i, (key, path, opener, space) in enumerate(pages):
        x = patches(
            load(path, opener, space, cfg["space"], cfg["size"]),
            cfg["size"],
            PER_PAGE,
            zlib.crc32(key.encode()),
        )
        xs.append(x)
        ids.append(np.full(len(x), i))
    return np.concatenate(xs), np.concatenate(ids)


def balance(x, ids, n, rng):
    keep = rng.permutation(len(x))[:n]
    return x[keep], ids[keep]


def bootstrap(p, y, real_ids, fake_ids, reps=1000, seed=0):
    """95% interval of the accuracy when test pages (not patches) are resampled."""
    rng = np.random.default_rng(seed)
    ok = (p > 0.5) == (y > 0.5)
    real_pages, fake_pages = np.unique(real_ids), np.unique(fake_ids)
    by_real = {i: ok[: len(real_ids)][real_ids == i] for i in real_pages}
    by_fake = {i: ok[len(real_ids) :][fake_ids == i] for i in fake_pages}
    accs = []
    for _ in range(reps):
        r = np.concatenate([by_real[i] for i in rng.choice(real_pages, len(real_pages))])
        f = np.concatenate([by_fake[i] for i in rng.choice(fake_pages, len(fake_pages))])
        accs.append((r.mean() + f.mean()) / 2)
    return [float(v) for v in np.percentile(accs, [2.5, 97.5])]


def main():
    derived, out = Path(sys.argv[1]), Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    data = Path(os.environ["SCORISTA_DATA"])
    torch.set_num_threads(int(os.environ.get("SLURM_CPUS_PER_TASK", "4")))
    device = "cuda" if torch.cuda.is_available() else "cpu"
    manifest = realguard.manifest(data)
    renders = data / realguard.RENDERS

    def open_real(path):
        return realguard.read_real(path, manifest, Image.open)

    def open_render(path):
        return Image.open(realguard.check_render(path, renders))

    # one split for both scales: alternate pages within each work
    test_pages = set()
    for work in {w for w, _ in manifest}:
        test_pages |= set(sorted(k for k in manifest if k[0] == work)[1::2])
    results = {}
    for scale, cfg, cache in (("full", FULL, "real_full.npy"), ("low", LOW, "real_low.npy")):
        measured = np.load(derived / cache, allow_pickle=True).item()
        realguard.check_cache(measured.keys(), manifest)  # a stale cache is refused
        real = {"train": [], "test": []}
        for key, page in sorted(manifest.items()):
            path = page.full if scale == "full" else page.low
            space = measured[str(path)]["staff_space_px"]
            part = "test" if key in test_pages else "train"
            real[part].append((f"{key[0]}/{key[1]}", path, open_real, space))
        xr = {part: collect(pages, cfg) for part, pages in real.items()}
        for variant in cfg["variants"]:
            folder = derived / "pages" / variant
            metas = sorted((derived / "pages/labels" / variant).glob("*.json"))
            if not metas:
                continue
            scores = sorted({m.stem.split("_s")[0] for m in metas})
            held = set(scores[1::2])
            fake = {"train": [], "test": []}
            for m in metas:
                space = json.loads(m.read_text())["staff_space_px"]
                part = "test" if m.stem.split("_s")[0] in held else "train"
                fake[part].append((m.stem, folder / f"{m.stem}.png", open_render, space))
            xf = {part: collect(pages, cfg) for part, pages in fake.items()}
            runs_cnn, runs_lr = [], []
            for seed in range(3):
                rng = np.random.default_rng(seed)
                torch.manual_seed(seed)
                n_tr = min(len(xr["train"][0]), len(xf["train"][0]))
                n_te = min(len(xr["test"][0]), len(xf["test"][0]))
                (rtr, _), (ftr, _) = (
                    balance(*xr["train"], n_tr, rng),
                    balance(*xf["train"], n_tr, rng),
                )
                (rte, rid), (fte, fid) = (
                    balance(*xr["test"], n_te, rng),
                    balance(*xf["test"], n_te, rng),
                )
                xtr = np.concatenate((rtr, ftr))
                ytr = np.concatenate((np.ones(n_tr), np.zeros(n_tr))).astype(np.float32)
                xte = np.concatenate((rte, fte))
                yte = np.concatenate((np.ones(n_te), np.zeros(n_te))).astype(np.float32)
                net = fit(Net().to(device), xtr[:, None], ytr, 8, 1e-3, device)
                p = predict(net, xte[:, None], device)
                runs_cnn.append(float(((p > 0.5) == (yte > 0.5)).mean()))
                ftr_, fte_ = features(xtr), features(xte)
                mu, sd = ftr_.mean(0), ftr_.std(0) + 1e-6
                lin = torch.nn.Sequential(torch.nn.Linear(ftr_.shape[1], 1), torch.nn.Flatten(0))
                lin = fit(lin.to(device), (ftr_ - mu) / sd, ytr, 60, 1e-2, device)
                q = predict(lin, (fte_ - mu) / sd, device)
                runs_lr.append(float(((q > 0.5) == (yte > 0.5)).mean()))
                if seed == 0:
                    first = (p, yte, xte, rte, fte, rid, fid, n_te, n_tr)
            p, yte, xte, rte, fte, rid, fid, n_te, n_tr = first
            results[variant] = {
                "cnn_mean": float(np.mean(runs_cnn)),
                "cnn_sd": float(np.std(runs_cnn)),
                "cnn_runs": runs_cnn,
                "cnn_seed0_page_bootstrap_95": bootstrap(p, yte, rid, fid),
                "cnn_seed0_ink_matched": ink_matched(p, yte, xte),
                "logreg_mean": float(np.mean(runs_lr)),
                "logreg_sd": float(np.std(runs_lr)),
                "train": 2 * n_tr,
                "test": 2 * n_te,
                "pages_train": len(fake["train"]),
                "pages_test": len(fake["test"]),
                "real_pages_test": len(real["test"]),
            }
            print(variant, results[variant], flush=True)
            name = variant.replace("+", "_")
            pr, pf = p[:n_te], p[n_te:]
            montage(rte[np.argsort(-pr)[:32]], out / f"{name}_surest_real.png")
            montage(fte[np.argsort(pf)[:32]], out / f"{name}_surest_rendered.png")
            montage(fte[np.argsort(-pf)[:32]], out / f"{name}_rendered_called_real.png")
    (out / "accuracy.json").write_text(json.dumps(results, indent=1))


if __name__ == "__main__":
    main()

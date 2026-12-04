# /// script
# requires-python = ">=3.12"
# dependencies = [
#     "numpy==2.5.5",
#     "pillow==13.0.0",
#     "torch==2.15.0",
# ]
# ///
"""Detector-free realism test: can a small classifier tell real patches from rendered ones?

Patches are cut at the pages' own scale (renders are drawn at the staff space of the scans)
where at least three rows of the patch are mostly ink (staff lines), so both sides show
notation on staves. Accuracy is also given within bins of the patches' ink share, so that how
much ink a patch holds (a matter of content and layout, not of look) cannot be used. Real
pages are split by page (alternate pages of each work), renders by
score (both pages of a score on one side): half train, half test. Two classifiers per render
variant: a four-layer convolutional network, and logistic regression on run-length and tone
statistics of the patch. Test accuracy near 50% means the two are hard to tell apart.

For each variant the test patches the network is surest about (real ones called real, rendered
ones called rendered) are saved as montages, to see what it still uses.

    python realism.py DERIVED_DIR OUT_DIR
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import numpy as np
import torch
from PIL import Image

FULL = {
    "size": 128,
    "variants": [
        "clean",
        "heavy",
        "scan_full",
        "heavy+scan_full",
        "engraved_full",
        "heavy+engraved_full",
    ],
}
LOW = {
    "size": 40,
    "variants": [
        "clean+downscale",
        "heavy+downscale",
        "scan_low",
        "engraved_low",
        "heavy+engraved_low",
    ],
}
PER_PAGE = 160


def patches(path: Path, size: int, n: int, rng) -> np.ndarray:
    """Up to n patches (darkness in [0, 1]) with at least three rows that are mostly ink."""
    dark = 1 - np.asarray(Image.open(path).convert("L"), np.float32) / 255
    h, w = dark.shape
    rowink = dark > 0.5
    out = []
    for _ in range(n * 30):
        y, x = rng.integers(0, h - size), rng.integers(0, w - size)
        p = rowink[y : y + size, x : x + size]
        if (p.mean(axis=1) > 0.5).sum() >= 3:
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


def page_split(paths: list[Path], key) -> tuple[list[Path], list[Path]]:
    groups = sorted({key(p) for p in paths})
    test = set(groups[1::2])
    return [p for p in paths if key(p) not in test], [p for p in paths if key(p) in test]


def pick(a, n, rng):
    return a[rng.permutation(len(a))[:n]]


def collect(paths, size, rng):
    return np.concatenate([patches(p, size, PER_PAGE, rng) for p in paths])


def main():
    derived, out = Path(sys.argv[1]), Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    device = "cuda" if torch.cuda.is_available() else "cpu"
    torch.set_num_threads(int(os.environ.get("SLURM_CPUS_PER_TASK", "4")))
    torch.manual_seed(0)
    real_full = [Path(p) for p in np.load(derived / "real_full.npy", allow_pickle=True).item()]
    real_low = [Path(p) for p in np.load(derived / "real_low.npy", allow_pickle=True).item()]
    results = {}
    for scale, real_paths in (("full", real_full), ("low", real_low)):
        cfg = FULL if scale == "full" else LOW
        size = cfg["size"]
        # real: alternate pages of each work; the work is the parent folder (full pages) or the
        # LEGATO page name (low pages)
        ordered = sorted(real_paths)
        r_train, r_test = ordered[0::2], ordered[1::2]
        rng = np.random.default_rng(0)
        xr_train, xr_test = collect(r_train, size, rng), collect(r_test, size, rng)
        for variant in cfg["variants"]:
            pages = sorted((derived / "pages" / variant).glob("*.png"))
            if not pages:
                continue
            f_train, f_test = page_split(pages, lambda p: p.stem.split("_s")[0])
            xf_train, xf_test = collect(f_train, size, rng), collect(f_test, size, rng)
            n_tr = min(len(xr_train), len(xf_train))
            n_te = min(len(xr_test), len(xf_test))
            xtr = np.concatenate((pick(xr_train, n_tr, rng), pick(xf_train, n_tr, rng)))
            ytr = np.concatenate((np.ones(n_tr), np.zeros(n_tr))).astype(np.float32)
            xte_r, xte_f = pick(xr_test, n_te, rng), pick(xf_test, n_te, rng)
            xte = np.concatenate((xte_r, xte_f))
            yte = np.concatenate((np.ones(n_te), np.zeros(n_te))).astype(np.float32)
            net = fit(Net().to(device), xtr[:, None], ytr, 8, 1e-3, device)
            p = predict(net, xte[:, None], device)
            acc_cnn = float(((p > 0.5) == (yte > 0.5)).mean())
            ftr, fte = features(xtr), features(xte)
            mu, sd = ftr.mean(0), ftr.std(0) + 1e-6
            lin = torch.nn.Sequential(torch.nn.Linear(ftr.shape[1], 1), torch.nn.Flatten(0))
            lin = fit(lin.to(device), (ftr - mu) / sd, ytr, 60, 1e-2, device)
            q = predict(lin, (fte - mu) / sd, device)
            acc_lr = float(((q > 0.5) == (yte > 0.5)).mean())
            results[variant] = {
                "cnn": acc_cnn,
                "logreg": acc_lr,
                "cnn_ink_matched": ink_matched(p, yte, xte),
                "train": 2 * n_tr,
                "test": 2 * n_te,
                "pages_train": len(f_train),
                "pages_test": len(f_test),
            }
            print(variant, results[variant], flush=True)
            name = variant.replace("+", "_")
            pr = p[:n_te]
            pf = p[n_te:]
            montage(xte_r[np.argsort(-pr)[:32]], out / f"{name}_surest_real.png")
            montage(xte_f[np.argsort(pf)[:32]], out / f"{name}_surest_rendered.png")
            montage(xte_f[np.argsort(-pf)[:32]], out / f"{name}_rendered_called_real.png")
    (out / "accuracy.json").write_text(json.dumps(results, indent=1))


if __name__ == "__main__":
    main()

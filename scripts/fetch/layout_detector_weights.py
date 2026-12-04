# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""Fetch the pinned layout_detector_weights release into SCORISTA_DATA."""

from _common import Asset, fetch_assets, run, write_report

DATASET = "layout_detector_weights"
REPO = "v-dvorak/omr-layout-analysis"
TAG = "ola-v1.0"
# SHA-256 values measured on the tagged release assets.
CHECKPOINT = Asset("ola-layout-analysis-1.0-2024-10-10.pt", 52_045_697,
                   "01db42a05b1ed12807f9b309ec119403c8a0959f2ed477dca64ba55ce2b385a2", 198243613)
TRAINING_ARGS = Asset("ola-layout-analysis-1.0-2024-10-10-args.yaml", 1_491,
                      "2ade7f62331d0549322529958f75594f91be503dca756517dfc79c873029d0d7")


def fetch(root):
    assets = fetch_assets(root, REPO, TAG, [CHECKPOINT, TRAINING_ARGS])
    write_report(root, {"dataset": DATASET, **assets, "page_images": 0, "boxes_per_class": {}})


def main():
    run(DATASET, fetch)


if __name__ == "__main__":
    main()

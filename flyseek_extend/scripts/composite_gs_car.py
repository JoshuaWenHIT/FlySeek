#!/usr/bin/env python3
"""Phase C driver: composite the target car onto GS background frames.

Reads the chase trajectories.json, and for each frame composites the oriented
car box at the target world pose into the GS background (rendered by
scripts/sim/render_gs_chase.py). Writes:
  composited/frame_XXXX.png   (car drawn, no bbox)
  annotated/frame_XXXX.png    (car + green bbox, for QA)
  masks/frame_XXXX.png        (instance mask)
  labels.json                 (per-frame bbox + visibility)

If a real background frame is missing it falls back to a gray canvas so the
projection/placement can still be validated (CPU-only) before a GPU render.

Usage:
    python flyseek_extend/scripts/composite_gs_car.py \
        --traj flyseek_extend/output/gs_debug/chase_geom/trajectories.json
"""
from __future__ import annotations

import argparse
import glob
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from flyseek.render.gs_camera import Intrinsics
from flyseek.render.car_compositor import CarModel, composite_car

REPO_ROOT = Path(__file__).resolve().parents[2]
FULL_INTR = "0 PINHOLE 2048 1536 1335.1645731732658 1335.4075753200657 1024.0 768.0"


def find_bg(frames_dir: Path, i: int, size):
    d = frames_dir / f"frame_{i:04d}"
    pngs = sorted(glob.glob(str(d / "*.png")))
    if pngs:
        return Image.open(pngs[-1]).convert("RGB").resize(size), True
    return Image.new("RGB", size, (90, 95, 90)), False


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--traj", required=True)
    ap.add_argument("--render-scale", type=float, default=1.0)
    ap.add_argument("--frames-dir", default=None,
                    help="background frames dir (default <traj>/frames); "
                         "point elsewhere/missing to force a gray canvas")
    ap.add_argument("--out", default=None)
    args = ap.parse_args()

    traj = json.load(open(args.traj))
    car_tr = traj["target_trajectory"]
    uav_tr = traj["uav_trajectory"]
    intr = Intrinsics.from_colmap_str(FULL_INTR).scaled(args.render_scale)
    size = (intr.w, intr.h)

    base = Path(args.traj).parent
    frames_dir = Path(args.frames_dir) if args.frames_dir else base / "frames"
    out = Path(args.out) if args.out else base
    for sub in ("composited", "annotated", "masks"):
        (out / sub).mkdir(parents=True, exist_ok=True)

    labels = []
    real_bg = 0
    for i, (c, u) in enumerate(zip(car_tr, uav_tr)):
        bg, is_real = find_bg(frames_dir, i, size)
        real_bg += int(is_real)
        img, bbox, mask = composite_car(
            bg, u["pos"], u["yaw_input"], u["pitch_deg"],
            c["pos"], c["heading"], intr, CarModel())
        img.save(out / "composited" / f"frame_{i:04d}.png")
        Image.fromarray(mask).save(out / "masks" / f"frame_{i:04d}.png")
        ann = img.copy()
        if bbox:
            ImageDraw.Draw(ann).rectangle(bbox, outline=(0, 255, 0), width=4)
        ann.save(out / "annotated" / f"frame_{i:04d}.png")
        labels.append({
            "frame_idx": i, "t": c["t"],
            "target_pos": c["pos"], "heading": c["heading"],
            "uav_pos": u["pos"], "yaw_input": u["yaw_input"], "pitch_deg": u["pitch_deg"],
            "bbox_xyxy": list(bbox) if bbox else None,
            "visible": bbox is not None,
            "bg_real": is_real,
        })

    (out / "labels.json").write_text(json.dumps(labels, indent=2))
    vis = sum(l["visible"] for l in labels)
    print(f"frames={len(labels)}  car_bbox_present={vis}  real_bg={real_bg}/{len(labels)}")
    print(f"out -> {out}/(composited|annotated|masks), labels.json")


if __name__ == "__main__":
    main()

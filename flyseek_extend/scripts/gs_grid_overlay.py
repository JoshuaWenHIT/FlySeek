#!/usr/bin/env python3
"""Overlay a world-coordinate ground grid onto a rendered nadir tile, so we
can read off road-centerline coordinates (Phase A2 route picking) and sanity
check the gs_camera projection used later for car compositing.

The nadir scan tiles were rendered at drone pose C=(gx,gy,nadir_z),
yaw_input=0, pitch=nadir_pitch, intrinsics = full cameras.bin * render_scale.

Usage:
    python flyseek_extend/scripts/gs_grid_overlay.py \
        --img .../nadir_x+21_y-7/<file>.png --gx 21 --gy -7
"""
from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from flyseek.render.gs_camera import Intrinsics, bridge_extrinsics, project

REPO_ROOT = Path(__file__).resolve().parents[2]
# intrinsics string the scan used (cameras.bin * 0.33)
SCAN_INTR = "0 PINHOLE 676 507 440.60430914717773 440.6844998556217 337.92 253.44"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--img", required=True)
    ap.add_argument("--gx", type=float, required=True, help="tile drone x")
    ap.add_argument("--gy", type=float, required=True, help="tile drone y")
    ap.add_argument("--gz", type=float, default=3.0, help="tile drone z")
    ap.add_argument("--pitch", type=float, default=-89.0)
    ap.add_argument("--ground", type=float, default=-29.0, help="ground plane z")
    ap.add_argument("--xmin", type=float, default=-10.0)
    ap.add_argument("--xmax", type=float, default=45.0)
    ap.add_argument("--ymin", type=float, default=-38.0)
    ap.add_argument("--ymax", type=float, default=25.0)
    ap.add_argument("--step", type=float, default=5.0)
    ap.add_argument("--out", default=None)
    args = ap.parse_args()

    intr = Intrinsics.from_colmap_str(SCAN_INTR)
    R, t = bridge_extrinsics((args.gx, args.gy, args.gz), 0.0, args.pitch)

    im = Image.open(args.img).convert("RGB")
    # tiles may have been thumbnailed by older runs; assume native scan size
    if im.size != (intr.w, intr.h):
        im = im.resize((intr.w, intr.h))
    dr = ImageDraw.Draw(im)

    xs = np.arange(args.xmin, args.xmax + 1e-6, args.step)
    ys = np.arange(args.ymin, args.ymax + 1e-6, args.step)
    grid = np.array([[x, y, args.ground] for x in xs for y in ys])
    uv, z, valid = project(grid, R, t, intr)
    for (x, y, _), (u, v), ok in zip(grid, uv, valid):
        if not ok:
            continue
        dr.ellipse([u - 2, v - 2, u + 2, v + 2], fill=(255, 0, 0))
        if (abs(x) % 10 < 1e-6) and (abs(y) % 10 < 1e-6):
            dr.text((u + 3, v - 6), f"{int(x)},{int(y)}", fill=(255, 255, 0))

    out = Path(args.out) if args.out else REPO_ROOT / "flyseek_extend" / "output" / "gs_debug" / "grid_overlay.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    im.save(out)
    print(f"overlay saved -> {out}  ({int(valid.sum())}/{len(grid)} grid pts in view)")


if __name__ == "__main__":
    main()

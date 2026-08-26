#!/usr/bin/env python3
"""Auto-seed a seg_map landmark .jsonl from a scene PCD by clustering upper
structures (building tops) on an XY grid.

This is a convenience seed so a 3DGS scene can be driven through traj_gen
immediately. OpenFly's intended path for GS scenes is interactive manual
annotation (`scripts/toolchain/seggen_tool.sh <env> manual`); replace/refine
the produced file with that tool for better landmark semantics.

Coordinates are written in PCD frame (X=..Y=..Z=..) exactly as traj_gen's
parseObject expects; they are multiplied by pcd_scale_ratio at load time.

Example:
    python scripts/toolchain/gen_gs_seg_from_pcd.py \
        --pcd scene_data/pcd_map/env_gs_urban_dense.pcd \
        --out scene_data/seg_map/env_gs_urban_dense.jsonl \
        --z_min -15 --grid 8 --min_pts 30
"""
import argparse
import json
import struct

import numpy as np


def read_pcd_xyz(path):
    with open(path, "rb") as f:
        n = 0
        data_is_binary = True
        while True:
            line = f.readline().decode("ascii", "ignore").strip()
            if line.startswith("POINTS"):
                n = int(line.split()[1])
            elif line.startswith("DATA"):
                data_is_binary = line.split()[1] == "binary"
                break
        if data_is_binary:
            buf = f.read(12 * n)
            pts = np.frombuffer(buf, dtype="<f4").reshape(-1, 3).copy()
        else:
            pts = np.array(
                [list(map(float, f.readline().split()[:3])) for _ in range(n)],
                dtype=np.float32,
            )
    return pts


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pcd", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--z_min", type=float, default=-15.0,
                    help="only points above this z count as upper structures")
    ap.add_argument("--grid", type=float, default=8.0, help="xy grid size (m)")
    ap.add_argument("--min_pts", type=int, default=30,
                    help="min points in a cell to emit a landmark")
    args = ap.parse_args()

    pts = read_pcd_xyz(args.pcd)
    hi = pts[pts[:, 2] > args.z_min]
    if len(hi) == 0:
        raise SystemExit("no points above z_min; lower --z_min")

    keys = np.floor(hi[:, :2] / args.grid).astype(np.int64)
    cells = {}
    for k, p in zip(map(tuple, keys), hi):
        cells.setdefault(k, []).append(p)

    landmarks = []
    for k, plist in cells.items():
        arr = np.array(plist)
        if len(arr) < args.min_pts:
            continue
        cx, cy = arr[:, 0].mean(), arr[:, 1].mean()
        cz = np.percentile(arr[:, 2], 90)  # near the top of the structure
        landmarks.append((cx, cy, cz))

    with open(args.out, "w") as f:
        for cx, cy, cz in landmarks:
            obj = {
                "type": "building",
                "color": "auto",
                "size": "auto",
                "shape": "auto",
                "feature": "auto-seeded from pcd; refine via manual seggen",
                "filename": f"X={cx}Y={cy}Z={cz}.png",
            }
            f.write(json.dumps(obj) + "\n")
    print(f"emitted {len(landmarks)} landmarks -> {args.out}")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Overlay a labelled world-coordinate ground grid on an already-rendered GS
frame, so the real road can be read off in world (x, y) and the car route /
ground z re-traced to match the *rendered* surface (not the sparse PCD).

No GPU/viewer needed: reuses frames produced by render_gs_chase.py and the
exact per-frame camera pose stored in trajectories.json, projected with the
validated gs_camera model.

Usage:
    PYTHONPATH=flyseek_extend python flyseek_extend/scripts/gs_ground_grid_overlay.py \
        --traj flyseek_extend/output/gs_debug/chase_geom/trajectories.json \
        --frames 0 8 16 --z -15.5 --step 4
"""
from __future__ import annotations

import argparse
import glob
import json
import os

import numpy as np
from PIL import Image, ImageDraw

from flyseek.render.gs_camera import Intrinsics, bridge_extrinsics, project

FULL_INTR = "0 PINHOLE 2048 1536 1335.1645731732658 1335.4075753200657 1024.0 768.0"


def _intr_for(im, intr0):
    if im.size == (intr0.w, intr0.h):
        return intr0
    sx, sy = im.size[0] / intr0.w, im.size[1] / intr0.h
    return Intrinsics(im.size[0], im.size[1], intr0.fx * sx, intr0.fy * sy,
                      intr0.cx * sx, intr0.cy * sy)


def _raw_png(frames_dir, i):
    d = os.path.join(frames_dir, f"frame_{i:04d}")
    pngs = sorted(glob.glob(os.path.join(d, "*.png")), key=os.path.getmtime)
    return pngs[-1] if pngs else None


def _intrinsics(env):
    repo = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
    import sys
    sys.path.insert(0, os.path.join(repo, "scripts", "sim"))
    from gs_bridge import load_colmap_intrinsics
    s = load_colmap_intrinsics(os.path.join(
        repo, "envs", "gs", env,
        "camera_calibration/aligned/sparse/0/cameras.bin"))
    return Intrinsics.from_colmap_str(s or FULL_INTR)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--traj", required=True)
    ap.add_argument("--frames", type=int, nargs="+", default=[0])
    ap.add_argument("--z", type=float, default=None, help="ground plane z (default: traj ground_z)")
    ap.add_argument("--step", type=float, default=4.0, help="grid spacing (m)")
    ap.add_argument("--xrange", type=float, nargs=2, default=[-30, 30])
    ap.add_argument("--yrange", type=float, nargs=2, default=[-30, 30])
    args = ap.parse_args()

    traj = json.load(open(args.traj))
    env = traj["env"]
    z = args.z if args.z is not None else float(traj["ground_z"])
    intr0 = _intrinsics(env)
    base = os.path.dirname(args.traj)
    frames_dir = os.path.join(base, "frames")
    out_dir = os.path.join(base, "grid_overlay")
    os.makedirs(out_dir, exist_ok=True)
    uav = traj["uav_trajectory"]
    car = traj["target_trajectory"]
    route = np.array([c["pos"] for c in car])

    xs = np.arange(args.xrange[0], args.xrange[1] + 1e-6, args.step)
    ys = np.arange(args.yrange[0], args.yrange[1] + 1e-6, args.step)

    for i in args.frames:
        png = _raw_png(frames_dir, i)
        if not png:
            print(f"[grid] frame {i}: no raw png under {frames_dir}")
            continue
        im = Image.open(png).convert("RGB")
        intr = _intr_for(im, intr0)
        f = uav[i]
        R, t = bridge_extrinsics(f["pos"], f["yaw_input"], f["pitch_deg"])
        dr = ImageDraw.Draw(im, "RGBA")

        def seg(p0, p1, col, w=1):
            pts = np.linspace(p0, p1, 24)
            uv, zc, _ = project(pts, R, t, intr)
            chain = [(float(u), float(v)) for (u, v), zz in zip(uv, zc) if zz > 1e-6]
            if len(chain) >= 2:
                dr.line(chain, fill=col, width=w)

        try:
            from PIL import ImageFont
            font = ImageFont.truetype(
                "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 26)
        except Exception:
            font = None

        for x in xs:                                   # grid lines
            seg([x, ys[0], z], [x, ys[-1], z], (0, 220, 255, 150), w=2)
        for y in ys:
            seg([xs[0], y, z], [xs[-1], y, z], (0, 220, 255, 150), w=2)
        # bold labelled nodes
        nodes = np.array([[x, y, z] for x in xs for y in ys])
        uv, zc, _ = project(nodes, R, t, intr)
        for (u, v), zz, n in zip(uv, zc, nodes):
            if zz > 1e-6 and 0 <= u < intr.w and 0 <= v < intr.h:
                dr.ellipse([u - 5, v - 5, u + 5, v + 5], fill=(255, 60, 0, 255))
                txt = f"{n[0]:.0f},{n[1]:.0f}"
                dr.rectangle([u + 6, v - 12, u + 6 + 11 * len(txt), v + 16],
                             fill=(0, 0, 0, 170))
                dr.text((u + 8, v - 10), txt, fill=(255, 255, 0, 255), font=font)
        # current route + the car's own position this frame
        ruv, rz, _ = project(route, R, t, intr)
        chain = [(float(u), float(v)) for (u, v), zz in zip(ruv, rz) if zz > 1e-6]
        if len(chain) >= 2:
            dr.line(chain, fill=(60, 255, 90, 230), width=3)
        cuv, cz, _ = project(route[i:i + 1], R, t, intr)
        if cz[0] > 1e-6:
            u, v = float(cuv[0, 0]), float(cuv[0, 1])
            dr.ellipse([u - 8, v - 8, u + 8, v + 8], outline=(255, 0, 0, 255), width=3)

        out = os.path.join(out_dir, f"grid_frame_{i:04d}_z{z:.1f}.png")
        im.save(out)
        print(f"[grid] frame {i}: uav={[round(c,1) for c in f['pos']]} "
              f"yaw={f['yaw_input']} pitch={f['pitch_deg']} -> {out}")


if __name__ == "__main__":
    main()

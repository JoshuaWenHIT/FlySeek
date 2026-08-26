#!/usr/bin/env python3
"""Render top-down (nadir) GS views with a labelled world grid, to re-trace the
real road centerline and pin the road-surface z for car compositing.

Reads the chase config for env + region, launches its own SIBR viewer (GPU+X),
renders a nadir frame at each requested camera height, overlays an axis-aligned
world grid at the candidate ground z (squares, since we look straight down),
and saves. The road is then read off directly in world (x, y).

Usage (repo root, openfly env):
    python scripts/sim/calibrate_gs_nadir.py --env env_gs_ommo_urban \
        --center -4 0 --z-cam 6 10 --ground-z -15.5 --step 4 --half 22
"""
from __future__ import annotations

import argparse
import glob
import os
import sys
import time

import numpy as np
import requests
from PIL import Image, ImageDraw, ImageFont

from gs_bridge import GSBridge

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.join(_REPO, "flyseek_extend"))
from flyseek.render.gs_camera import Intrinsics, bridge_extrinsics, project  # noqa: E402


def wait_for_viewer(timeout_s=180.0):
    t0 = time.time()
    while time.time() - t0 < timeout_s:
        try:
            if requests.get("http://localhost:18080/", timeout=2).status_code == 200:
                return True
        except requests.RequestException:
            pass
        time.sleep(2.0)
    return False


def newest_png(d):
    pngs = sorted(glob.glob(os.path.join(d, "*.png")), key=os.path.getmtime)
    return pngs[-1] if pngs else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--env", default="env_gs_ommo_urban")
    ap.add_argument("--center", type=float, nargs=2, default=[-4.0, 0.0])
    ap.add_argument("--z-cam", type=float, nargs="+", default=[6.0, 10.0])
    ap.add_argument("--ground-z", type=float, nargs="+", default=[-15.5])
    ap.add_argument("--step", type=float, default=4.0)
    ap.add_argument("--half", type=float, default=22.0, help="grid half-extent (m)")
    ap.add_argument("--yaw", type=float, default=0.0)
    ap.add_argument("--out", default=None)
    args = ap.parse_args()

    out_dir = args.out or os.path.join(
        _REPO, "flyseek_extend", "output", "gs_debug",
        f"{args.env}_nadir_calib")
    os.makedirs(out_dir, exist_ok=True)

    bridge = GSBridge(args.env)
    print("[nadir] waiting for SIBR HTTP server ...")
    if not wait_for_viewer():
        raise SystemExit("viewer did not come up; check GPU/X")
    intr = Intrinsics.from_colmap_str(bridge.camera_params)
    try:
        font = ImageFont.truetype(
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 24)
    except Exception:
        font = None

    cx, cy = args.center
    xs = np.arange(cx - args.half, cx + args.half + 1e-6, args.step)
    ys = np.arange(cy - args.half, cy + args.half + 1e-6, args.step)

    for zc in args.z_cam:
        d = os.path.join(out_dir, f"cam_z{zc:.0f}")
        os.makedirs(d, exist_ok=True)
        for _ in range(2):  # first-frame-drop workaround
            bridge.set_camera_pose(cx, cy, zc, 0.0, args.yaw, 0.0, d + "/",
                                   pitch_deg=-89.0)
            time.sleep(0.4)
        png = newest_png(d)
        if not png:
            print(f"[nadir] z_cam={zc}: no png")
            continue
        for gz in args.ground_z:
            im = Image.open(png).convert("RGB")
            R, t = bridge_extrinsics([cx, cy, zc], args.yaw, -89.0)
            dr = ImageDraw.Draw(im, "RGBA")

            def seg(p0, p1, col, w=2):
                pts = np.linspace(p0, p1, 24)
                uv, zz, _ = project(pts, R, t, intr)
                chain = [(float(u), float(v)) for (u, v), z in zip(uv, zz) if z > 1e-6]
                if len(chain) >= 2:
                    dr.line(chain, fill=col, width=w)

            for x in xs:
                seg([x, ys[0], gz], [x, ys[-1], gz], (0, 220, 255, 150))
            for y in ys:
                seg([xs[0], y, gz], [xs[-1], y, gz], (0, 220, 255, 150))
            nodes = np.array([[x, y, gz] for x in xs for y in ys])
            uv, zz, _ = project(nodes, R, t, intr)
            for (u, v), z, n in zip(uv, zz, nodes):
                if z > 1e-6 and 0 <= u < intr.w and 0 <= v < intr.h:
                    dr.ellipse([u - 4, v - 4, u + 4, v + 4], fill=(255, 60, 0, 255))
                    txt = f"{n[0]:.0f},{n[1]:.0f}"
                    dr.rectangle([u + 5, v - 11, u + 5 + 11 * len(txt), v + 15],
                                 fill=(0, 0, 0, 160))
                    dr.text((u + 7, v - 9), txt, fill=(255, 255, 0, 255), font=font)
            out = os.path.join(out_dir, f"nadir_z{zc:.0f}_g{gz:.1f}.png")
            im.save(out)
            print(f"[nadir] saved {out}")


if __name__ == "__main__":
    main()

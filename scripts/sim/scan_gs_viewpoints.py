#!/usr/bin/env python3
"""Directed viewpoint scan for a 3DGS scene (Phase-A render reality-check).

Launches the SIBR hierarchy viewer via GSBridge and renders a set of probe
viewpoints so we can see WHERE the reconstruction is clean (roads/buildings)
vs. floater-heavy (open/vegetated areas), and lock down a usable corridor +
camera params for the UAV-tracks-car scenario.

Two probe families:
  * nadir grid  : near-top-down shots over an XY grid  -> "quality map" of
                  the ground; yaw-insensitive, best for locating good roads.
  * yaw sweep   : oblique shots from a few perimeter positions, sweeping yaw,
                  to map the yaw convention and judge oblique road framing.

Renders are saved one-per-subdir, then assembled into contact sheets.

REQUIRES GPU + X display (same as scripts/sim/env_bridge.py). Run it from a
real terminal (not headless), e.g.:

    conda activate openfly
    python scripts/sim/scan_gs_viewpoints.py --env env_gs_urban_dense
"""
from __future__ import annotations

import argparse
import glob
import math
import os
import time

import numpy as np
import requests
from PIL import Image

from gs_bridge import GSBridge, load_colmap_intrinsics


def wait_for_viewer(timeout_s: float = 180.0) -> bool:
    t0 = time.time()
    while time.time() - t0 < timeout_s:
        try:
            if requests.get("http://localhost:18080/", timeout=2).status_code == 200:
                return True
        except requests.RequestException:
            pass
        time.sleep(2.0)
    return False


def newest_png(d: str) -> str | None:
    pngs = sorted(glob.glob(os.path.join(d, "*.png")), key=os.path.getmtime)
    return pngs[-1] if pngs else None


def contact_sheet(tiles, ncols, out_path, cell=320, labels=None):
    rows = (len(tiles) + ncols - 1) // ncols
    sheet = Image.new("RGB", (ncols * cell, rows * cell), (15, 15, 15))
    from PIL import ImageDraw
    for i, p in enumerate(tiles):
        r, c = divmod(i, ncols)
        if p and os.path.exists(p):
            im = Image.open(p).convert("RGB")
            im.thumbnail((cell, cell))
            sheet.paste(im, (c * cell, r * cell))
        if labels:
            ImageDraw.Draw(sheet).text((c * cell + 4, r * cell + 4), labels[i], fill=(255, 255, 0))
    sheet.save(out_path)
    print(f"contact sheet -> {out_path}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--env", default="env_gs_urban_dense")
    ap.add_argument("--out", default=None)
    ap.add_argument("--render-scale", type=float, default=0.33,
                    help="downscale intrinsics for faster/smaller probe renders")
    ap.add_argument("--grid-min", type=float, default=-35.0)
    ap.add_argument("--grid-max", type=float, default=35.0)
    ap.add_argument("--grid-n", type=int, default=6)
    ap.add_argument("--nadir-z", type=float, default=3.0)
    ap.add_argument("--nadir-pitch", type=float, default=-89.0)
    ap.add_argument("--oblique-z", type=float, default=0.0)
    ap.add_argument("--oblique-pitch", type=float, default=-35.0)
    ap.add_argument("--oblique-radius", type=float, default=40.0)
    args = ap.parse_args()

    repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
    out_dir = args.out or os.path.join(
        repo_root, "flyseek_extend", "output", "gs_debug", f"{args.env}_scan")
    os.makedirs(out_dir, exist_ok=True)

    bridge = GSBridge(args.env)
    # smaller probe renders (FOV preserved)
    cams = os.path.join(repo_root, "envs", "gs", args.env,
                        "camera_calibration", "aligned", "sparse", "0", "cameras.bin")
    scaled = load_colmap_intrinsics(cams, scale=args.render_scale)
    if scaled:
        bridge.camera_params = scaled
        print(f"[scan] probe intrinsics: {scaled}")

    print("[scan] waiting for SIBR HTTP server on :18080 ...")
    if not wait_for_viewer():
        raise SystemExit("viewer did not come up; check GPU/X and viewer logs")

    def shot(label, x, y, z, yaw_deg, pitch_deg):
        # The SIBR CameraRecorder drops the FIRST frame of every new save-path
        # (_imgid reset to -1). Render twice into the same dir so the 2nd frame
        # (with the identical _savingPath == _lastPath) is actually written.
        d = os.path.join(out_dir, label)
        os.makedirs(d, exist_ok=True)
        for _ in range(2):
            bridge.set_camera_pose(x, y, z, 0.0, yaw_deg, 0.0, d + "/", pitch_deg=pitch_deg)
            time.sleep(0.35)
        return newest_png(d)

    # ---- Part A: nadir grid (quality map of the ground) ----
    gv = np.linspace(args.grid_min, args.grid_max, args.grid_n)
    nadir_tiles, nadir_labels = [], []
    for yi in gv[::-1]:            # top row = +y so sheet matches BEV orientation
        for xi in gv:
            lbl = f"nadir_x{xi:+.0f}_y{yi:+.0f}"
            png = shot(lbl, float(xi), float(yi), args.nadir_z, 0.0, args.nadir_pitch)
            nadir_tiles.append(png)
            nadir_labels.append(f"x{xi:+.0f} y{yi:+.0f}")
    contact_sheet(nadir_tiles, args.grid_n,
                  os.path.join(out_dir, "_sheet_nadir.png"), labels=nadir_labels)

    # ---- Part B: yaw sweep from 4 perimeter posts ----
    r = args.oblique_radius
    posts = [("W", -r, 0.0), ("S", 0.0, -r), ("E", r, 0.0), ("N", 0.0, r)]
    yaws = list(range(0, 360, 45))
    ob_tiles, ob_labels = [], []
    for pname, px, py in posts:
        for yw in yaws:
            lbl = f"obl_{pname}_yaw{yw:03d}"
            png = shot(lbl, px, py, args.oblique_z, float(yw), args.oblique_pitch)
            ob_tiles.append(png)
            ob_labels.append(f"{pname} yaw{yw}")
    contact_sheet(ob_tiles, len(yaws),
                  os.path.join(out_dir, "_sheet_oblique.png"), labels=ob_labels)

    print(f"[scan] done. sheets + per-shot dirs under: {out_dir}")


if __name__ == "__main__":
    main()

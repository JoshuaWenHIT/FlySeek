#!/usr/bin/env python3
"""Phase B+C: render GS background + composite the 3D target car, capturing a
continuous UAV-tracks-car frame sequence.

Reads a trajectories.json produced by
flyseek_extend/scripts/gen_gs_chase_geometry.py and drives the SIBR hierarchy
viewer (via GSBridge, with per-frame pitch/yaw override) to render the UAV
view at each step, then composites an oriented 3D car mesh (car_compositor) at
the target's world pose and writes exact 2D bbox + instance mask.

The car is drawn only when ``car_in_view`` (in-frame AND line-of-sight clear),
so building occlusions yield realistic target disappearance (no GS depth).

Outputs (under <traj_dir>/):
    frames/frame_XXXX.png            raw GS background
    frames_composited/frame_XXXX.png GS + car mesh   (the training image)
    masks/frame_XXXX.png             instance mask (255 = car)
    frames_marked/frame_XXXX.png     debug overlay (bbox + trail)
    annotations.jsonl                per-frame pose + bbox + mask path

REQUIRES GPU + X (same as env_bridge.py). Run from repo root:
    conda activate openfly
    python scripts/sim/render_gs_chase.py \
        --traj flyseek_extend/output/gs_debug/chase_geom/trajectories.json
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys
import time

import numpy as np
import requests
from PIL import Image

from gs_bridge import GSBridge

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.join(_REPO, "flyseek_extend"))
from flyseek.render.gs_camera import Intrinsics, bridge_extrinsics  # noqa: E402
from flyseek.render.car_compositor import CarModel, composite_car  # noqa: E402
from flyseek.render.car_sprite import load_car_sprite, composite_sprite  # noqa: E402
from flyseek.render.target_overlay import draw_target_marker  # noqa: E402

FULL_INTR = "0 PINHOLE 2048 1536 1335.1645731732658 1335.4075753200657 1024.0 768.0"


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


def newest_png(d: str):
    pngs = sorted(glob.glob(os.path.join(d, "*.png")), key=os.path.getmtime)
    return pngs[-1] if pngs else None


def _intr_for(im, intr0: Intrinsics) -> Intrinsics:
    if im.size == (intr0.w, intr0.h):
        return intr0
    sx, sy = im.size[0] / intr0.w, im.size[1] / intr0.h
    return Intrinsics(im.size[0], im.size[1], intr0.fx * sx, intr0.fy * sy,
                      intr0.cx * sx, intr0.cy * sy)


def _draw_bbox_overlay(img, bbox, trail_world, R, t, intr, in_view):
    """Draw the 2D bbox + motion trail + label (used for the sprite imposter)."""
    from PIL import ImageDraw
    from flyseek.render.gs_camera import project
    dr = ImageDraw.Draw(img, "RGBA")
    col = (0, 255, 60) if in_view else (255, 70, 70)
    if trail_world is not None and len(trail_world):
        uv, z, _ = project(np.asarray(trail_world, float), R, t, intr)
        pts = [(float(u), float(v)) for (u, v), zz in zip(uv, z) if zz > 1e-6]
        if len(pts) >= 2:
            dr.line(pts, fill=(255, 200, 0, 180), width=2)
    if bbox:
        dr.rectangle([bbox[0], bbox[1], bbox[2], bbox[3]], outline=col + (255,), width=2)
        lbl = "TARGET CAR" if in_view else "OCCLUDED"
        ly = max(0, bbox[1] - 16)
        dr.rectangle([bbox[0], ly, bbox[0] + 92, ly + 14], fill=(0, 0, 0, 190))
        dr.text((bbox[0] + 3, ly + 2), lbl, fill=col + (255,))


def _car_model(traj) -> CarModel:
    cm = dict(traj.get("car_model") or {})
    kw = {}
    for k in ("length", "width", "height", "style", "scale",
              "sprite_path", "sprite_scale"):
        if k in cm:
            kw[k] = cm[k]
    for k in ("body_rgb", "cabin_rgb", "wheel_rgb"):
        if k in cm:
            kw[k] = tuple(cm[k])
    return CarModel(**kw)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--traj", required=True)
    ap.add_argument("--env", default=None, help="override env (default: from traj)")
    ap.add_argument("--out", default=None)
    ap.add_argument("--no-composite", action="store_true",
                    help="render GS background only (skip car mesh)")
    ap.add_argument("--from-cache", action="store_true",
                    help="re-composite from already-rendered raw frames (no GPU); "
                         "use after changing car_model scale/colour/mesh")
    args = ap.parse_args()

    traj = json.load(open(args.traj))
    env = args.env or traj["env"]
    frames = traj["uav_trajectory"]
    car = traj["target_trajectory"]
    car_xyz = np.array([c["pos"] for c in car])
    model = _car_model(traj)
    do_comp = not args.no_composite
    use_sprite = model.style == "sprite" and model.sprite_path
    sprite_img = None
    if use_sprite:
        spath = model.sprite_path
        if not os.path.isabs(spath):
            spath = os.path.join(_REPO, spath)
        sprite_img = load_car_sprite(spath)
        print(f"[render] sprite imposter: {spath} cutout={sprite_img.size}")

    base = os.path.dirname(args.traj)
    raw_dir = args.out or os.path.join(base, "frames")
    comp_dir = os.path.join(base, "frames_composited")
    mask_dir = os.path.join(base, "masks")
    marked_dir = os.path.join(base, "frames_marked")
    for d in (raw_dir, comp_dir, mask_dir, marked_dir):
        os.makedirs(d, exist_ok=True)
    ann_path = os.path.join(base, "annotations.jsonl")
    ann_f = open(ann_path, "w")

    bridge = None
    if args.from_cache:
        print("[render] cache mode: re-compositing from existing raw frames (no GPU)")
        cam_params = None
    else:
        bridge = GSBridge(env)
        print("[render] waiting for SIBR HTTP server on :18080 ...")
        if not wait_for_viewer():
            raise SystemExit("viewer did not come up; check GPU/X")
        cam_params = bridge.camera_params

    intr0 = Intrinsics.from_colmap_str(cam_params or FULL_INTR)
    for i, f in enumerate(frames):
        x, y, z = f["pos"]
        d = os.path.join(raw_dir, f"frame_{i:04d}")
        if args.from_cache:
            png = newest_png(d)
            if not png:
                print(f"[render] frame {i:04d}: no cached raw frame, skipping")
                continue
        else:
            os.makedirs(d, exist_ok=True)
            # render twice: viewer drops the first frame of each new save-path
            for _ in range(2):
                bridge.set_camera_pose(x, y, z, 0.0, f["yaw_input"], 0.0,
                                       d + "/", pitch_deg=f["pitch_deg"])
                time.sleep(0.35)
            png = newest_png(d)
        in_view = bool(f.get("car_in_view", True))
        print(f"[render] frame {i:04d} -> {png}  car_in_view={in_view}")
        rec = {"frame": i, "t": car[i]["t"], "env": env,
               "car_pos": car[i]["pos"], "car_heading": car[i]["heading"],
               "uav_pos": f["pos"], "yaw_input": f["yaw_input"],
               "pitch_deg": f["pitch_deg"], "car_in_view": in_view,
               "bbox": None, "img": None, "mask": None}
        if png:
            try:
                im = Image.open(png).convert("RGB")
                intr = _intr_for(im, intr0)
                R, t = bridge_extrinsics(f["pos"], f["yaw_input"], f["pitch_deg"])
                bbox = None
                if do_comp and in_view:
                    if use_sprite:
                        comp, bbox, mask = composite_sprite(
                            im, f["pos"], f["yaw_input"], f["pitch_deg"],
                            np.array(car[i]["pos"]), car[i]["heading"], intr,
                            sprite_img, model.L * model.sprite_scale)
                    else:
                        comp, bbox, mask = composite_car(
                            im, f["pos"], f["yaw_input"], f["pitch_deg"],
                            np.array(car[i]["pos"]), car[i]["heading"], intr, model)
                    cpath = os.path.join(comp_dir, f"frame_{i:04d}.png")
                    mpath = os.path.join(mask_dir, f"frame_{i:04d}.png")
                    comp.save(cpath)
                    Image.fromarray(mask).save(mpath)
                    rec["img"] = os.path.relpath(cpath, base)
                    rec["mask"] = os.path.relpath(mpath, base)
                    rec["bbox"] = list(bbox) if bbox else None
                    overlay = comp
                else:
                    # occluded / out of frame: training image == raw background
                    cpath = os.path.join(comp_dir, f"frame_{i:04d}.png")
                    im.save(cpath)
                    rec["img"] = os.path.relpath(cpath, base)
                    overlay = im.copy()
                # debug overlay: real 2D bbox (matches composited car) + trail
                if use_sprite:
                    _draw_bbox_overlay(overlay, bbox, car_xyz[max(0, i - 4): i + 3],
                                       R, t, intr, in_view)
                else:
                    draw_target_marker(
                        overlay, np.array(car[i]["pos"]), car[i]["heading"], R, t, intr,
                        label="TARGET CAR" if in_view else "OCCLUDED",
                        color=(0, 255, 60) if in_view else (255, 70, 70),
                        trail_world=car_xyz[max(0, i - 4): i + 3])
                overlay.save(os.path.join(marked_dir, f"frame_{i:04d}.png"))
            except Exception as e:
                print(f"[render] frame {i} compositing failed: {e}")
        ann_f.write(json.dumps(rec) + "\n")
        ann_f.flush()

    ann_f.close()
    print(f"[render] done.\n  raw         -> {raw_dir}\n  composited  -> {comp_dir}"
          f"\n  masks       -> {mask_dir}\n  marked      -> {marked_dir}"
          f"\n  annotations -> {ann_path}")


if __name__ == "__main__":
    main()

"""Photo-realistic target car via an image *billboard* (imposter).

Instead of the box/profile mesh, paste a real car photo (e.g. an SUV on a white
studio background) as a ground-anchored, camera-facing sprite. From the UAV's
oblique chase view this reads as a real vehicle while staying pure CPU/PIL.

Pipeline:
  * ``load_car_sprite`` : one-time matte the white background, keep the largest
    blob (drops watermarks / stray pixels), crop to the car, feather the alpha.
    Result is cached next to the source as ``*_cutout.png`` (RGBA).
  * ``composite_sprite`` : size the sprite by the car's world length via the
    pinhole scale (``fx * world_len / depth``), anchor its bottom-centre at the
    car's projected ground-contact pixel, drop a soft contact shadow, and
    alpha-paste. Returns (image, bbox, mask) like the mesh compositor.

The sprite faces the camera (screen-aligned upright rect), optionally mirrored
so the car's travel direction matches its motion relative to the camera.
"""
from __future__ import annotations

import os

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from flyseek.render.gs_camera import Intrinsics, bridge_extrinsics, project


def load_car_sprite(path: str, white_thresh: int = 232,
                    pad_frac: float = 0.02, bottom_trim_frac: float = 0.11,
                    cache: bool = True) -> Image.Image:
    """Return an RGBA cutout of the car (white background removed, cropped).

    ``bottom_trim_frac`` crops the bottom of the car's bbox to drop the studio
    floor shadow (a soft grey band the white-matte keeps), so the wheels sit at
    the sprite's bottom edge and anchor cleanly on the road.
    """
    cut = os.path.splitext(path)[0] + "_cutout.png"
    if cache and os.path.exists(cut) and os.path.getmtime(cut) >= os.path.getmtime(path):
        return Image.open(cut).convert("RGBA")

    rgb = Image.open(path).convert("RGB")
    arr = np.asarray(rgb).astype(np.int16)
    # background = near-white & low chroma
    mx = arr.max(2); mn = arr.min(2)
    bg = (mn >= white_thresh) & ((mx - mn) <= 18)
    fg = ~bg

    # keep the largest connected component (drops watermark / specks)
    try:
        from scipy import ndimage
        lab, n = ndimage.label(fg)
        if n > 1:
            sizes = ndimage.sum(np.ones_like(lab), lab, index=range(1, n + 1))
            fg = lab == (int(np.argmax(sizes)) + 1)
    except Exception:
        pass

    alpha = (fg.astype(np.uint8)) * 255
    ys, xs = np.where(fg)
    if len(xs) == 0:
        out = rgb.convert("RGBA")
    else:
        x0, x1, y0, y1 = xs.min(), xs.max(), ys.min(), ys.max()
        y1 = int(y1 - bottom_trim_frac * (y1 - y0))   # drop studio floor shadow
        pad = int(pad_frac * max(x1 - x0, y1 - y0))
        x0 = max(0, x0 - pad); y0 = max(0, y0 - pad)
        x1 = min(arr.shape[1] - 1, x1 + pad); y1 = min(arr.shape[0] - 1, y1 + pad)
        rgba = np.dstack([np.asarray(rgb), alpha]).astype(np.uint8)
        out = Image.fromarray(rgba[y0:y1 + 1, x0:x1 + 1], "RGBA")
        # feather edges a hair to kill the white fringe
        a = out.split()[3].filter(ImageFilter.GaussianBlur(0.8))
        a = a.point(lambda v: 0 if v < 40 else v)
        out.putalpha(a)
    if cache:
        try:
            out.save(cut)
        except Exception:
            pass
    return out


def composite_sprite(bg: Image.Image, cam_xyz, yaw_input_deg, pitch_deg,
                     car_pos, heading_rad, intr: Intrinsics,
                     sprite_rgba: Image.Image, world_len: float,
                     lift_frac: float = 0.0, mirror_auto: bool = True):
    """Paste the car sprite for the given camera + target pose.

    ``world_len`` = the car length in world units (after model scale); the sprite
    is sized so its width matches that length under the pinhole projection.
    Returns (image, bbox|None, mask[H,W] uint8).
    """
    R, t = bridge_extrinsics(cam_xyz, yaw_input_deg, pitch_deg)
    ground = np.array([car_pos[0], car_pos[1], car_pos[2]], float)
    uv_g, z_g, _ = project(ground.reshape(1, 3), R, t, intr)
    img = bg.convert("RGB")
    H_img, W_img = img.height, img.width
    mask = np.zeros((H_img, W_img), np.uint8)
    if z_g[0] <= 1e-6:
        return img, None, mask

    depth = float(z_g[0])
    sw, sh = sprite_rgba.size
    pix_w = max(2, int(round(intr.fx * world_len / depth)))
    pix_h = max(2, int(round(pix_w * sh / sw)))
    if pix_w > 4 * W_img:        # too close / degenerate
        return img, None, mask

    spr = sprite_rgba
    if mirror_auto:
        # mirror so the car's nose points along its travel direction as seen
        # in image-x (camera right). cross(view_fwd, heading) sign -> left/right.
        cam_c = np.asarray(cam_xyz, float)
        view = ground - cam_c
        hd = np.array([np.cos(heading_rad), np.sin(heading_rad), 0.0])
        if np.cross(view[:2], hd[:2]) < 0:
            spr = spr.transpose(Image.FLIP_LEFT_RIGHT)
    spr = spr.resize((pix_w, pix_h), Image.LANCZOS)

    ug, vg = float(uv_g[0, 0]), float(uv_g[0, 1])
    x0 = int(round(ug - pix_w / 2))
    y0 = int(round(vg - pix_h * (1.0 - lift_frac)))   # bottom-centre at ground

    # soft contact shadow (flattened ellipse) under the car
    shadow = Image.new("RGBA", img.size, (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadow)
    srx, sry = pix_w * 0.42, max(2, pix_h * 0.10)
    sd.ellipse([ug - srx, vg - sry, ug + srx, vg + sry], fill=(0, 0, 0, 120))
    shadow = shadow.filter(ImageFilter.GaussianBlur(max(2, pix_w // 40)))
    img = Image.alpha_composite(img.convert("RGBA"), shadow)

    img.alpha_composite(spr, (x0, y0))
    img = img.convert("RGB")

    # mask + bbox from the pasted sprite alpha, clipped to the frame
    a = np.asarray(spr.split()[3])
    sy0 = max(0, -y0); sx0 = max(0, -x0)
    dy0 = max(0, y0); dx0 = max(0, x0)
    dy1 = min(H_img, y0 + pix_h); dx1 = min(W_img, x0 + pix_w)
    bbox = None
    if dy1 > dy0 and dx1 > dx0:
        sub = a[sy0:sy0 + (dy1 - dy0), sx0:sx0 + (dx1 - dx0)]
        mask[dy0:dy1, dx0:dx1] = (sub > 80).astype(np.uint8) * 255
        ys, xs = np.where(mask > 0)
        if len(xs):
            bbox = (float(xs.min()), float(ys.min()), float(xs.max()), float(ys.max()))
    return img, bbox, mask


__all__ = ["load_car_sprite", "composite_sprite"]

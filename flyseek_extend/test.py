"""Quick offline preview: alley hutong route (car dives between buildings)."""
from pathlib import Path
import sys

import numpy as np

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "flyseek_extend"))

from flyseek.bench import target_policy as _  # noqa: F401

from flyseek.adapters.pcd_occupancy import PcdOccupancyMap
from flyseek.utils.alley_route import (
    build_alley_hutong_route,
    find_best_alley_scene,
)
from flyseek.utils.hide_visibility import HideVisibilityConfig, render_route_bev_preview
from flyseek.utils.seg_buildings import SegBuildingMap

OUT = REPO / "flyseek_extend" / "output" / "cache"
SEG = REPO / "scene_data" / "seg_map" / "env_airsim_16.jsonl"
KEEP_Z = -0.6

occ = PcdOccupancyMap.load_or_build(REPO, env_name="env_airsim_16")
seg = SegBuildingMap.from_jsonl(SEG, footprint_radius_m=10.0)
print(f"[seg] loaded {len(seg)} annotated buildings from {SEG.name}")

alley, anchor = find_best_alley_scene(
    occ, seg, keep_z=KEEP_Z,
    max_corridor_width_m=12.0,
    min_depth_m=12.0,
)
if alley is None or anchor is None:
    print("[warn] no hutong found — check seg_map / PCD drivability")
    raise SystemExit(1)

print(f"[alley] buildings {alley.building_a.index}/{alley.building_b.index}  "
      f"gap={alley.gap_width_m:.1f}m  corridor={alley.corridor_width_m:.1f}m  "
      f"depth={alley.depth_m:.0f}m")
print(f"[alley] entry={alley.entry_ned[:2]}  deep={alley.deep_ned[:2]}")
print(f"[alley] init anchor={anchor[:2]}")

rng = np.random.default_rng(66)
route, meta = build_alley_hutong_route(
    occ, seg, anchor, rng,
    keep_z=KEEP_Z,
    open_approach_m=35.0,
    preset_alley=alley,
)
if route is None:
    print("[warn] route build failed:", meta)
    raise SystemExit(1)

split = int(meta.get("split_idx", 0))
print(f"waypoints={route.waypoints.shape[0]}  split={split}  "
      f"alley_starts≈{meta.get('est_alley_start_s')}s  "
      f"total≈{meta.get('est_route_total_s')}s  "
      f"duration≥{meta.get('recommended_duration_s')}s")

bev_path = OUT / "alley_hutong_route_bev.png"
render_route_bev_preview(
    occ, route, split_idx=split,
    cfg=HideVisibilityConfig(seg_building_map=seg),
    out_path=bev_path,
)
print(f"BEV preview → {bev_path}")
print("\n[AirSim demo — start env then run]:")
print("  python flyseek_extend/scripts/demo_alley_chase.py \\")
print("    --env env_airsim_16 --auto-from-scout --seed 66 --duration 55")

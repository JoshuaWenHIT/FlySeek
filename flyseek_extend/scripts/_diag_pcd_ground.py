"""TEMP diagnostic: rebuild occupancy (v3) and verify road vs obstacle.

Confirms the ground-band fix + car-obstacle layer:
  - flat road lanes near the demo spawn become DRIVABLE
  - the elevated median/curb line becomes a CAR OBSTACLE
  - cars snap to the true road surface (~-0.6 m), not a curb top
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(REPO / "flyseek_extend"))

from flyseek.adapters.pcd_occupancy import PcdOccupancyMap  # noqa: E402
from flyseek.utils.coords import map_to_airsim_ned  # noqa: E402

occ = PcdOccupancyMap.load_or_build(REPO, env_name="env_airsim_16", rebuild=True)

print("\n[check] columns near demo spawn (map xy, voxel 1.5):")
print(f"{'ned_xy':>16} {'drivable':>9} {'car_obs':>8} {'surf_z':>7} "
      f"{'snap_ned_z':>10}")
cx, cy = 89.6, -294.5
vw = 1.5
for dyi in range(-6, 7, 1):
    x = cx
    y = cy + dyi * vw
    ned = map_to_airsim_ned(np.array([x, y, 0.0]))  # (x,-y,0)
    drivable = occ.is_drivable_ned(ned)
    car_obs = occ.is_car_obstacle_map(np.array([x, y, 0.0]))
    surf = occ.local_ground_map_z(np.array([x, y, 0.0]))
    snap = occ.snap_car_to_ground_ned(ned)
    print(f"({ned[0]:6.1f},{ned[1]:6.1f}) {str(drivable):>9} {str(car_obs):>8} "
          f"{surf:7.2f} {snap[2]:10.2f}")

# Drivable-cell count sanity (should be MUCH higher than the old build).
print(f"\n[stat] ground cells={len(occ._ground_z):,} "
      f"building={len(occ._bev2d):,} car_obs={len(occ._car_obs2d):,}")

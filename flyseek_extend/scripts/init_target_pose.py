#!/usr/bin/env python3
"""Teleport one scene target to a PCD-valid road pose (init-only utility).

Usage (AirVLN / AirSim running):

    python flyseek_extend/scripts/init_target_pose.py \\
        --target SM_ClassicCar02_Drivable6_4

    python flyseek_extend/scripts/init_target_pose.py \\
        --env env_airsim_16 --init-profile standard \\
        --target SM_ClassicCar02_Drivable6_4

    # List profiles for this env:
    python flyseek_extend/scripts/init_target_pose.py --list-profiles

    # Dry-run: print best pose without teleporting
    python flyseek_extend/scripts/init_target_pose.py \\
        --target SM_ClassicCar02_Drivable6_4 --dry-run
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(REPO_ROOT / "flyseek_extend") not in sys.path:
  sys.path.insert(0, str(REPO_ROOT / "flyseek_extend"))

from flyseek.adapters.pcd_occupancy import PcdOccupancyMap  # noqa: E402
from flyseek.utils.target_init import (  # noqa: E402
  _heading_from_quaternion,
  apply_init_pose_to_sim,
  resolve_target_init_pose,
  score_init_pose_ned,
)
from flyseek.utils.target_init_presets import (  # noqa: E402
  default_profile_name,
  list_profiles,
  load_target_init_profile,
)


def _make_airsim_pose(x: float, y: float, z: float, yaw_rad: float):
  import airsim  # type: ignore
  return airsim.Pose(
    airsim.Vector3r(x, y, z),
    airsim.to_quaternion(0.0, 0.0, yaw_rad),
  )


def main() -> int:
  parser = argparse.ArgumentParser(description="Init target on drivable road.")
  parser.add_argument("--target", default=None)
  parser.add_argument("--target-regex", default=None)
  parser.add_argument("--target-index", type=int, default=0)
  parser.add_argument("--env", default="env_airsim_16")
  parser.add_argument(
      "--init-profile",
      default=None,
      help="Preset profile (env_airsim_16: strict | standard | major_road).",
  )
  parser.add_argument("--list-profiles", action="store_true")
  parser.add_argument("--rebuild-occupancy-cache", action="store_true")
  parser.add_argument("--dry-run", action="store_true")
  parser.add_argument("--seed", type=int, default=0)
  parser.add_argument("--airsim-ip", default="127.0.0.1")
  parser.add_argument("--airsim-port", type=int, default=41451)
  args = parser.parse_args()

  if args.list_profiles:
    profs = list_profiles(args.env)
    default = default_profile_name(args.env)
    print(f"[env] {args.env}  default_profile={default}")
    for p in profs:
      tag = " (default)" if p == default else ""
      prof = load_target_init_profile(args.env, p)
      print(f"  - {p}{tag}: {prof.description}")
    return 0

  try:
    import airsim  # type: ignore
  except ImportError:
    print("[ERR] airsim package not installed")
    return 1

  profile_name = args.init_profile or default_profile_name(args.env)
  try:
    profile = load_target_init_profile(args.env, profile_name)
  except (KeyError, FileNotFoundError) as e:
    print(f"[ERR] {e}")
    return 1

  client = airsim.MultirotorClient(ip=args.airsim_ip, port=args.airsim_port)
  client.confirmConnection()

  if args.target:
    name = args.target
  elif args.target_regex:
    names = client.simListSceneObjects(name_regex=args.target_regex) or []
    if not names:
      print("[ERR] regex matched 0 objects")
      return 1
    name = names[args.target_index % len(names)]
  else:
    print("[ERR] pass --target or --target-regex")
    return 1

  pose = client.simGetObjectPose(name)
  if math.isnan(pose.position.x_val):
    print(f"[ERR] '{name}' has NaN pose")
    return 1

  anchor = np.array([
    pose.position.x_val,
    pose.position.y_val,
    pose.position.z_val,
  ])
  hint_h = _heading_from_quaternion(
    pose.orientation.w_val,
    pose.orientation.x_val,
    pose.orientation.y_val,
    pose.orientation.z_val,
  )

  print(f"[ok] target '{name}' anchor @ ({anchor[0]:.1f}, {anchor[1]:.1f}, {anchor[2]:.1f})")
  print(f"[ok] env={args.env} init_profile={profile.name} ({profile.strategy})")

  occupancy = PcdOccupancyMap.load_or_build(
    REPO_ROOT, env_name=args.env, rebuild=args.rebuild_occupancy_cache,
  )
  cur_score, cur_reason = score_init_pose_ned(
      occupancy, anchor, hint_h, cfg=profile.config,
  )
  print(f"[info] spawn score={cur_score:.1f} ({cur_reason})")

  rng = np.random.default_rng(args.seed)
  result = resolve_target_init_pose(
      occupancy, anchor, rng, profile, hint_heading=hint_h,
  )

  shift = float(np.linalg.norm(result.position_ned[:2] - result.anchor_ned[:2]))
  print(
      f"[result] ok={result.ok} score={result.score:.1f} "
      f"method={result.init_method} samples={result.samples_tried} "
      f"reason={result.reason} shift={shift:.1f}m"
  )
  print(f"         pos=({result.position_ned[0]:.2f}, "
        f"{result.position_ned[1]:.2f}, {result.position_ned[2]:.2f}) "
        f"heading={math.degrees(result.heading_rad):.1f}°")

  out = {
    "target": name,
    "env": args.env,
    "init_profile": profile.name,
    "ok": result.ok,
    "score": result.score,
    "reason": result.reason,
    "init_method": result.init_method,
    "samples_tried": result.samples_tried,
    "shift_from_spawn_m": shift,
    "position_ned": result.position_ned.tolist(),
    "heading_deg": math.degrees(result.heading_rad),
    "anchor_ned": result.anchor_ned.tolist(),
  }
  print(json.dumps(out, indent=2))

  if args.dry_run:
    return 0 if result.ok else 2

  if not result.ok:
    print(
        "[ERR] no valid init pose — try --init-profile standard or major_road; "
        "see list_initializable_targets.py"
    )
    return 2

  if apply_init_pose_to_sim(client, name, result, make_pose_fn=_make_airsim_pose):
    print("[ok] simSetObjectPose applied")
    return 0
  print("[ERR] simSetObjectPose failed")
  return 1


if __name__ == "__main__":
  sys.exit(main())

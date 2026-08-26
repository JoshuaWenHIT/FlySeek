"""End-to-end smoke test: spawn one FlySeek humanoid + capture an image.

This is the **first useful demo** after a pak overlay is deployed. It does the
absolute minimum to prove the pipeline works end-to-end:

    1. List FlySeek assets via simListAssets() and pick the first usable one.
    2. Read the drone's current pose (read-only).
    3. Spawn a humanoid `spawn_offset_m` meters ahead of the drone.
    4. Point a camera at it and snap RGB + Depth + Segmentation frames.
    5. Destroy the spawned object so nothing is left over for the next run.
    6. Write a JSON summary so we can rerun in CI.

Whitelist policy (SKILL.md §6.1):
    - simListAssets        ✓ read-only
    - simGetVehiclePose    ✓ read-only
    - simSpawnObject       ✓ allowed (spawn-only, no apiControl needed)
    - simSetObjectPose     ✓ allowed
    - simDestroyObject     ✓ allowed
    - simSetCameraPose     ✓ camera control only
    - simGetImages         ✓ allowed
    NOT used: enableApiControl, armDisarm, moveByVelocity*  (blacklisted)

Usage:
    # Assumes AirVLN is already running (start.sh) and pak overlay deployed.
    python scripts/smoke_test_spawn_and_capture.py

    # Customize spawn distance / camera pitch / output dir:
    python scripts/smoke_test_spawn_and_capture.py \\
        --spawn-offset 12.0 --camera-pitch-deg 5 \\
        --output output/smoke_test
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any


REPO_ROOT = Path(__file__).resolve().parent.parent.parent


@dataclass
class SmokeReport:
    timestamp: str
    airsim_ip: str
    airsim_rpc_port: int
    flyseek_assets: list[str] = field(default_factory=list)
    asset_used: str | None = None
    spawn_name: str | None = None
    drone_pose_world: dict[str, float] = field(default_factory=dict)
    spawn_pose_world: dict[str, float] = field(default_factory=dict)
    spawn_offset_m: float = 0.0
    camera_pitch_deg: float = 0.0
    images_saved: list[str] = field(default_factory=list)
    success: bool = False
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


# --------------------------------------------------------------------------- #
# helpers                                                                     #
# --------------------------------------------------------------------------- #
def _pose_to_dict(p) -> dict[str, float]:
    """airsim.Pose → JSON-friendly dict (NED frame, AirSim raw)."""
    return {
        "x": float(p.position.x_val),
        "y": float(p.position.y_val),
        "z": float(p.position.z_val),
        "qw": float(p.orientation.w_val),
        "qx": float(p.orientation.x_val),
        "qy": float(p.orientation.y_val),
        "qz": float(p.orientation.z_val),
    }


def _filter_spawnable_flyseek_assets(assets: list[str]) -> list[str]:
    """Pick the assets we can actually `simSpawnObject(is_blueprint=True)` with.

    Prioritises BP_FlySeek* (Blueprint Class). Falls back to any FlySeek asset
    that contains 'BP' in its name. Pure SkeletalMesh entries like 'base' are
    not spawnable as actors and are excluded.
    """
    lc = [(a, a.lower()) for a in assets]
    # 1st pref: explicit BP_FlySeek prefix
    bp_first = sorted({a for a, l in lc if l.startswith("bp_flyseek")})
    if bp_first:
        return bp_first
    # 2nd pref: any FlySeek BP
    bp_any = sorted({a for a, l in lc if "flyseek" in l and "bp_" in l})
    if bp_any:
        return bp_any
    return []


def _save_image(response, out_path: Path, kind: str) -> bool:
    """Persist one simGetImages response to disk. Returns success bool."""
    import numpy as np

    try:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        if response.pixels_as_float:
            depth = np.array(response.image_data_float, dtype=np.float32)
            if depth.size == 0:
                return False
            depth = depth.reshape(response.height, response.width)
            # Save raw float depth as .npy + a normalised .png for eyeballing
            np.save(out_path.with_suffix(".npy"), depth)
            depth_vis = np.clip(depth, 0, 100.0) / 100.0
            depth_u8 = (depth_vis * 255).astype(np.uint8)
            import cv2  # type: ignore
            cv2.imwrite(str(out_path), depth_u8)
        else:
            if not response.image_data_uint8 or len(response.image_data_uint8) == 0:
                return False
            img = np.frombuffer(response.image_data_uint8, dtype=np.uint8)
            img = img.reshape(response.height, response.width, 3)
            import cv2  # type: ignore
            cv2.imwrite(str(out_path), img)
        return True
    except Exception as e:
        print(f"[warn] failed to save {kind} → {out_path}: {e}")
        return False


# --------------------------------------------------------------------------- #
# main                                                                        #
# --------------------------------------------------------------------------- #
def run_smoke_test(args: argparse.Namespace) -> SmokeReport:
    report = SmokeReport(
        timestamp=datetime.now().isoformat(timespec="seconds"),
        airsim_ip=args.airsim_ip,
        airsim_rpc_port=args.airsim_port,
        spawn_offset_m=args.spawn_offset,
        camera_pitch_deg=args.camera_pitch_deg,
    )

    try:
        import airsim  # type: ignore
    except ImportError as e:
        report.errors.append(f"airsim not importable: {e}; pip install airsim==1.8.1")
        return report

    # ---- connect ----------------------------------------------------------
    try:
        client = airsim.MultirotorClient(ip=args.airsim_ip, port=args.airsim_port)
        client.confirmConnection()
    except Exception as e:
        report.errors.append(f"failed to connect: {e}")
        return report

    # ---- 1. list & pick asset --------------------------------------------
    # 注意：老版 AirVLN binary 的 simListAssets() 会静默返回空 list（API 未实现）
    # 因此我们改为：先尝试 List API；若空则**直接用候选名列表 spawn 验证**，
    # 不把"List 为空"当作失败。
    try:
        all_assets = client.simListAssets() or []
    except Exception as e:
        report.warnings.append(f"simListAssets failed (non-fatal): {e}")
        all_assets = []

    flyseek_assets = sorted({a for a in all_assets if "flyseek" in a.lower()})
    report.flyseek_assets = flyseek_assets

    if all_assets and not flyseek_assets:
        # List API 工作正常，但 FlySeek 缺席 → pak 真的没加载
        report.errors.append(
            f"simListAssets returned {len(all_assets)} assets but none contain 'flyseek'. "
            "Pak overlay 未加载。检查 ~mods/ 目录及 *_P.pak 命名，然后重启 AirVLN。"
        )
        return report

    if not flyseek_assets:
        # List API 空（很可能是该 binary 不支持），用候选名硬试
        candidates = args.fallback_candidates
        report.warnings.append(
            f"simListAssets returned empty (likely API unsupported on this binary). "
            f"Will try spawn with hard-coded candidates: {candidates}"
        )
        spawnable = candidates
    else:
        spawnable = _filter_spawnable_flyseek_assets(flyseek_assets)
        if not spawnable:
            report.errors.append(
                f"FlySeek assets found but none look spawnable (no BP_*): {flyseek_assets[:10]}"
            )
            return report

    asset_used = args.asset or spawnable[0]
    report.asset_used = asset_used

    # ---- 2. read drone pose ----------------------------------------------
    try:
        drone_pose = client.simGetVehiclePose()
    except Exception as e:
        report.errors.append(f"simGetVehiclePose failed: {e}")
        return report

    report.drone_pose_world = _pose_to_dict(drone_pose)

    # ---- 3. compute spawn pose (drone's local +X frame) -------------------
    # AirSim NED: +X north, +Y east, +Z down. Drone yaw=0 → faces +X.
    # We just put the human `spawn_offset_m` meters along drone's local +X
    # (世界系直接 +X)，并和无人机同高度。这是冒烟测试，不追求严谨方向控制。
    spawn_x = drone_pose.position.x_val + args.spawn_offset
    spawn_y = drone_pose.position.y_val
    spawn_z = drone_pose.position.z_val + args.spawn_z_delta

    spawn_pose = airsim.Pose(
        airsim.Vector3r(spawn_x, spawn_y, spawn_z),
        airsim.to_quaternion(0, 0, math.radians(args.spawn_yaw_deg)),
    )
    report.spawn_pose_world = _pose_to_dict(spawn_pose)

    spawn_name = args.object_name or f"flyseek_smoke_{int(time.time())}"
    report.spawn_name = spawn_name

    # ---- 4. spawn the humanoid -------------------------------------------
    # 当 List API 不可用时，逐个尝试候选直到成功
    candidate_list = [asset_used] if args.asset else (spawnable if isinstance(spawnable, list) else [asset_used])
    created_name: str = ""
    last_err: Exception | None = None
    for cand in candidate_list:
        try:
            ret = client.simSpawnObject(
                object_name=spawn_name,
                asset_name=cand,
                pose=spawn_pose,
                scale=airsim.Vector3r(1.0, 1.0, 1.0),
                physics_enabled=False,
                is_blueprint=True,
            )
            print(f"[try] asset='{cand}' → return='{ret}'")
            if ret:
                created_name = ret
                asset_used = cand
                report.asset_used = cand
                print(f"[ok] spawned: actor='{created_name}' (from asset '{cand}')")
                break
        except Exception as e:
            last_err = e
            print(f"[err] asset='{cand}' raised {type(e).__name__}: {e}")
            continue

    if not created_name:
        msg = f"All spawn candidates failed: {candidate_list}"
        if last_err:
            msg += f" — last error: {last_err}"
        msg += "\n  Hint: 用 `python scripts/diagnose_airsim.py` 查 pak 内真实 BP 名"
        report.errors.append(msg)
        return report

    time.sleep(args.spawn_settle_s)  # 让物理/动画稳定一拍

    # ---- 5. set camera + capture -----------------------------------------
    try:
        # OpenFly 的默认前向相机叫 'front_custom'，但兜底也用 '0'
        cam_names_try = [args.camera_name, "front_custom", "0"]
        cam_pose = airsim.Pose(
            airsim.Vector3r(0, 0, 0),
            airsim.to_quaternion(math.radians(args.camera_pitch_deg), 0, 0),
        )
        chosen_cam: str | None = None
        for cam in cam_names_try:
            if not cam:
                continue
            try:
                client.simSetCameraPose(cam, cam_pose)
                chosen_cam = cam
                break
            except Exception:
                continue
        if chosen_cam is None:
            report.warnings.append("simSetCameraPose 全部失败；将使用相机默认姿态。")
            chosen_cam = args.camera_name or "front_custom"
        else:
            print(f"[ok] camera '{chosen_cam}' pitch set to {args.camera_pitch_deg}°")
    except Exception as e:
        report.warnings.append(f"simSetCameraPose error: {e}")

    requests = [
        airsim.ImageRequest(chosen_cam, airsim.ImageType.Scene, False, False),
        airsim.ImageRequest(chosen_cam, airsim.ImageType.DepthPlanar, True, False),
        airsim.ImageRequest(chosen_cam, airsim.ImageType.Segmentation, False, False),
    ]

    try:
        responses = client.simGetImages(requests)
    except Exception as e:
        report.errors.append(f"simGetImages failed: {e}")
        responses = []

    out_dir: Path = args.output / report.timestamp.replace(":", "-")
    saved: list[str] = []
    for resp, kind, ext in zip(
        responses,
        ("rgb", "depth", "segmentation"),
        ("png", "png", "png"),
    ):
        out_path = out_dir / f"{kind}.{ext}"
        if _save_image(resp, out_path, kind):
            saved.append(str(out_path))
            print(f"[ok] saved {kind}: {out_path}")
        else:
            report.warnings.append(f"{kind} 图像为空或保存失败")

    report.images_saved = saved

    # ---- 6. destroy spawned object ---------------------------------------
    try:
        ok = client.simDestroyObject(created_name or spawn_name)
        if ok:
            print(f"[ok] destroyed: {created_name or spawn_name}")
        else:
            report.warnings.append(f"simDestroyObject returned False for {created_name}")
    except Exception as e:
        report.warnings.append(f"simDestroyObject error: {e}")

    report.success = (len(saved) > 0) and (not report.errors)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="FlySeek pak-overlay end-to-end smoke test.")
    parser.add_argument("--airsim-ip", default=os.environ.get("AIRSIM_IP", "127.0.0.1"))
    parser.add_argument("--airsim-port", type=int, default=int(os.environ.get("AIRSIM_RPC_PORT", 41451)))
    parser.add_argument("--asset", default=None, help="Specific asset name to spawn (default: first BP_FlySeek*).")
    parser.add_argument("--object-name", default=None, help="Runtime object name (default: auto-timestamp).")
    parser.add_argument("--spawn-offset", type=float, default=10.0, help="Forward distance (m) from drone (NED +X).")
    parser.add_argument("--spawn-yaw-deg", type=float, default=180.0, help="Spawned human yaw (deg, world frame). 180=facing drone.")
    parser.add_argument("--spawn-z-delta", type=float, default=0.0, help="Z offset (NED +Z=down) from drone height.")
    parser.add_argument("--spawn-settle-s", type=float, default=0.5, help="Sleep after spawn before capturing.")
    parser.add_argument("--camera-name", default="front_custom", help="AirSim camera name to use.")
    parser.add_argument("--camera-pitch-deg", type=float, default=15.0, help="Camera pitch downward in degrees.")
    parser.add_argument(
        "--fallback-candidates",
        nargs="+",
        default=[
            "BP_FlySeekHumanBase",
            "BP_FlySeek_Char_03_Sophie",
            "BP_FlySeekHuman_03",
            "BP_FlySeekHuman",
            "FlySeekHumanBase",
        ],
        help="当 simListAssets 返回空时，依次尝试这些 BP 名字。",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=REPO_ROOT / "flyseek_extend" / "output" / "smoke_test",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=30.0,
        help="整个 smoke test 的硬超时（秒）。AirVLN 若中途崩溃，避免 RPC 永久阻塞。",
    )
    args = parser.parse_args()

    import signal

    def _on_timeout(_sig, _frm):
        print(f"\n[FATAL] smoke test timed out after {args.timeout}s — "
              "AirVLN 可能已 SEGV crash。请查 ~/.config/Epic/AirVLN/Saved/Crashes/。", flush=True)
        sys.exit(124)

    signal.signal(signal.SIGALRM, _on_timeout)
    signal.alarm(int(args.timeout))

    args.output.mkdir(parents=True, exist_ok=True)

    report = run_smoke_test(args)

    # Persist
    out_dir = args.output / report.timestamp.replace(":", "-")
    out_dir.mkdir(parents=True, exist_ok=True)
    summary_path = out_dir / "summary.json"
    with summary_path.open("w", encoding="utf-8") as f:
        json.dump(asdict(report), f, indent=2, ensure_ascii=False)

    # Human-readable
    print("\n" + "=" * 64)
    print(f"SMOKE TEST RESULT — {'PASS' if report.success else 'FAIL'}")
    print("=" * 64)
    print(f"FlySeek assets visible : {len(report.flyseek_assets)}")
    for a in report.flyseek_assets[:8]:
        print(f"                          - {a}")
    if len(report.flyseek_assets) > 8:
        print(f"                          ... +{len(report.flyseek_assets) - 8} more")
    print(f"Asset spawned          : {report.asset_used}")
    print(f"Spawn pose (NED)       : {report.spawn_pose_world}")
    print(f"Images saved           : {len(report.images_saved)}")
    for p in report.images_saved:
        print(f"                          - {p}")
    if report.warnings:
        print(f"\nWarnings ({len(report.warnings)}):")
        for w in report.warnings:
            print(f"  - {w}")
    if report.errors:
        print(f"\nErrors ({len(report.errors)}):")
        for e in report.errors:
            print(f"  - {e}")
    print(f"\nFull JSON summary      : {summary_path}")
    print("=" * 64)

    return 0 if report.success else 1


if __name__ == "__main__":
    sys.exit(main())

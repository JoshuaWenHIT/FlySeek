"""Batch episode generation for FlySeek-Bench.

Runs N episodes through :func:`flyseek.pipeline.single_episode.run_episode`,
distributing a difficulty mix and writing each episode into the canonical
``output/trajectories/<env>/<difficulty>/<traj_id>/`` layout, plus a manifest.

This requires a running AirVLN/AirSim instance (the per-episode loop teleports
and captures). It is intentionally single-process; multi-worker concurrency
(SKILL §7.1) can wrap this later.
"""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from flyseek.bench.validate_episode import validate_episode
from flyseek.pipeline.single_episode import (
    DEFAULT_TRAJ_ROOT,
    canonical_episode_dir,
    run_episode,
)

DEFAULT_DIFFICULTY_MIX = {"easy": 1, "medium": 1, "hard": 1}
DEFAULT_CONFIG_PATH = Path(__file__).resolve().parents[2] / "configs" / "benchmark.yaml"
DEFAULT_BEHAVIOR_BY_DIFFICULTY = {
    "easy": "direct_escape",
    "medium": "sharp_turn",
    "hard": "occlusion_seeking",
}


@dataclass
class BatchConfig:
    episodes: int = 3
    env: str = "env_airsim_16"
    difficulty_mix: dict[str, int] = field(
        default_factory=lambda: dict(DEFAULT_DIFFICULTY_MIX)
    )
    seed: int = 42
    traj_root: Path = DEFAULT_TRAJ_ROOT
    base_overrides: dict[str, Any] = field(default_factory=dict)
    phase: str = "small"
    dry_run: bool = False
    resume: bool = False
    validate_only: bool = False
    retries: int = 1
    workers: int = 1
    worker_index: int = 0
    dry_run_frames: int = 60
    config_path: Path | None = None

    @classmethod
    def from_yaml(
        cls,
        path: str | Path = DEFAULT_CONFIG_PATH,
        *,
        phase: str | None = None,
        episodes: int | None = None,
        env: str | None = None,
        seed: int | None = None,
        traj_root: str | Path | None = None,
        dry_run: bool = False,
        resume: bool = False,
        validate_only: bool = False,
        retries: int = 1,
        workers: int = 1,
        worker_index: int = 0,
        dry_run_frames: int = 60,
    ) -> "BatchConfig":
        import yaml  # type: ignore

        path = Path(path)
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        selected_phase = str(phase or raw.get("phase") or "small")
        phases = raw.get("phases") or {}
        phase_cfg = phases.get(selected_phase) or {}
        count = int(episodes if episodes is not None else phase_cfg.get("episodes", 3))
        render = dict(raw.get("render") or {})
        base_overrides = {
            "tick_hz": float(render["tick_hz"]) if render.get("tick_hz") else None,
            "duration": float(render["duration_s"]) if render.get("duration_s") else None,
            "modalities_stride": int(render["modalities_stride"])
            if render.get("modalities_stride") else None,
            "topdown": bool(render.get("topdown", True)),
        }
        base_overrides = {key: value for key, value in base_overrides.items()
                          if value is not None}
        return cls(
            episodes=count,
            env=str(env or raw.get("env") or "env_airsim_16"),
            difficulty_mix={
                str(key): int(value)
                for key, value in (raw.get("difficulty_mix") or DEFAULT_DIFFICULTY_MIX).items()
            },
            seed=int(seed if seed is not None else raw.get("seed", 42)),
            traj_root=Path(traj_root) if traj_root else DEFAULT_TRAJ_ROOT,
            base_overrides=base_overrides,
            phase=selected_phase,
            dry_run=bool(dry_run),
            resume=bool(resume),
            validate_only=bool(validate_only),
            retries=max(0, int(retries)),
            workers=max(1, int(workers)),
            worker_index=max(0, int(worker_index)),
            dry_run_frames=max(1, int(dry_run_frames)),
            config_path=path,
        )


def _difficulty_schedule(mix: dict[str, int], n: int) -> list[str]:
    """Round-robin a weighted difficulty mix into a length-n schedule."""
    expanded: list[str] = []
    for diff, weight in mix.items():
        expanded.extend([diff] * max(0, int(weight)))
    if not expanded:
        expanded = ["medium"]
    return [expanded[i % len(expanded)] for i in range(n)]


def _episode_overrides(env: str, difficulty: str, seed: int,
                       base: dict[str, Any]) -> dict[str, Any]:
    """Map a difficulty label to demo args (tracking-difficulty preset + scenario)."""
    overrides = dict(base)
    overrides.setdefault("env", env)
    overrides.setdefault("seed", seed)
    overrides.setdefault("auto_from_scout", True)
    if difficulty == "easy":
        overrides.update(scenario="hide_seek", tracking_difficulty="easy")
    elif difficulty == "medium":
        overrides.update(scenario="hide_seek", tracking_difficulty="medium")
    else:  # hard == hide_seek de-facto hard tier
        overrides.update(scenario="hide_seek", tracking_difficulty="hard")
    return overrides


def _git_revision() -> str:
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "HEAD"],
            cwd=Path(__file__).resolve().parents[3],
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def _run_dry_episode(
    cfg: BatchConfig,
    *,
    difficulty: str,
    traj_id: str,
    seed: int,
    ep_dir: Path,
) -> dict[str, Any]:
    from flyseek_bench.run_generate_episodes import generate_episode

    render = {
        "tick_hz": float(cfg.base_overrides.get("tick_hz", 20.0)),
        "duration_s": cfg.base_overrides.get("duration"),
        "num_frames": cfg.dry_run_frames,
        "step_dt": 1.0 / float(cfg.base_overrides.get("tick_hz", 20.0)),
        "follow_distance_m": 12.0,
        "follow_altitude_m": 18.0,
        "camera_hfov_deg": 70.0,
        "image_width": 256,
        "image_height": 144,
    }
    raw_cfg = {
        "scene_id": cfg.env,
        "difficulty": difficulty,
        "behavior": DEFAULT_BEHAVIOR_BY_DIFFICULTY.get(difficulty, "direct_escape"),
        "seed": seed,
        "num_episodes": 1,
        "output_dir": str(ep_dir.parent),
        "episode_id": traj_id,
        "dry_run": True,
        "render": render,
    }
    report = generate_episode(raw_cfg, 0, seed)
    return {
        "traj_id": traj_id,
        "difficulty": difficulty,
        "episode_dir": str(ep_dir),
        "success": bool(report.get("passed")),
        "frames": int(report.get("n_frames", 0)),
        "errors": list(report.get("issues") or []),
    }


def _write_manifest_atomic(path: Path, manifest: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def run_batch(cfg: BatchConfig, *, batch_id: str | None = None) -> dict:
    """Generate ``cfg.episodes`` episodes and return a manifest dict."""
    batch_id = batch_id or datetime.now().strftime("%Y-%m-%dT%H-%M-%S")
    schedule = _difficulty_schedule(cfg.difficulty_mix, cfg.episodes)
    if cfg.worker_index >= cfg.workers:
        raise ValueError("worker_index must be smaller than workers")

    shard_suffix = f"_shard{cfg.worker_index:03d}" if cfg.workers > 1 else ""
    manifest_path = (
        cfg.traj_root / cfg.env / f"batch_{batch_id}{shard_suffix}_manifest.json"
    )
    previous: dict[str, dict[str, Any]] = {}
    if cfg.resume and manifest_path.exists():
        try:
            old = json.loads(manifest_path.read_text(encoding="utf-8"))
            previous = {str(item["traj_id"]): item for item in old.get("results", [])}
        except (OSError, json.JSONDecodeError, KeyError):
            previous = {}

    results: list[dict] = []
    for i, difficulty in enumerate(schedule):
        if i % cfg.workers != cfg.worker_index:
            continue
        traj_id = f"{batch_id}_{i:05d}"
        overrides = _episode_overrides(
            cfg.env, difficulty, cfg.seed + i, cfg.base_overrides
        )
        ep_dir = canonical_episode_dir(
            env=cfg.env, difficulty=difficulty, traj_id=traj_id,
            traj_root=cfg.traj_root,
        )
        complete_marker = ep_dir / ".complete.json"
        if cfg.resume and ep_dir.exists():
            if previous.get(traj_id, {}).get("success"):
                results.append(previous[traj_id])
                continue
            if complete_marker.exists():
                try:
                    completed = json.loads(complete_marker.read_text(encoding="utf-8"))
                    if completed.get("success"):
                        results.append(completed)
                        continue
                except (OSError, json.JSONDecodeError):
                    pass
        if cfg.validate_only:
            validation = validate_episode(ep_dir)
            results.append({
                "traj_id": traj_id,
                "difficulty": difficulty,
                "episode_dir": str(ep_dir),
                "success": bool(validation["passed"]),
                "frames": 0,
                "errors": list(validation["issues"]),
            })
            continue
        result: dict[str, Any] | None = None
        for attempt in range(cfg.retries + 1):
            try:
                if cfg.dry_run:
                    result = _run_dry_episode(
                        cfg, difficulty=difficulty, traj_id=traj_id,
                        seed=cfg.seed + i, ep_dir=ep_dir,
                    )
                else:
                    report = run_episode(
                        overrides, traj_id=traj_id, traj_root=cfg.traj_root,
                    )
                    validation = validate_episode(ep_dir)
                    result = {
                        "traj_id": traj_id,
                        "difficulty": difficulty,
                        "episode_dir": str(ep_dir),
                        "success": bool(report.success and validation["passed"]),
                        "frames": int(report.frames_captured),
                        "errors": list(report.errors) + list(validation["issues"]),
                    }
                result["attempts"] = attempt + 1
                if result["success"]:
                    break
            except Exception as exc:  # keep the batch going on a single failure
                result = {
                    "traj_id": traj_id,
                    "difficulty": difficulty,
                    "episode_dir": str(ep_dir),
                    "success": False,
                    "frames": 0,
                    "attempts": attempt + 1,
                    "errors": [f"{type(exc).__name__}: {exc}"],
                }
        assert result is not None
        results.append(result)
        marker_name = ".complete.json" if result["success"] else ".failed.json"
        _write_manifest_atomic(ep_dir / marker_name, result)

        partial = {
            "batch_id": batch_id,
            "env": cfg.env,
            "phase": cfg.phase,
            "episodes": cfg.episodes,
            "difficulty_mix": cfg.difficulty_mix,
            "traj_root": str(cfg.traj_root),
            "dry_run": cfg.dry_run,
            "workers": cfg.workers,
            "worker_index": cfg.worker_index,
            "git_revision": _git_revision(),
            "results": results,
        }
        _write_manifest_atomic(manifest_path, partial)

    manifest = {
        "batch_id": batch_id,
        "env": cfg.env,
        "phase": cfg.phase,
        "episodes": cfg.episodes,
        "difficulty_mix": cfg.difficulty_mix,
        "traj_root": str(cfg.traj_root),
        "dry_run": cfg.dry_run,
        "workers": cfg.workers,
        "worker_index": cfg.worker_index,
        "git_revision": _git_revision(),
        "config_path": str(cfg.config_path) if cfg.config_path else None,
        "results": results,
    }
    _write_manifest_atomic(manifest_path, manifest)
    manifest["manifest_path"] = str(manifest_path)
    return manifest


__all__ = ["BatchConfig", "run_batch", "DEFAULT_DIFFICULTY_MIX"]

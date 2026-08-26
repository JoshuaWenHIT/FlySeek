"""Canonical episode discovery and compatibility readers.

The benchmark layout (``metadata.json`` + ``frames.jsonl``) is authoritative.
Legacy OpenFly-shaped files remain supported as sidecars so older captures can
still be evaluated and converted.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

CANONICAL_REQUIRED_FILES = (
    "metadata.json",
    "frames.jsonl",
    "trajectories.json",
    "instruction.json",
    "metrics.json",
)
CANONICAL_RECOMMENDED_FILES = ("visibility.json", "config.yaml")


def read_json(path: str | Path, default: Any = None) -> Any:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


def read_jsonl(path: str | Path) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    try:
        lines = Path(path).read_text(encoding="utf-8").splitlines()
    except OSError:
        return records
    for line in lines:
        if not line.strip():
            continue
        try:
            value = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            records.append(value)
    return records


def is_episode_dir(path: str | Path) -> bool:
    path = Path(path)
    return (
        (path / "metadata.json").exists()
        and (path / "frames.jsonl").exists()
    ) or (path / "flyseek_meta.jsonl").exists()


def find_episode_dirs(root: str | Path) -> list[Path]:
    """Discover canonical episodes first, then legacy-only episodes."""

    root = Path(root)
    if is_episode_dir(root):
        return [root]
    canonical = {
        p.parent
        for p in root.rglob("metadata.json")
        if (p.parent / "frames.jsonl").exists()
    }
    legacy = {p.parent for p in root.rglob("flyseek_meta.jsonl")}
    return sorted(canonical | legacy)


def canonical_instruction(record: dict[str, Any], episode_id: str) -> dict[str, Any]:
    """Normalize both instruction generators to one stable schema."""

    instructions = [
        str(value).strip()
        for value in record.get("instructions", [])
        if str(value).strip()
    ]
    has_primary = "instruction" in record
    primary = str(record.get("instruction", "")).strip()
    if not has_primary and instructions:
        primary = instructions[0]
    if primary and primary not in instructions:
        instructions.insert(0, primary)
    normalized = dict(record)
    normalized.update({
        "episode_id": str(record.get("episode_id") or episode_id),
        "instruction": primary,
        "instructions": instructions,
        "tier": str(record.get("tier") or record.get("difficulty_level") or ""),
        "appearance": str(record.get("appearance") or ""),
        "behavior": record.get("behavior") or {
            "type": record.get("behavior_type", ""),
        },
        "backend": str(record.get("backend") or "template"),
        "rejected": list(record.get("rejected") or []),
        "extra": {
            key: value
            for key, value in record.items()
            if key not in {
                "episode_id", "instruction", "instructions", "tier",
                "appearance", "behavior", "backend", "rejected",
            }
        },
    })
    return normalized


def load_tracking_records(episode_dir: str | Path) -> list[dict[str, Any]]:
    """Return records in the shape consumed by ``flyseek.eval.metrics``."""

    episode_dir = Path(episode_dir)
    legacy = read_jsonl(episode_dir / "flyseek_meta.jsonl")
    if legacy:
        return legacy

    records: list[dict[str, Any]] = []
    for frame in read_jsonl(episode_dir / "frames.jsonl"):
        target_pose = frame.get("target_pose") or [0.0, 0.0, 0.0, 0.0]
        target_vel = frame.get("target_velocity") or [0.0, 0.0, 0.0]
        records.append({
            "frame_idx": frame.get("frame_id", frame.get("step_index", 0)),
            "timestamp": frame.get("timestamp", 0.0),
            "difficulty": frame.get("difficulty_level", ""),
            "target_visible": bool(frame.get("target_visible", False)),
            "target_state": {
                "pos": list(target_pose)[:3],
                "vel": list(target_vel)[:3],
                "is_in_fov": bool(frame.get("target_visible", False)),
                "is_occluded": frame.get("line_of_sight_clear") is False,
                "bbox_2d": (frame.get("extra") or {}).get("bbox_2d"),
            },
            "agent_decision": {
                **((frame.get("extra") or {}).get("agent_decision") or {}),
                "collision": bool(frame.get("collision", False)),
            },
        })
    return records


def ensure_canonical_images(episode_dir: str | Path) -> int:
    """Populate ``images/frame_XXXX.png`` and rewrite frame image paths.

    Existing canonical images are reused. Sources are resolved from the current
    frame record, ``frames/frame_*_rgb.png``, then ``image_*.png``.
    """

    episode_dir = Path(episode_dir)
    frames_path = episode_dir / "frames.jsonl"
    frames = read_jsonl(frames_path)
    if not frames:
        return 0
    images_dir = episode_dir / "images"
    images_dir.mkdir(parents=True, exist_ok=True)
    rgb_frames = sorted((episode_dir / "frames").glob("frame_*_rgb.png"))
    openfly_images = sorted(episode_dir.glob("image_*.png"))
    copied = 0
    for index, frame in enumerate(frames):
        destination = images_dir / f"frame_{index:04d}.png"
        source = episode_dir / str(frame.get("image_path", ""))
        candidates = [
            source,
            rgb_frames[index] if index < len(rgb_frames) else None,
            openfly_images[index] if index < len(openfly_images) else None,
        ]
        if not destination.exists():
            selected = next(
                (candidate for candidate in candidates if candidate and candidate.exists()),
                None,
            )
            if selected is not None and selected != destination:
                shutil.copy2(selected, destination)
                copied += 1
        frame["image_path"] = f"images/{destination.name}"
    frames_path.write_text(
        "".join(json.dumps(frame, ensure_ascii=False) + "\n" for frame in frames),
        encoding="utf-8",
    )
    return copied


__all__ = [
    "CANONICAL_REQUIRED_FILES",
    "CANONICAL_RECOMMENDED_FILES",
    "canonical_instruction",
    "ensure_canonical_images",
    "find_episode_dirs",
    "is_episode_dir",
    "load_tracking_records",
    "read_json",
    "read_jsonl",
]

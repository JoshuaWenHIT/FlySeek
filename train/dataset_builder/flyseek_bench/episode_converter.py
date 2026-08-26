"""Pure-Python conversion from canonical FlySeek episodes to RLDS examples."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

ACTION_LABELS = (
    "delta_x",
    "delta_y",
    "delta_z",
    "delta_yaw",
    "target_vx",
    "target_vy",
    "target_vz",
    "target_in_fov",
)


def _read_json(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return records
    for line in lines:
        try:
            value = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            records.append(value)
    return records


def _pose_xyzyaw(value: Any) -> np.ndarray:
    if isinstance(value, dict):
        if "pos" in value:
            pos = list(value["pos"])
            yaw = value.get("yaw", value.get("heading", 0.0))
        else:
            pos = [value.get("x", 0.0), value.get("y", 0.0), value.get("z", 0.0)]
            yaw = value.get("yaw", value.get("heading", 0.0))
        return np.asarray([*pos[:3], yaw], dtype=np.float32)
    arr = np.asarray(value or [0.0, 0.0, 0.0, 0.0], dtype=np.float32).reshape(-1)
    out = np.zeros(4, dtype=np.float32)
    out[: min(4, arr.size)] = arr[:4]
    return out


def _vec3(value: Any) -> np.ndarray:
    if isinstance(value, dict):
        return np.asarray(
            [value.get("x", 0.0), value.get("y", 0.0), value.get("z", 0.0)],
            dtype=np.float32,
        )
    arr = np.asarray(value or [0.0, 0.0, 0.0], dtype=np.float32).reshape(-1)
    out = np.zeros(3, dtype=np.float32)
    out[: min(3, arr.size)] = arr[:3]
    return out


def _wrap_pi(value: float) -> float:
    return float((value + math.pi) % (2.0 * math.pi) - math.pi)


def _instruction(episode_dir: Path, metadata: dict[str, Any]) -> str:
    record = _read_json(episode_dir / "instruction.json", {})
    if "instruction" in record:
        text = str(record.get("instruction", "")).strip()
    else:
        candidates = record.get("instructions") or []
        text = str(candidates[0]).strip() if candidates else ""
    return text or str(metadata.get("instruction", "")).strip()


def _resolve_image(episode_dir: Path, frame: dict[str, Any], index: int) -> Path:
    candidates = [
        episode_dir / str(frame.get("image_path", "")),
        episode_dir / "images" / f"frame_{index:04d}.png",
        episode_dir / f"image_{index}.png",
    ]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    raise FileNotFoundError(f"missing RGB image for frame {index} in {episode_dir}")


def _load_image(path: Path, image_size: tuple[int, int]) -> np.ndarray:
    width, height = image_size
    with Image.open(path) as image:
        image = image.convert("RGB").resize((width, height), Image.Resampling.BILINEAR)
        return np.asarray(image, dtype=np.uint8)


def _action_history(actions: list[np.ndarray], index: int) -> str:
    if index <= 0:
        return " "
    summaries: list[str] = []
    for action in actions[:index]:
        translation = float(np.linalg.norm(action[:3]))
        if abs(float(action[3])) > 0.05:
            label = "turn"
        elif translation > 0.05:
            label = "track"
        else:
            label = "hold"
        if not summaries or summaries[-1] != label:
            summaries.append(label)
    return " then ".join(summaries) or " "


def compute_actions(frames: list[dict[str, Any]]) -> list[np.ndarray]:
    actions: list[np.ndarray] = []
    previous_pose: np.ndarray | None = None
    for frame in frames:
        pose = _pose_xyzyaw(frame.get("uav_pose"))
        target_velocity = _vec3(frame.get("target_velocity"))
        delta = np.zeros(4, dtype=np.float32)
        if previous_pose is not None:
            delta[:3] = pose[:3] - previous_pose[:3]
            delta[3] = _wrap_pi(float(pose[3] - previous_pose[3]))
        action = np.concatenate([
            delta,
            target_velocity,
            np.asarray([float(bool(frame.get("target_visible", False)))], dtype=np.float32),
        ]).astype(np.float32)
        actions.append(action)
        previous_pose = pose
    return actions


def convert_episode(
    episode_dir: str | Path,
    *,
    image_size: tuple[int, int] = (224, 224),
) -> dict[str, Any]:
    """Convert one canonical episode to a TFDS-compatible Python example."""

    episode_dir = Path(episode_dir)
    metadata = _read_json(episode_dir / "metadata.json", {})
    frames = _read_jsonl(episode_dir / "frames.jsonl")
    if not frames:
        raise ValueError(f"episode has no canonical frames: {episode_dir}")
    instruction = _instruction(episode_dir, metadata)
    if not instruction:
        raise ValueError(f"episode has no language instruction: {episode_dir}")

    images = [
        _load_image(_resolve_image(episode_dir, frame, index), image_size)
        for index, frame in enumerate(frames)
    ]
    actions = compute_actions(frames)
    steps: list[dict[str, Any]] = []
    last = len(frames) - 1
    for index, action in enumerate(actions):
        prior_1 = max(0, index - 1)
        prior_2 = max(0, index - 2)
        steps.append({
            "action": action,
            "action_valid_mask": np.ones(8, dtype=bool),
            "history": _action_history(actions, index),
            "is_terminal": index == last,
            "is_last": index == last,
            "language_instruction": instruction,
            "observation": {
                "image_1": images[index],
                "image_2": images[prior_1],
                "image_3": images[prior_2],
            },
            "is_first": index == 0,
            "discount": np.float32(1.0),
            "reward": np.float32(0.0),
        })

    return {
        "steps": steps,
        "episode_metadata": {
            "has_image_0": False,
            "has_image_1": True,
            "has_image_2": True,
            "has_image_3": True,
            "has_language": True,
            "file_path": str(episode_dir.resolve()),
            "episode_id": str(metadata.get("episode_id") or episode_dir.name),
            "scene_id": str(metadata.get("scene_id") or ""),
            "difficulty": str(metadata.get("difficulty_level") or ""),
            "behavior": str(metadata.get("target_behavior_type") or ""),
            "action_labels": list(ACTION_LABELS),
        },
    }


def find_canonical_episodes(root: str | Path) -> list[Path]:
    root = Path(root)
    if (root / "metadata.json").exists() and (root / "frames.jsonl").exists():
        return [root]
    return sorted(
        path.parent
        for path in root.rglob("metadata.json")
        if (path.parent / "frames.jsonl").exists()
    )


__all__ = [
    "ACTION_LABELS",
    "compute_actions",
    "convert_episode",
    "find_canonical_episodes",
]

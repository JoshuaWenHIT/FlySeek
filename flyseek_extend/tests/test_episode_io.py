from __future__ import annotations

import json

from flyseek.bench.episode_io import (
    canonical_instruction,
    ensure_canonical_images,
    find_episode_dirs,
    load_tracking_records,
)
from flyseek.eval.episode_eval import evaluate_episode


def test_instruction_normalization_keeps_primary():
    record = canonical_instruction(
        {"instructions": ["Track the red car.", "Keep observing the red car."]},
        "ep-1",
    )
    assert record["episode_id"] == "ep-1"
    assert record["instruction"] == "Track the red car."
    assert len(record["instructions"]) == 2


def test_canonical_frames_can_be_evaluated(tmp_path):
    episode = tmp_path / "episode"
    episode.mkdir()
    (episode / "metadata.json").write_text("{}")
    frames = [
        {"frame_id": 0, "timestamp": 0.0, "target_visible": True, "collision": False},
        {"frame_id": 1, "timestamp": 0.1, "target_visible": False, "collision": False},
        {"frame_id": 2, "timestamp": 0.2, "target_visible": True, "collision": False},
    ]
    (episode / "frames.jsonl").write_text(
        "".join(json.dumps(frame) + "\n" for frame in frames)
    )
    assert find_episode_dirs(tmp_path) == [episode]
    assert len(load_tracking_records(episode)) == 3
    metrics = evaluate_episode(episode)
    assert metrics.frames == 3
    assert metrics.redetection_events == 1


def test_ensure_canonical_images_rewrites_paths(tmp_path):
    episode = tmp_path / "episode"
    episode.mkdir()
    (episode / "metadata.json").write_text("{}")
    (episode / "image_0.png").write_bytes(b"png")
    (episode / "frames.jsonl").write_text(json.dumps({
        "frame_id": 0,
        "image_path": "missing.png",
    }) + "\n")
    assert ensure_canonical_images(episode) == 1
    assert (episode / "images" / "frame_0000.png").read_bytes() == b"png"
    frame = json.loads((episode / "frames.jsonl").read_text())
    assert frame["image_path"] == "images/frame_0000.png"

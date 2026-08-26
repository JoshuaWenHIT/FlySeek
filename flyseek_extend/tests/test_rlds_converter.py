from __future__ import annotations

import numpy as np

from flyseek_bench.run_generate_episodes import main as generate_main
from train.dataset_builder.flyseek_bench.episode_converter import (
    ACTION_LABELS,
    convert_episode,
)


def test_canonical_episode_converts_to_flyseek_rlds(tmp_path):
    rc = generate_main([
        "--scene_id", "unit_rlds",
        "--difficulty", "medium",
        "--behavior", "sharp_turn",
        "--seed", "17",
        "--num_episodes", "1",
        "--output_dir", str(tmp_path),
        "--dry_run",
    ])
    assert rc == 0
    episode = next(path for path in tmp_path.iterdir() if path.is_dir())
    example = convert_episode(episode, image_size=(32, 32))
    steps = example["steps"]
    assert steps
    assert steps[0]["action"].shape == (8,)
    assert np.allclose(steps[0]["action"][:4], 0.0)
    assert steps[0]["observation"]["image_1"].shape == (32, 32, 3)
    assert steps[-1]["is_terminal"] is True
    assert steps[-1]["action"][7] in (0.0, 1.0)
    assert example["episode_metadata"]["action_labels"] == list(ACTION_LABELS)
    assert example["episode_metadata"]["has_language"] is True

"""Load episodes from disk and score them with the tracking metrics."""

from __future__ import annotations

from pathlib import Path

from flyseek.bench.episode_io import find_episode_dirs, load_tracking_records
from flyseek.eval.metrics import (
    EpisodeMetrics,
    aggregate_metrics,
    compute_episode_metrics,
)


def evaluate_episode(episode_dir: Path) -> EpisodeMetrics:
    meta = load_tracking_records(episode_dir)
    return compute_episode_metrics(meta)


def evaluate_batch(root: Path) -> dict:
    """Evaluate every episode under ``root``; return a SKILL §7.3-style report."""
    root = Path(root)
    episodes = find_episode_dirs(root)
    per_episode: list[EpisodeMetrics] = []
    details: list[dict] = []
    for ep in episodes:
        m = evaluate_episode(ep)
        per_episode.append(m)
        details.append({"episode_dir": str(ep), **m.as_dict()})

    return {
        "root": str(root),
        "summary": aggregate_metrics(per_episode),
        "episodes": details,
    }


__all__ = [
    "find_episode_dirs",
    "evaluate_episode",
    "evaluate_batch",
]

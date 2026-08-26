"""FlySeek tracking-evaluation metrics (paper §3 evaluation).

Computes Track-AUC, Lost-Rate, Redetection-Time, Collision-Rate and FOV-keep
from generated episodes' ``flyseek_meta.jsonl``.
"""

from flyseek.eval.metrics import (
    EpisodeMetrics,
    aggregate_metrics,
    compute_episode_metrics,
)

__all__ = [
    "EpisodeMetrics",
    "compute_episode_metrics",
    "aggregate_metrics",
]

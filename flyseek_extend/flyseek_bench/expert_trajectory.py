"""``flyseek_bench.expert_trajectory`` — re-export of
:mod:`flyseek.bench.expert_trajectory`.

The canonical visibility-aware expert viewpoint planner lives under
``flyseek.bench.expert_trajectory`` (consistent with the package layout:
``flyseek.eval``, ``flyseek.instruction``, ``flyseek.pipeline``). This thin shim
exposes it at the documented ``flyseek_bench.expert_trajectory`` import path and
is safe to import without a simulator.

The planner produces a *reference* (expert) UAV viewpoint sequence saved as
benchmark annotation in ``trajectories.json`` (it does not control the UAV). It
is **visibility-aware and preemptive**: at each planning step it samples candidate
UAV viewpoints around the target and scores them over a short horizon of the
target's *upcoming* positions (offline oracle lookahead), so the chosen viewpoint
anticipates where the target is going / where it may be occluded — not a
shortest-path follow.

Scoring objective (higher is better)::

    score = alpha * expected_visibility
          - beta  * occlusion_risk
          - gamma * distance_cost
          - eta   * collision_risk
          - mu    * smoothness_cost

Geometry uses the PCD occupancy map when available (LoS / occlusion / collision).
When occupancy is absent, documented fallbacks are used (occlusion_risk -> 0.0,
collision_risk -> altitude-floor check only, visibility -> range + FOV only).

Saved record keys: ``uav_trajectory``, ``target_trajectory``,
``expert_viewpoints``, ``selected_scores`` (+ ``config``, ``occupancy_available``,
``preemptive_horizon_steps``).
"""

from __future__ import annotations

import sys
from pathlib import Path

# Allow ``import flyseek_bench.expert_trajectory`` / file-path execution from any
# cwd by making ``flyseek_extend`` importable so ``flyseek.bench`` resolves.
_FLYSEEK_EXTEND = Path(__file__).resolve().parents[1]
if str(_FLYSEEK_EXTEND) not in sys.path:
    sys.path.insert(0, str(_FLYSEEK_EXTEND))

from flyseek.bench.expert_trajectory import (  # noqa: E402,F401
    ExpertTrajectoryConfig,
    ExpertViewpointPlanner,
    build_expert_trajectory_for_episode,
    save_trajectories,
)

__all__ = [
    "ExpertTrajectoryConfig",
    "ExpertViewpointPlanner",
    "build_expert_trajectory_for_episode",
    "save_trajectories",
]

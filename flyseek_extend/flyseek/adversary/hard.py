"""Hard adversary: cover-seeking evasion with deterministic fallback."""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from flyseek.adapters.pcd_occupancy import PcdOccupancyMap

from .base import AgentAction, DroneState, PlayBox, TargetState, bearing_xy
from .medium import DEFAULTS as MEDIUM_DEFAULTS
from .medium import SCurveEvasionAgent

DEFAULTS: dict[str, Any] = {
    **MEDIUM_DEFAULTS,
    "evade_speed": 4.0,
    "panic_speed": 5.0,
    "goal_refresh_s": 5.0,
    "goal_reached_m": 3.0,
    "hide_search_radius_m": 32.0,
    "min_hide_dist_m": 8.0,
}


class CoverSeekingAgent(SCurveEvasionAgent):
    """Seek a PCD-occluded street point; fall back to S-curve evasion."""

    def __init__(
        self,
        config: dict[str, Any] | None = None,
        play_box: PlayBox | None = None,
        rng: np.random.Generator | None = None,
        occupancy: PcdOccupancyMap | None = None,
    ) -> None:
        super().__init__({**DEFAULTS, **(config or {})}, play_box=play_box, rng=rng)
        self.occupancy = occupancy
        self._hide_goal: np.ndarray | None = None
        self._goal_chosen_at = -1e9

    def reset(self, target_state: TargetState) -> None:
        super().reset(target_state)
        self._hide_goal = None
        self._goal_chosen_at = -1e9

    def _choose_goal(self, drone: DroneState, target: TargetState) -> None:
        if self.occupancy is None:
            self._hide_goal = None
            return
        try:
            self._hide_goal = self.occupancy.find_hide_goal_ned(
                target.position,
                drone.position,
                keep_z=float(target.position[2]),
                search_radius_m=float(self.config["hide_search_radius_m"]),
                min_hide_dist_m=float(self.config["min_hide_dist_m"]),
            )
        except Exception:
            self._hide_goal = None
        self._goal_chosen_at = self._time

    def _decide(
        self,
        drone: DroneState,
        target: TargetState,
        dt: float,
    ) -> AgentAction:
        reached = (
            self._hide_goal is not None
            and float(np.linalg.norm(self._hide_goal[:2] - target.position[:2]))
            <= float(self.config["goal_reached_m"])
        )
        stale = (self._time - self._goal_chosen_at) >= float(
            self.config["goal_refresh_s"]
        )
        if self._hide_goal is None or reached or stale:
            self._choose_goal(drone, target)

        if self._hide_goal is None:
            action = super()._decide(drone, target, dt)
            action.behavior_state = f"hard_{action.behavior_state}"
            action.decision_log["cover_available"] = False
            return action

        heading = bearing_xy(target.position, self._hide_goal)
        speed = float(self.config["evade_speed"])
        velocity = np.array([
            speed * math.cos(heading),
            speed * math.sin(heading),
            0.0,
        ])
        return AgentAction(
            desired_velocity=velocity,
            desired_heading=heading,
            behavior_state="cover_seek",
            decision_log={
                "cover_available": True,
                "hide_goal": self._hide_goal.tolist(),
                "distance_to_goal_m": round(
                    float(np.linalg.norm(self._hide_goal[:2] - target.position[:2])),
                    3,
                ),
                "speed_mps": speed,
            },
        )


__all__ = ["CoverSeekingAgent", "DEFAULTS"]

from __future__ import annotations

import numpy as np

from flyseek.adversary.base import DroneState, TargetState
from flyseek.adversary.factory import create_adversarial_agent
from flyseek.adversary.hard import CoverSeekingAgent


def test_hard_factory_is_runnable_without_map():
    agent = create_adversarial_agent("hard", seed=7)
    assert isinstance(agent, CoverSeekingAgent)
    target = TargetState(np.zeros(3), np.array([1.0, 0.0, 0.0]))
    drone = DroneState(np.array([-10.0, 0.0, -10.0]), np.zeros(3))
    agent.reset(target)
    action = agent.step(drone, target, 0.1)
    assert action.behavior_state.startswith("hard_")
    assert np.isfinite(action.desired_velocity).all()

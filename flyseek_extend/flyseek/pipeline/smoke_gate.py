"""Three-episode AirSim quality gate for FlySeek-Bench."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from flyseek.bench.validate_episode import validate_episode
from flyseek.pipeline.batch_runner import BatchConfig, run_batch


def run_smoke_gate(
    *,
    env: str = "env_airsim_16",
    output_dir: str | Path,
    seed: int = 42,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Generate three difficulty-balanced episodes and validate every artifact."""

    output_dir = Path(output_dir)
    batch_id = f"smoke-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}"
    cfg = BatchConfig.from_yaml(
        phase="small",
        episodes=3,
        env=env,
        seed=seed,
        traj_root=output_dir,
        dry_run=dry_run,
        retries=0,
    )
    manifest = run_batch(cfg, batch_id=batch_id)
    validations = [
        validate_episode(Path(item["episode_dir"]))
        for item in manifest["results"]
    ]
    passed = (
        len(validations) == 3
        and all(item.get("success") for item in manifest["results"])
        and all(report["passed"] for report in validations)
    )
    report = {
        "gate": "flyseek-bench-airsim-smoke",
        "env": env,
        "seed": seed,
        "dry_run": dry_run,
        "passed": passed,
        "manifest_path": manifest["manifest_path"],
        "episodes": validations,
    }
    report_path = output_dir / env / f"{batch_id}_gate.json"
    report_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    report["report_path"] = str(report_path)
    return report


__all__ = ["run_smoke_gate"]

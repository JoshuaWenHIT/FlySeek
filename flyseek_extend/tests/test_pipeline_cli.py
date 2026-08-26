from __future__ import annotations

import json

from flyseek.pipeline.batch_runner import BatchConfig
from flyseek.pipeline.cli import main


def test_benchmark_yaml_phase_resolution():
    cfg = BatchConfig.from_yaml(phase="small")
    assert cfg.episodes == 9
    assert cfg.env == "env_airsim_16"
    assert cfg.difficulty_mix == {"easy": 1, "medium": 1, "hard": 1}


def test_primary_cli_dry_run(tmp_path):
    rc = main([
        "gen",
        "--dry-run",
        "--episodes", "1",
        "--output-dir", str(tmp_path),
        "--batch-id", "unit",
    ])
    assert rc == 0
    manifest_path = tmp_path / "env_airsim_16" / "batch_unit_manifest.json"
    manifest = json.loads(manifest_path.read_text())
    assert manifest["dry_run"] is True
    assert manifest["results"][0]["success"] is True

"""FlySeek-Bench to RLDS/TFDS export orchestration."""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
BUILDER_DIR = REPO_ROOT / "train" / "dataset_builder" / "flyseek_bench"


def preflight_episodes(root: str | Path, *, limit: int = 10) -> dict[str, Any]:
    sys.path.insert(0, str(BUILDER_DIR))
    from episode_converter import convert_episode, find_canonical_episodes

    episodes = find_canonical_episodes(root)
    results = []
    for episode in episodes[: max(1, int(limit))]:
        try:
            example = convert_episode(episode, image_size=(32, 32))
            actions = [step["action"] for step in example["steps"]]
            results.append({
                "episode_dir": str(episode),
                "passed": bool(actions) and all(action.shape == (8,) for action in actions),
                "steps": len(actions),
            })
        except Exception as exc:
            results.append({
                "episode_dir": str(episode),
                "passed": False,
                "steps": 0,
                "error": f"{type(exc).__name__}: {exc}",
            })
    return {
        "root": str(root),
        "episodes_found": len(episodes),
        "episodes_checked": len(results),
        "passed": bool(results) and all(item["passed"] for item in results),
        "results": results,
    }


def build_rlds(
    root: str | Path,
    data_dir: str | Path,
    *,
    overwrite: bool = False,
) -> Path:
    """Run the TFDS builder after validating dependencies and sample episodes."""

    missing = [
        module
        for module in ("tensorflow", "tensorflow_datasets")
        if importlib.util.find_spec(module) is None
    ]
    if missing:
        raise RuntimeError(
            "RLDS export dependencies are missing: "
            + ", ".join(missing)
            + '. Install with `pip install -e "flyseek_extend[rlds]"`.'
        )
    preflight = preflight_episodes(root)
    if not preflight["passed"]:
        raise ValueError(f"RLDS preflight failed: {preflight}")

    data_dir = Path(data_dir)
    command = [
        sys.executable,
        "-m",
        "tensorflow_datasets.scripts.cli.main",
        "build",
        "--manual_dir", str(Path(root).resolve()),
        "--data_dir", str(data_dir.resolve()),
    ]
    if overwrite:
        command.append("--overwrite")
    subprocess.run(command, cwd=BUILDER_DIR, check=True)
    return data_dir / "flyseek_bench" / "1.0.0"


def write_preflight(report: dict[str, Any], path: str | Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    return path


__all__ = ["build_rlds", "preflight_episodes", "write_preflight"]

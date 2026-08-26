"""Console-script adapters for utilities kept under ``flyseek_extend/scripts``."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType


def _load_script(name: str) -> ModuleType:
    path = Path(__file__).resolve().parents[1] / "scripts" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(f"_flyseek_script_{name}", path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load FlySeek script: {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def probe_assets_main() -> int:
    """Run the AirSim asset probe through the installed console entry point."""

    return int(_load_script("probe_airsim_assets").main())


__all__ = ["probe_assets_main"]

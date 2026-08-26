"""``flyseek-bench`` CLI — generate / instruct / eval / stats subcommands.

  flyseek-bench gen      --episodes 6 --env env_airsim_16
  flyseek-bench instruct --root output/trajectories/env_airsim_16
  flyseek-bench eval     --root output/trajectories/env_airsim_16
  flyseek-bench stats    --root output/trajectories/env_airsim_16

``gen`` requires a running AirSim/AirVLN instance; ``instruct``/``eval``/``stats``
are offline and operate on already-generated episodes.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_STATS_DIR = REPO_ROOT / "flyseek_extend" / "output" / "stats"


def _cmd_gen(args: argparse.Namespace) -> int:
    from flyseek.pipeline.batch_runner import BatchConfig, run_batch

    cfg = BatchConfig.from_yaml(
        args.config,
        phase=args.phase,
        episodes=args.episodes,
        env=args.env,
        seed=args.seed,
        traj_root=args.output_dir,
        dry_run=args.dry_run,
        resume=args.resume,
        validate_only=args.validate_only,
        retries=args.retries,
        workers=args.workers,
        worker_index=args.worker_index,
        dry_run_frames=args.dry_run_frames,
    )
    cli_mix = {"easy": args.easy, "medium": args.medium, "hard": args.hard}
    if any(value is not None for value in cli_mix.values()):
        cfg.difficulty_mix = {
            key: int(value or 0) for key, value in cli_mix.items() if int(value or 0) > 0
        } or {"medium": 1}
    if cfg.episodes > 1000 and not cfg.dry_run and not args.confirm_scale:
        print(
            "[blocked] generation above 1,000 episodes requires --confirm-scale "
            "after reviewing pilot quality statistics."
        )
        return 2
    manifest = run_batch(cfg, batch_id=args.batch_id)
    ok = sum(1 for r in manifest["results"] if r.get("success"))
    print(f"[ok] batch {manifest['batch_id']}: {ok}/{cfg.episodes} episodes succeeded")
    print(f"  manifest -> {manifest.get('manifest_path')}")
    return 0 if ok > 0 else 1


def _cmd_instruct(args: argparse.Namespace) -> int:
    import yaml  # type: ignore

    from flyseek.eval.episode_eval import find_episode_dirs
    from flyseek.instruction.pipeline import InstructionPipeline

    llm_cfg = None
    if args.llm_config and Path(args.llm_config).exists():
        llm_cfg = yaml.safe_load(Path(args.llm_config).read_text(encoding="utf-8"))
    pipe = InstructionPipeline.from_config(llm_cfg or {"backend": "mock"})

    episode_dirs = find_episode_dirs(args.root)
    existing: list[str] = []
    n = 0
    for ep in episode_dirs:
        rec = pipe.generate_for_episode(ep, existing=existing)
        existing.extend(rec["instructions"])
        n += len(rec["instructions"])
    print(f"[ok] generated {n} instruction(s) across {len(episode_dirs)} episode(s)")
    return 0


def _cmd_eval(args: argparse.Namespace) -> int:
    from flyseek.eval.cli import main as eval_main

    argv = [str(args.root)]
    if args.out:
        argv += ["--out", str(args.out)]
    return eval_main(argv)


def _cmd_stats(args: argparse.Namespace) -> int:
    from flyseek.pipeline.stats import build_report

    report = build_report(args.root)
    out = args.out
    if out is None:
        DEFAULT_STATS_DIR.mkdir(parents=True, exist_ok=True)
        ts = datetime.now().strftime("%Y-%m-%dT%H-%M-%S")
        out = DEFAULT_STATS_DIR / f"{ts}_dataset_report.json"
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    Path(out).write_text(json.dumps(report, indent=2, ensure_ascii=False),
                         encoding="utf-8")
    print(f"[ok] {report['total_trajectories']} trajectories — report -> {out}")
    return 0


def _cmd_smoke(args: argparse.Namespace) -> int:
    from flyseek.pipeline.smoke_gate import run_smoke_gate

    report = run_smoke_gate(
        env=args.env,
        output_dir=args.output_dir,
        seed=args.seed,
        dry_run=args.dry_run,
    )
    print(f"[{'PASS' if report['passed'] else 'FAIL'}] smoke gate -> "
          f"{report['report_path']}")
    return 0 if report["passed"] else 1


def _cmd_export_rlds(args: argparse.Namespace) -> int:
    from flyseek.pipeline.rlds_export import (
        build_rlds,
        preflight_episodes,
        write_preflight,
    )

    report = preflight_episodes(args.root, limit=args.preflight_limit)
    report_path = write_preflight(
        report,
        args.preflight_report
        or (Path(args.data_dir) / "flyseek_rlds_preflight.json"),
    )
    if not report["passed"]:
        print(f"[FAIL] RLDS preflight -> {report_path}")
        return 1
    if args.preflight_only:
        print(f"[PASS] RLDS preflight -> {report_path}")
        return 0
    output = build_rlds(args.root, args.data_dir, overwrite=args.overwrite)
    print(f"[ok] FlySeek RLDS -> {output}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="flyseek-bench",
                                     description="FlySeek-Bench data generation.")
    sub = parser.add_subparsers(dest="command", required=True)

    g = sub.add_parser("gen", help="Generate episodes (needs AirSim).")
    g.add_argument("--config", type=Path, default=(
        REPO_ROOT / "flyseek_extend" / "configs" / "benchmark.yaml"))
    g.add_argument(
        "--phase",
        choices=("small", "rlds_sample", "pilot", "mid", "large"),
        default=None,
    )
    g.add_argument("--episodes", type=int, default=None)
    g.add_argument("--env", default=None)
    g.add_argument("--easy", type=int, default=None)
    g.add_argument("--medium", type=int, default=None)
    g.add_argument("--hard", type=int, default=None)
    g.add_argument("--seed", type=int, default=None)
    g.add_argument("--batch-id", default=None)
    g.add_argument("--output-dir", type=Path, default=None)
    g.add_argument("--dry-run", action="store_true",
                   help="Generate complete synthetic episodes without AirSim.")
    g.add_argument("--dry-run-frames", type=int, default=60,
                   help="Frames per synthetic episode (ignored for live AirSim).")
    g.add_argument("--resume", action="store_true",
                   help="Reuse successful entries in an existing batch manifest.")
    g.add_argument("--validate-only", action="store_true",
                   help="Only validate the deterministic episode paths.")
    g.add_argument("--retries", type=int, default=1)
    g.add_argument("--workers", type=int, default=1,
                   help="Number of deterministic shards; run one AirSim instance per shard.")
    g.add_argument("--worker-index", type=int, default=0,
                   help="Zero-based shard handled by this process.")
    g.add_argument("--confirm-scale", action="store_true",
                   help="Acknowledge quality/storage review for runs above 1,000 episodes.")
    g.set_defaults(func=_cmd_gen)

    ins = sub.add_parser("instruct", help="Generate VLT instructions offline.")
    ins.add_argument("--root", type=Path, required=True)
    ins.add_argument("--llm-config", default=str(
        REPO_ROOT / "flyseek_extend" / "configs" / "llm_backend.yaml"))
    ins.set_defaults(func=_cmd_instruct)

    ev = sub.add_parser("eval", help="Score episodes with tracking metrics.")
    ev.add_argument("--root", type=Path, required=True)
    ev.add_argument("--out", type=Path, default=None)
    ev.set_defaults(func=_cmd_eval)

    st = sub.add_parser("stats", help="Dataset-level quality report.")
    st.add_argument("--root", type=Path, required=True)
    st.add_argument("--out", type=Path, default=None)
    st.set_defaults(func=_cmd_stats)

    smoke = sub.add_parser(
        "smoke",
        help="Generate and validate three balanced episodes as an E2E gate.",
    )
    smoke.add_argument("--env", default="env_airsim_16")
    smoke.add_argument("--output-dir", type=Path, default=(
        REPO_ROOT / "flyseek_extend" / "output" / "smoke"))
    smoke.add_argument("--seed", type=int, default=42)
    smoke.add_argument("--dry-run", action="store_true",
                       help="Exercise the gate without a running simulator.")
    smoke.set_defaults(func=_cmd_smoke)

    export = sub.add_parser(
        "export-rlds",
        help="Convert canonical episodes to FlySeek VLT RLDS/TFDS.",
    )
    export.add_argument("--root", type=Path, required=True)
    export.add_argument("--data-dir", type=Path, required=True)
    export.add_argument("--preflight-limit", type=int, default=10)
    export.add_argument("--preflight-report", type=Path, default=None)
    export.add_argument("--preflight-only", action="store_true")
    export.add_argument("--overwrite", action="store_true")
    export.set_defaults(func=_cmd_export_rlds)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())

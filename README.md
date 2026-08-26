# FlySeek

FlySeek extends [OpenFly-Platform](https://github.com/SHAILAB-IPEC/OpenFly-Platform)
with adversarial visual-language tracking data generation. The first supported
production path uses AirSim teleport capture; Gaussian Splatting and UnrealCV
utilities remain experimental.

## Install

Python 3.10 is recommended. OpenFly scene assets and a running AirVLN/AirSim
instance are required only for live generation.

```bash
python -m pip install -r requirements.txt
python -m pip install -e "flyseek_extend[dev]"
```

Optional instruction backends:

```bash
python -m pip install -e "flyseek_extend[llm-local,quality]"
```

## Verify offline

```bash
cd flyseek_extend
pytest tests -q
flyseek-bench gen --dry-run --episodes 3 --env env_airsim_16
```

## Generate with AirSim

Start the `env_airsim_16` AirVLN executable, then:

```bash
flyseek-probe-assets --env env_airsim_16
flyseek-bench gen --episodes 3 --env env_airsim_16
flyseek-bench smoke --env env_airsim_16
flyseek-bench eval --root flyseek_extend/output/trajectories/env_airsim_16
flyseek-bench stats --root flyseek_extend/output/trajectories/env_airsim_16
```

Canonical episodes contain benchmark metadata and images. `pose.jsonl` and
`flyseek_meta.jsonl` are compatibility sidecars; training export uses the
canonical benchmark records rather than interpreting OpenFly VLN actions.

## RLDS training export

Generate and validate a small dataset before scaling:

```bash
flyseek-bench gen --dry-run --phase small --batch-id small-check
flyseek-bench export-rlds \
  --root flyseek_extend/output/trajectories/env_airsim_16 \
  --data-dir tensorflow_dataset \
  --preflight-only
```

Install TensorFlow export dependencies and write TFDS shards:

```bash
python -m pip install -e "flyseek_extend[rlds]"
flyseek-bench export-rlds \
  --root /path/to/canonical/episodes \
  --data-dir /path/to/tensorflow_dataset
python train/train.py \
  --data_root_dir /path/to/tensorflow_dataset \
  --data_mix flyseek_mix
```

For parallel simulator collection, launch one process per AirSim instance with
the same `--batch-id --workers N` and a distinct `--worker-index 0..N-1`.
Runs above 1,000 live episodes require `--confirm-scale`.

See [`flyseek_extend/README.md`](flyseek_extend/README.md) for architecture and
research-task details.

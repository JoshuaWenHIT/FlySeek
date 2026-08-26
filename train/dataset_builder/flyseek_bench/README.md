# FlySeek-Bench RLDS export

This builder converts canonical FlySeek episodes into the RLDS structure used by
the OpenFly training loader. Actions retain FlySeek's continuous VLT semantics:

`[delta_x, delta_y, delta_z, delta_yaw, target_vx, target_vy, target_vz, target_in_fov]`.

Build:

```bash
cd train/dataset_builder/flyseek_bench
tfds build \
  --manual_dir /path/to/canonical/episodes \
  --data_dir /path/to/tensorflow_dataset
```

Train with the registered mixture:

```bash
python train/train.py \
  --data_root_dir /path/to/tensorflow_dataset \
  --data_mix flyseek_mix
```

The builder deterministically reserves approximately 10% of episodes for the
`val` split and resizes RGB frames to 224×224.

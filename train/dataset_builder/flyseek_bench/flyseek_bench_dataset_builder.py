"""TensorFlow Datasets builder for canonical FlySeek-Bench episodes.

Build with:
  tfds build --manual_dir /path/to/episodes --data_dir /path/to/tensorflow_dataset
"""

from __future__ import annotations

import zlib
from pathlib import Path

import tensorflow as tf
import tensorflow_datasets as tfds

try:
    from .episode_converter import convert_episode, find_canonical_episodes
except ImportError:  # TFDS loads builder files as standalone modules.
    from episode_converter import convert_episode, find_canonical_episodes


class Builder(tfds.core.GeneratorBasedBuilder):
    """RLDS dataset with three RGB history frames and FlySeek 8-D actions."""

    VERSION = tfds.core.Version("1.0.0")
    RELEASE_NOTES = {"1.0.0": "Initial canonical FlySeek VLT release."}

    def _info(self) -> tfds.core.DatasetInfo:
        return self.dataset_info_from_configs(
            features=tfds.features.FeaturesDict({
                "steps": tfds.features.Dataset({
                    "action": tfds.features.Tensor(shape=(8,), dtype=tf.float32),
                    "action_valid_mask": tfds.features.Tensor(
                        shape=(8,), dtype=tf.bool,
                    ),
                    "history": tfds.features.Text(),
                    "is_terminal": tfds.features.Scalar(dtype=tf.bool),
                    "is_last": tfds.features.Scalar(dtype=tf.bool),
                    "language_instruction": tfds.features.Text(),
                    "observation": {
                        "image_1": tfds.features.Image(
                            shape=(224, 224, 3), encoding_format="png",
                        ),
                        "image_2": tfds.features.Image(
                            shape=(224, 224, 3), encoding_format="png",
                        ),
                        "image_3": tfds.features.Image(
                            shape=(224, 224, 3), encoding_format="png",
                        ),
                    },
                    "is_first": tfds.features.Scalar(dtype=tf.bool),
                    "discount": tfds.features.Scalar(dtype=tf.float32),
                    "reward": tfds.features.Scalar(dtype=tf.float32),
                }),
                "episode_metadata": {
                    "has_image_0": tfds.features.Scalar(dtype=tf.bool),
                    "has_image_1": tfds.features.Scalar(dtype=tf.bool),
                    "has_image_2": tfds.features.Scalar(dtype=tf.bool),
                    "has_image_3": tfds.features.Scalar(dtype=tf.bool),
                    "has_language": tfds.features.Scalar(dtype=tf.bool),
                    "file_path": tfds.features.Text(),
                    "episode_id": tfds.features.Text(),
                    "scene_id": tfds.features.Text(),
                    "difficulty": tfds.features.Text(),
                    "behavior": tfds.features.Text(),
                    "action_labels": tfds.features.Sequence(tfds.features.Text()),
                },
            }),
            supervised_keys=None,
            homepage="https://github.com/JoshuaWenHIT/FlySeek",
        )

    def _split_generators(self, dl_manager: tfds.download.DownloadManager):
        manual_dir = Path(dl_manager.manual_dir)
        episodes = find_canonical_episodes(manual_dir)
        if not episodes:
            raise FileNotFoundError(
                f"no canonical FlySeek episodes found under {manual_dir}"
            )
        train, validation = [], []
        for episode in episodes:
            bucket = zlib.crc32(episode.name.encode("utf-8")) % 10
            (validation if bucket == 0 else train).append(episode)
        if not validation and len(train) > 1:
            validation.append(train.pop())
        return {
            tfds.Split.TRAIN: self._generate_examples(train),
            "val": self._generate_examples(validation),
        }

    def _generate_examples(self, episodes: list[Path]):
        for episode in episodes:
            example = convert_episode(episode)
            episode_id = example["episode_metadata"]["episode_id"]
            yield f"flyseek_bench/{episode_id}", example

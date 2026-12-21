"""Prepare stratified train/valid/test splits from raw imagefolder dataset without modifying originals."""
import json
import os
import random
import shutil
from collections import defaultdict
from pathlib import Path

from PIL import Image

SUPPORTED_EXTS = {".jpg", ".jpeg", ".png", ".webp"}


def load_config(config_path: str = "ml/config.json") -> dict:
    with open(config_path, "r", encoding="utf-8") as f:
        return json.load(f)


def is_valid_image(path: Path, min_dim: int = 48) -> bool:
    try:
        with Image.open(path) as im:
            im.verify()
        with Image.open(path) as im:
            w, h = im.size
            if w < min_dim or h < min_dim:
                return False
        return True
    except Exception:
        return False


def build_stratified_split(config: dict | None = None, overwrite: bool = False) -> dict:
    """
    Copy raw images into datasets/processed/{train,valid,test}/{GOOD,DAMAGED}/
    using stratified 70/15/15 split. Never modifies or moves original files.
    """
    cfg = config or load_config()
    src_root = Path(cfg["dataset_source"])
    out_root = Path(cfg["processed_dir"])
    class_mapping = cfg["class_mapping"]
    seed = int(cfg["seed"])
    train_r, val_r, test_r = cfg["split_ratios"]

    if out_root.exists() and any(out_root.iterdir()) and not overwrite:
        print(f"Processed split already exists at {out_root}; skipping copy.")
        return summarize_split(out_root)

    if out_root.exists() and overwrite:
        shutil.rmtree(out_root)

    rng = random.Random(seed)
    by_target = defaultdict(list)
    skipped_small = 0

    for src_cls, target_cls in class_mapping.items():
        cls_dir = src_root / src_cls
        if not cls_dir.exists():
            raise FileNotFoundError(f"Expected class folder missing: {cls_dir}")
        for fn in sorted(os.listdir(cls_dir)):
            fp = cls_dir / fn
            if not fp.is_file() or fp.suffix.lower() not in SUPPORTED_EXTS:
                continue
            if not is_valid_image(fp, min_dim=48):
                skipped_small += 1
                continue
            by_target[target_cls].append(fp)

    for target_cls, files in by_target.items():
        rng.shuffle(files)
        n = len(files)
        n_train = int(round(n * train_r))
        n_val = int(round(n * val_r))
        splits = {
            "train": files[:n_train],
            "valid": files[n_train : n_train + n_val],
            "test": files[n_train + n_val :],
        }
        for split_name, split_files in splits.items():
            dest_dir = out_root / split_name / target_cls
            dest_dir.mkdir(parents=True, exist_ok=True)
            for idx, src_fp in enumerate(split_files):
                dest_fp = dest_dir / f"{target_cls.lower()}_{idx:04d}{src_fp.suffix.lower()}"
                shutil.copy2(src_fp, dest_fp)

    stats = summarize_split(out_root)
    stats["skipped_tiny_or_corrupt"] = skipped_small
    print("Prepared stratified split:", json.dumps(stats, indent=2))
    return stats


def summarize_split(out_root: Path) -> dict:
    summary = {}
    for split in ("train", "valid", "test"):
        sdir = out_root / split
        if not sdir.exists():
            continue
        summary[split] = {}
        for cls in sorted(os.listdir(sdir)):
            cdir = sdir / cls
            if cdir.is_dir():
                summary[split][cls] = len([f for f in cdir.iterdir() if f.is_file()])
    return summary


if __name__ == "__main__":
    build_stratified_split(overwrite=False)

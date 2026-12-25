"""Rebuild the small Phase 2 inference bundle from the original UNSW checkpoint."""
import argparse
from hashlib import file_digest
from pathlib import Path

import torch

from aoc_runtime import fit_detector, load_checkpoint, upstream_path, upstream_utils


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkpoint", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    torch.set_num_threads(2)
    upstream = upstream_path()
    with args.checkpoint.open("rb") as stream:
        training_sha256 = file_digest(stream, "sha256").hexdigest()
    detector = fit_detector(load_checkpoint(args.checkpoint), upstream, upstream_utils(upstream))
    detector["training_checkpoint_sha256"] = training_sha256
    args.output.parent.mkdir(parents=True, exist_ok=True)
    torch.save(detector, args.output)
    print(f"{args.output} ({args.output.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()

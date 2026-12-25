# Compact AOC-IDS detector

`unsw-seed-5009-inference.pt` is the frozen Phase 2 UNSW detector in a 281,393-byte inference bundle. It contains the trained weights, fitted Gaussian decision rules with their centroids, feature order, and fitted MinMax scaler coefficients. The bundle reproduces the full training checkpoint's decisions on all 128 flows in the archived evaluation captures.

Verify the bundled asset from this directory with `sha256sum -c inference.sha256`. The asset uses PyTorch's weights-only loader. The [model setup script](../prepare-model.sh) fetches the pinned upstream implementation and applies the evaluation patch.

If you already have the full seed-5009 UNSW checkpoint and the AOC-IDS source checkout at revision `41bfd75153df4c65d37be619385c25c422afb3c1` with the patch and its `UNSWTrain.csv`, set `AOC_UPSTREAM_DIR` to that checkout and run:

```bash
"$AOC_PYTHON" export_detector.py --checkpoint /path/to/seed_5009_latest.pt \
  --output "$AOC_LAB_DIR/checkpoints/rebuilt-unsw-inference.pt"
```

Run the command from `phase2/`. The original checkpoint SHA-256 is recorded in [training-checkpoint.sha256](training-checkpoint.sha256). A rebuilt bundle can be used via `run_lab.py --checkpoint PATH`. The included bundle already supports the standard experiment. [AOC-IDS paper](https://doi.org/10.1109/INFOCOM52122.2024.10621346) · [Upstream implementation](https://github.com/xinchen930/AOC-IDS)

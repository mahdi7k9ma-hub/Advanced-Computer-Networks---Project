# AOC-IDS evaluation and load balancing

This project evaluates two completed AOC-IDS checkpoints, benchmarks distributing prepared test rows across CPU workers, and measures what happens when a raw packet capture is split before feature extraction. The [PDF report](AOC-IDS_Evaluation_and_Load_Balancing.pdf) explains the experiments and gives a step-by-step run guide.

| Experiment | Reference result |
|---|---|
| Official NSL-KDD test CSV, seed `5009` | 86.92% accuracy, 89.35% F1 |
| Official UNSW-NB15 test CSV, seed `5009` | 89.41% accuracy, 90.28% F1 |
| Prepared CSV rows across 1, 2, and 4 local workers | Every prediction matched the unsharded run |
| Synthetic 5%-positive UDP capture, four alternating packet shards | Accuracy fell from 94.38% to 91.21%. Reassembly before extraction restored 94.38% |

The official-dataset figures are single-checkpoint evaluations. The paper reports a five-run mean. The packet results use a separate synthetic capture and an approximate UNSW-style feature extractor.

## 1. Set up a fresh checkout

The verified environment is Linux x86-64 with Python 3.14 and CPU PyTorch. The commands below use a Bash-compatible shell and run from the project root. Replace `YOUR_REPOSITORY_URL` with the URL shown on the repository’s GitHub page.

```bash
git clone YOUR_REPOSITORY_URL aoc-ids-load-balancing
cd aoc-ids-load-balancing

git clone https://github.com/xinchen930/AOC-IDS.git AOC-IDS
git -C AOC-IDS checkout 41bfd75153df4c65d37be619385c25c422afb3c1
git -C AOC-IDS apply --check ../aoc_ids_evaluation.patch
git -C AOC-IDS apply ../aoc_ids_evaluation.patch
```

If your workspace already contains the patched `AOC-IDS/` directory, use that checkout. `aoc_ids_evaluation.patch` is for a clean upstream checkout at the revision above. It updates `AOC-IDS/utils.py` to fit the decision rules once and score with them repeatedly. It also converts SciPy’s fitted parameters to Python scalars for PyTorch’s Gaussian distributions. The upstream `evaluate()` entry point remains available.

```bash
python3.14 -m venv .venv
source .venv/bin/activate
python -m pip install "torch==2.14.1" --index-url https://download.pytorch.org/whl/cpu
python -m pip install -r requirements-evaluation.txt
python -m pip check
python -c 'import torch, numpy; print(torch.__version__); print(torch.from_numpy(numpy.ones(2)))'
```

The import test should print `2.14.1+cpu` and a tensor containing two ones. The requirements file pins the tested NumPy, SciPy, pandas, and scikit-learn versions. PyTorch is installed separately to select the CPU wheel. See the official PyTorch table for installation on other platforms. [PyTorch installation by version](https://pytorch.org/get-started/previous-versions/#v2141)

## 2. Obtain the checkpoints and verify the inputs

Obtain the two completed checkpoint bundles from the project maintainer or the repository’s Releases page once the assets are published. The following commands assume the downloaded files are named `nsl-checkpoint.zip` and `unsw-checkpoint.zip` and are in the current directory. Each archive should contain `seed_5009_latest.pt` at its root. The optional sibling `seed_5009_metrics.json` enables a comparison with Colab.

```bash
mkdir -p checkpoints/nsl checkpoints/unsw results
python -m zipfile -e nsl-checkpoint.zip checkpoints/nsl
python -m zipfile -e unsw-checkpoint.zip checkpoints/unsw

NSL=checkpoints/nsl/seed_5009_latest.pt
UNSW=checkpoints/unsw/seed_5009_latest.pt
test -f "$NSL" && test -f "$UNSW"
test -f AOC-IDS/NSL_pre_data/PKDDTest+.csv
test -f AOC-IDS/UNSW_pre_data/UNSWTest.csv
```

If you already have unpacked `.pt` files, set `NSL` and `UNSW` to their paths. The scripts accept explicit checkpoint paths, including the paths used for the original dated Colab folders. Each run restores the trained weights, the initially labeled rows and the expanded training state. `load_checkpoint()` checks that online training finished before proceeding.

## 3. Evaluate the official test CSVs

```bash
set -o pipefail
OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=2 python -u evaluate_aoc_pytorch.py \
  "$NSL" "$UNSW" | tee results/checkpoint-evaluation.txt
```

`evaluate_aoc_pytorch.py` rebuilds the model, uses the repository’s `SplitData` to normalize test rows, and restores the normal centroids from the checkpoint. In `AOC-IDS/utils.py`, `fit_decision_model()` fits the encoder and decoder Gaussian decision rules and `predict_labels()` selects the more confident decision for each row. The script prints the confusion matrix, accuracy, precision, recall, and F1. The evaluated test sets contain 22,544 and 82,332 rows. Small numerical differences can occur across platforms. The original run output is in [aoc_pytorch_results.txt](aoc_pytorch_results.txt).

## 4. Benchmark prepared rows on one machine

```bash
OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 python aoc_shards.py benchmark \
  "$NSL" "$UNSW" --repeats 7 --output results/csv-benchmark.json
```

`aoc_shards.py` prepares the full test features and fits the detector once per dataset. `shard_ranges()` assigns contiguous row ranges while preserving the 1,024-row inference batch boundaries. The benchmark compares an unsharded two-thread run with process pools of one, two, and four workers. Each pool records its first pass and the requested number of warm passes, checks every output against the reference, and writes the timings and mismatch counts to JSON. Use `--repeats 1` for a shorter smoke test.

Expect zero mismatches with the reference on the verified setup. The unsharded two-thread run was fastest on the laptop. The sharded results establish that the scoring work can be divided across workers while preserving predictions. [Recorded benchmark](aoc_shard_benchmark.json)

## 5. Score prepared shards on multiple computers

On the coordinator, choose a new output directory and the number of shards to create.

```bash
python aoc_shards.py prepare "$UNSW" results/unsw_two_shards --workers 2
```

`prepare_shards()` writes `detector.pt`, `shard-0.pt`, `shard-1.pt`, and `manifest.pt`. Each worker needs the project scripts, the patched upstream checkout, the same Python dependencies, the detector, and its assigned shard. The manifest contains expected ranges and labels and stays on the coordinator.

For a local rehearsal, run both jobs from the project root. On separate machines, give each worker its assigned input files and run the corresponding command with paths local to that worker.

```bash
BUNDLE=results/unsw_two_shards
python aoc_shards.py score "$BUNDLE/detector.pt" "$BUNDLE/shard-0.pt" \
  "$BUNDLE/result-0.pt" --threads 1
python aoc_shards.py score "$BUNDLE/detector.pt" "$BUNDLE/shard-1.pt" \
  "$BUNDLE/result-1.pt" --threads 1
```

Return the `result-*.pt` files to the coordinator and merge them.

```bash
python aoc_shards.py merge "$BUNDLE/manifest.pt" \
  "$BUNDLE/result-0.pt" "$BUNDLE/result-1.pt"
```

`merge_shards()` uses the run ID and row ranges to reject missing, unexpected, or duplicate results. It restores row order and computes metrics over the joined predictions. All feature columns for each row stay together. The model, preprocessing and fitted decision rules are shared. That is why splitting already prepared CSV rows preserves their predictions. The recorded UNSW-NB15 run recovered 89.41% accuracy after merging.

## 6. Generate and run the raw-packet experiment

Choose a new directory. This reproduces the retained 5%-positive dataset with the same random seed, class balance, and UNSW-NB15 checkpoint.

```bash
OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 python aoc_packet_experiment.py \
  results/udp_5pct --checkpoint "$UNSW" \
  --flows 2400 --positive-fraction 0.05 --seed 2026
```

1. `synthetic_traffic()` and `write_capture()` create `full.pcap` with 9,070 timestamped UDP packets. Ground truth for the 2,400 original flows is stored separately in `flow_labels.csv`.
2. `split_packets()` writes chronological, alternating-packet, and whole-flow shards. `extract_flows()` reads each PCAP and reconstructs counts, bytes, duration, and recent-flow windows independently for that part.
3. `run_case()` scales the reconstructed features with the same fitted scaler and runs the same detector for every arrangement. Multiple fragments of one original flow produce one final prediction through a packet-weighted vote. Ties favor the positive class.
4. The reassembly control restores the ordered packets before extracting features. The script verifies that each packet is accounted for and that reassembly recovers the full-capture predictions.

Expect `94.38%` on the full capture, `91.21%` on the four alternating shards, and `94.38%` after reassembly. The split increased correct positive detections from 18 to 61 and false alarms from 33 to 152. The extra false alarms dominated with only 5% positive flows. The controlled capture uses synthetic UDP patterns and approximate features, so these values describe this experiment. [Retained results](aoc_packet_dataset_5pct/results.json)

## 7. Package the repository for GitHub

Commit the project scripts, `aoc_ids_evaluation.patch`, `requirements-evaluation.txt`, this README, the PDF report, and any results or synthetic captures you intend to share. The setup above fetches upstream AOC-IDS as a separate checkout and applies the patch. For this layout, keep your local virtual environment, temporary outputs and nested `AOC-IDS/.git` checkout outside the published source tree.

The extracted UNSW checkpoint is about 161 MiB, above GitHub’s 100 MiB limit for an ordinary Git file. The workflow above uses two ZIP files attached to a GitHub Release. Git LFS is another way to distribute extracted checkpoint files. [GitHub guidance on large files and releases](https://docs.github.com/en/repositories/working-with-files/managing-large-files/about-large-files-on-github)

With `NSL` and `UNSW` pointing to the completed checkpoint files, build the two ZIP files with the layout used in step 2. The commands include the Colab metrics and experiment settings when those files are present. Attach the two ZIPs to a release and link to that release from the published README when it exists.

```bash
mkdir -p release
for dataset in nsl unsw; do
  if [ "$dataset" = nsl ]; then checkpoint="$NSL"; else checkpoint="$UNSW"; fi
  folder=$(dirname "$checkpoint")
  files=("$checkpoint")
  for sidecar in seed_5009_metrics.json experiment.json; do
    if [ -f "$folder/$sidecar" ]; then files+=("$folder/$sidecar"); fi
  done
  python -m zipfile -c "release/$dataset-checkpoint.zip" "${files[@]}"
  python -m zipfile -l "release/$dataset-checkpoint.zip"
done
```

## Troubleshooting

| Symptom | Check |
|---|---|
| `No module named torch` or a NumPy initialization warning | Activate the virtual environment and repeat the version and import checks in step 1. |
| `No matching distribution` after a network timeout | Check that the package server is reachable and that Python and the platform match an available wheel. |
| `git apply --check` fails | Verify the upstream revision and check `git -C AOC-IDS status --short` to see whether the patch is already applied. |
| A checkpoint path or CSV cannot be found | Verify the paths in step 2. Keep the upstream directory named `AOC-IDS` beside the project scripts. |
| The output directory already exists | Pick a new directory for `prepare` or for the packet experiment. |
| Merge reports an unexpected or missing range | Use the manifest and detector from one preparation run and return exactly one result for every shard. |

## Citation

Xinchen Zhang et al., *AOC-IDS: Autonomous Online Framework with Contrastive Learning for Intrusion Detection*, IEEE INFOCOM 2024. [Paper](https://doi.org/10.1109/INFOCOM52122.2024.10621346) · [Upstream repository](https://github.com/xinchen930/AOC-IDS) · [UNSW-NB15 dataset](https://research.unsw.edu.au/projects/unsw-nb15-dataset)

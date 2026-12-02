"""Benchmark AOC-IDS row sharding, or prepare, score and merge portable shards."""

import argparse
import json
import multiprocessing
import os
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter
from uuid import uuid4

import numpy as np
import torch

from evaluate_aoc_pytorch import ROOT, load_checkpoint, load_model, load_test_data, normal_centroids
from utils import fit_decision_model, predict_labels, score_detail


BATCH_ROWS = 1024


def load_package(path, mmap=False):
    return torch.load(path, map_location="cpu", weights_only=True, mmap=mmap)


def shard_ranges(row_count, workers):
    batch_count = (row_count + BATCH_ROWS - 1) // BATCH_ROWS
    if not 1 <= workers <= batch_count:
        raise ValueError(f"Worker count must be between 1 and {batch_count}")
    # Keep model batch boundaries fixed while making each shard close to row_count / workers.
    first_batch = 0
    for index in range(1, workers):
        ideal_boundary = round(index * row_count / (workers * BATCH_ROWS))
        last_batch = max(first_batch + 1, min(ideal_boundary, batch_count - (workers - index)))
        yield first_batch * BATCH_ROWS, last_batch * BATCH_ROWS
        first_batch = last_batch
    yield first_batch * BATCH_ROWS, row_count


@torch.inference_mode()
def prepare_detector(path):
    checkpoint = load_checkpoint(path)
    model = load_model(checkpoint)
    normal_encoded, normal_decoded = normal_centroids(checkpoint, model)
    with np.errstate(divide="ignore", invalid="ignore"):
        decision = fit_decision_model(
            normal_encoded, normal_decoded, checkpoint["expanded_x"],
            checkpoint["expanded_detection_y"], model,
        )
    detector = {
        "run_id": uuid4().hex,
        "dataset": checkpoint["dataset"],
        "seed": checkpoint["seed"],
        "input_dim": checkpoint["input_dim"],
        "model_state_dict": model.state_dict(),
        "decision": decision,
    }
    return detector, model


@torch.inference_mode()
def score_rows(features, model, decision):
    return torch.cat([predict_labels(batch, model, decision)[2] for batch in features.split(BATCH_ROWS)])


def prepare_shards(checkpoint, output, workers):
    torch.set_num_threads(2)
    detector, _ = prepare_detector(checkpoint)
    features, labels = load_test_data(detector["dataset"])
    ranges = list(shard_ranges(len(labels), workers))
    output.mkdir(parents=True)
    torch.save(detector, output / "detector.pt")
    torch.save({"run_id": detector["run_id"], "ranges": ranges, "labels": labels}, output / "manifest.pt")
    for index, (first, last) in enumerate(ranges):
        torch.save({"run_id": detector["run_id"], "range": (first, last),
                    "features": features[first:last].clone()}, output / f"shard-{index}.pt")
    print(f"Prepared {len(labels):,} rows in {workers} shards in {output}")


def score_shard(detector_path, shard_path, output):
    detector = load_package(detector_path)
    shard = load_package(shard_path, mmap=True)
    if detector["run_id"] != shard["run_id"]:
        raise ValueError("Detector and shard came from different prepare runs")
    model = load_model(detector)
    labels = score_rows(shard["features"], model, detector["decision"])
    torch.save({"run_id": shard["run_id"], "range": shard["range"], "predictions": labels}, output)
    print(f"Scored {len(labels):,} rows in {shard_path}")


def merge_shards(manifest_path, result_paths):
    manifest = load_package(manifest_path)
    expected_ranges = set(manifest["ranges"])
    results = {}
    for path in result_paths:
        result = load_package(path)
        bounds = result["range"]
        if result["run_id"] != manifest["run_id"] or bounds not in expected_ranges or bounds in results:
            raise ValueError(f"Unexpected or duplicate shard result: {path}")
        predictions = result["predictions"]
        if predictions.shape != (bounds[1] - bounds[0],) or not torch.all((predictions == 0) | (predictions == 1)):
            raise ValueError(f"Invalid predictions in {path}")
        results[bounds] = predictions
    if expected_ranges != results.keys():
        raise ValueError(f"Missing shard ranges: {sorted(expected_ranges - results.keys())}")
    combined = torch.cat([results[bounds] for bounds in manifest["ranges"]])
    score_detail(manifest["labels"], combined, if_print=True)


def init_worker(detector_path, test_path, threads, ready):
    global worker_model, worker_decision, worker_features, worker_ready
    torch.set_num_threads(threads)
    detector = load_package(detector_path)
    worker_model = load_model(detector)
    worker_decision = detector["decision"]
    worker_features = load_package(test_path, mmap=True)
    worker_ready = ready


def score_range(bounds):
    first, last = bounds
    worker_ready.wait()
    predictions = score_rows(worker_features[first:last], worker_model, worker_decision)
    return os.getpid(), predictions.numpy()


def benchmark_workers(detector_path, test_path, reference, workers, threads, repeats):
    ranges = list(shard_ranges(len(reference), workers))
    mismatch_counts = []
    active_processes = []
    durations = []
    context = multiprocessing.get_context("spawn")
    # Each trial has one shard per process. Release them together when all are ready.
    ready = context.Barrier(workers, timeout=60)
    start = perf_counter()
    with ProcessPoolExecutor(max_workers=workers, mp_context=context, initializer=init_worker,
                             initargs=(detector_path, test_path, threads, ready)) as pool:
        for trial in range(repeats + 1):
            started = perf_counter()
            pids, results = zip(*pool.map(score_range, ranges))
            combined = np.concatenate(results)
            finished = perf_counter()
            mismatch_counts.append(int(np.count_nonzero(combined != reference)))
            if trial == 0:
                cold = finished - start
            else:
                durations.append(finished - started)
                active_processes.append(len(set(pids)))
    return {"workers": workers, "threads_per_worker": threads,
            "rows_per_shard": [last - first for first, last in ranges],
            "first_pass_seconds": cold, "warm_run_seconds": durations,
            "median_seconds": median(durations), "active_processes_per_run": active_processes,
            "mismatches_vs_one_worker": mismatch_counts}


@torch.inference_mode()
def benchmark(checkpoint_paths, repeats):
    torch.set_num_threads(2)
    results = []
    for checkpoint in checkpoint_paths:
        with TemporaryDirectory(prefix="aoc_shards_") as temp:
            workdir = Path(temp)
            started = perf_counter()
            detector, model = prepare_detector(checkpoint)
            features, labels = load_test_data(detector["dataset"])
            setup_seconds = perf_counter() - started
            detector_path, test_path = workdir / "detector.pt", workdir / "test.pt"
            torch.save(detector, detector_path)
            torch.save(features, test_path)
            torch.set_num_threads(1)
            reference = score_rows(features, model, detector["decision"]).numpy()
            torch.set_num_threads(2)
            unsharded = predict_labels(features, model, detector["decision"])[2]
            unsharded_times = []
            for _ in range(repeats):
                started = perf_counter()
                predict_labels(features, model, detector["decision"])
                unsharded_times.append(perf_counter() - started)
            stats = {"dataset": detector["dataset"], "seed": detector["seed"], "rows": len(labels),
                     "setup_seconds": setup_seconds,
                     "batched_mismatches_vs_unsharded": int(np.count_nonzero(reference != unsharded.numpy())),
                     "unsharded_two_thread_seconds": unsharded_times,
                     "unsharded_two_thread_median_seconds": median(unsharded_times),
                     "metrics": dict(zip(("accuracy", "precision", "recall", "f1"),
                                         score_detail(labels, reference))), "configurations": []}
            print(f"Benchmarking {stats['dataset']} on {stats['rows']:,} rows", flush=True)
            for workers, threads in ((1, 1), (1, 2), (2, 1), (4, 1)):
                config = benchmark_workers(detector_path, test_path, reference, workers, threads, repeats)
                stats["configurations"].append(config)
                print(f"  {workers} worker(s), {threads} thread(s) each: {config['median_seconds']:.4f} s median",
                      flush=True)
            results.append(stats)
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subcommands = parser.add_subparsers(dest="command", required=True)
    timing = subcommands.add_parser("benchmark")
    timing.add_argument("checkpoints", nargs="*", type=Path)
    timing.add_argument("--repeats", type=int, default=5)
    timing.add_argument("--output", type=Path, required=True)
    prepare = subcommands.add_parser("prepare")
    prepare.add_argument("checkpoint", type=Path)
    prepare.add_argument("directory", type=Path)
    prepare.add_argument("--workers", type=int, required=True)
    run = subcommands.add_parser("score")
    run.add_argument("detector", type=Path)
    run.add_argument("shard", type=Path)
    run.add_argument("output", type=Path)
    run.add_argument("--threads", type=int, default=1)
    merge = subcommands.add_parser("merge")
    merge.add_argument("manifest", type=Path)
    merge.add_argument("results", nargs="+", type=Path)
    args = parser.parse_args()

    if args.command == "benchmark":
        if args.repeats < 1:
            parser.error("--repeats must be at least 1")
        checkpoints = args.checkpoints or sorted(ROOT.glob("2026*_*/seed_*_latest.pt"))
        if not checkpoints:
            parser.error("no checkpoints found")
        results = benchmark(checkpoints, args.repeats)
        args.output.write_text(json.dumps(results, indent=2) + "\n")
    elif args.command == "prepare":
        prepare_shards(args.checkpoint, args.directory, args.workers)
    elif args.command == "score":
        torch.set_num_threads(args.threads)
        score_shard(args.detector, args.shard, args.output)
    else:
        merge_shards(args.manifest, args.results)


if __name__ == "__main__":
    main()

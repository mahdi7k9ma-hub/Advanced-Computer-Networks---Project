"""Evaluate the supplied AOC-IDS checkpoints with NumPy and SciPy on CPU."""

import argparse
import csv
import io
import json
import math
import pickle
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path
from zipfile import ZipFile

import numpy as np
from scipy.optimize import minimize


ROOT = Path(__file__).resolve().parent
DATASETS = {
    "nsl": ("NSL_pre_data/PKDDTest+.csv", "labels2", {"labels2", "labels5"}),
    "unsw": ("UNSW_pre_data/UNSWTest.csv", "label", {"label"}),
}
PAPER_TABLE_I = {
    "nsl": (88.90, 85.99, 96.21, 90.81),
    "unsw": (89.19, 90.65, 89.70, 90.14),
}
METRICS = ("accuracy", "precision", "recall", "f1")


@dataclass(frozen=True)
class SavedTensor:
    storage: tuple
    offset: int
    shape: tuple
    strides: tuple

    def read(self, archive, prefix, byteorder):
        storage_type, key, count = self.storage
        dtype = np.dtype(storage_type).newbyteorder(byteorder)
        data = archive.read(f"{prefix}data/{key}") if count else b""
        if len(data) != count * dtype.itemsize:
            raise ValueError(f"Incorrect storage size for tensor {key}")
        return np.ndarray(
            self.shape, dtype=dtype, buffer=data,
            offset=self.offset * dtype.itemsize,
            strides=tuple(stride * dtype.itemsize for stride in self.strides),
        )


def tensor_metadata(storage, offset, shape, strides, _requires_grad, _hooks):
    return SavedTensor(storage, offset, shape, strides)


class UnusedRngState:
    def __init__(self, *_args):
        pass

    def __setstate__(self, _state):
        pass


class CheckpointReader(pickle.Unpickler):
    """Read the supplied torch.save metadata without importing pickle globals."""

    GLOBALS = {
        ("torch._utils", "_rebuild_tensor_v2"): tensor_metadata,
        ("torch", "FloatStorage"): "f4",
        ("torch", "LongStorage"): "i8",
        ("torch", "ByteStorage"): "u1",
        ("collections", "OrderedDict"): OrderedDict,
        ("numpy._core.multiarray", "_reconstruct"): UnusedRngState,
        ("numpy", "ndarray"): UnusedRngState,
        ("numpy", "dtype"): UnusedRngState,
        ("_codecs", "encode"): UnusedRngState,
    }

    def find_class(self, module, name):
        try:
            return self.GLOBALS[module, name]
        except KeyError as error:
            raise pickle.UnpicklingError(f"Unsupported checkpoint global {module}.{name}") from error

    def persistent_load(self, identifier):
        kind, storage_type, key, _device, count = identifier
        if kind != "storage" or not key.isdecimal():
            raise pickle.UnpicklingError(f"Unsupported checkpoint storage {identifier!r}")
        return storage_type, key, count


def read_checkpoint(path):
    with ZipFile(path) as archive:
        metadata, = (name for name in archive.namelist() if name.endswith("/data.pkl"))
        prefix = metadata.removesuffix("data.pkl")
        byteorder = {"little": "<", "big": ">"}[archive.read(f"{prefix}byteorder").decode()]
        checkpoint = CheckpointReader(io.BytesIO(archive.read(metadata))).load()
        if checkpoint["remaining_x"].shape[0]:
            raise ValueError(f"Online training is incomplete in {path}")
        for key in ("initial_x", "initial_y", "expanded_x", "expanded_detection_y"):
            checkpoint[key] = checkpoint[key].read(archive, prefix, byteorder)
        checkpoint["model_state_dict"] = {
            name: tensor.read(archive, prefix, byteorder)
            for name, tensor in checkpoint["model_state_dict"].items()
        }
    return checkpoint


def load_test_data(repo, dataset):
    relative_path, label, excluded = DATASETS[dataset]
    path = repo / relative_path
    with path.open(newline="") as stream:
        columns = next(csv.reader(stream))
    feature_indices = [index for index, name in enumerate(columns) if name not in excluded]
    features = np.loadtxt(path, delimiter=",", skiprows=1, usecols=feature_indices, ndmin=2)
    labels = np.loadtxt(path, delimiter=",", skiprows=1, usecols=columns.index(label), dtype=str)
    labels = labels != "normal" if dataset == "nsl" else labels.astype(int) == 1

    # SplitData fits its MinMaxScaler separately on the test split.
    minimum = features.min(axis=0)
    span = features.max(axis=0) - minimum
    span[span < 10 * np.finfo(features.dtype).eps] = 1
    scale = 1 / span
    features *= scale
    features += -minimum * scale
    return features.astype(np.float32), labels


def representations(features, weights):
    def linear(inputs, layer):
        return inputs @ weights[f"{layer}.weight"].T + weights[f"{layer}.bias"]

    encoded = linear(np.maximum(linear(features, "encoder.0"), 0), "encoder.2")
    decoded = linear(np.maximum(linear(np.maximum(encoded, 0), "decoder.1"), 0), "decoder.3")
    return encoded, decoded


def normalize(rows, epsilon):
    return rows / np.maximum(np.linalg.norm(rows, axis=-1, keepdims=True), epsilon)


def similarities(features, normal_centroid):
    return np.sum(normalize(features, 1e-8) * normalize(normal_centroid, 1e-8), axis=1)


def gaussian_pdf(values, mean, std):
    return (1 / (np.sqrt(2 * np.pi) * std)) * np.exp(-0.5 * ((values - mean) / std) ** 2)


def negative_log_likelihood(params, scores):
    mean1, std1, mean2, std2 = params
    with np.errstate(divide="ignore", invalid="ignore", over="ignore"):
        mixture = 0.5 * gaussian_pdf(scores, mean1, std1) + 0.5 * gaussian_pdf(scores, mean2, std2)
        return -np.sum(np.log(mixture))


def density(scores, mean, std):
    # Match the Colab code's float32 torch.distributions.Normal.log_prob().exp().
    mean, std = np.float32(mean), np.float32(std)
    return np.exp(-((scores - mean) ** 2) / (2 * std ** 2) - np.log(std) - math.log(math.sqrt(2 * math.pi)))


def classify(initial_normal, train, train_labels, test):
    centroid = normalize(initial_normal, 1e-12).mean(axis=0)
    train_scores = similarities(normalize(train, 1e-12), centroid)
    test_scores = similarities(normalize(test, 1e-12), centroid)

    normal = np.sort(train_scores[train_labels == 0])
    abnormal = np.sort(train_scores[train_labels == 1])
    start = np.array([normal.mean(), normal.std(), abnormal.mean(), abnormal.std()])
    fit = minimize(negative_log_likelihood, start, args=(np.sort(train_scores),), method="Nelder-Mead")
    mean1, std1, mean2, std2 = fit.x
    normal_fit, abnormal_fit = sorted(((mean1, std1), (mean2, std2)), reverse=True)
    if not np.isfinite(fit.fun) or min(std1, std2) <= 0:
        raise ValueError(f"Invalid Gaussian fit: {fit.message}")
    normal_density = density(test_scores, *normal_fit)
    abnormal_density = density(test_scores, *abnormal_fit)
    return abnormal_density > normal_density, np.abs(abnormal_density - normal_density)


def scores(actual, predicted):
    tn, fp, fn, tp = np.bincount(2 * actual.astype(int) + predicted, minlength=4).tolist()
    return {
        "metrics": dict(zip(METRICS, (
            (tp + tn) / len(actual), tp / (tp + fp), tp / (tp + fn), 2 * tp / (2 * tp + fp + fn),
        ))),
        "confusion_matrix": [[tn, fp], [fn, tp]],
    }


def evaluate(path, repo):
    saved = read_checkpoint(path)
    dataset = saved["dataset"]
    test_x, test_y = load_test_data(repo, dataset)
    weights = saved["model_state_dict"]
    initial = representations(saved["initial_x"][saved["initial_y"] == 0], weights)
    train = representations(saved["expanded_x"], weights)
    test = representations(test_x, weights)
    encoder, decoder = (
        classify(initial_layer, train_layer, saved["expanded_detection_y"], test_layer)
        for initial_layer, train_layer, test_layer in zip(initial, train, test)
    )
    final = np.where(encoder[1] > decoder[1], encoder[0], decoder[0])

    paper = dict(zip(METRICS, PAPER_TABLE_I[dataset]))
    colab_path = path.with_name(f"seed_{saved['seed']}_metrics.json")
    colab = dict(zip(METRICS, json.loads(colab_path.read_text())["final"]))
    local = scores(test_y, final)
    return {
        "dataset": dataset,
        "seed": saved["seed"],
        "completed_online_batches": saved["completed_online_batches"],
        "test_samples": len(test_y),
        "encoder": scores(test_y, encoder[0]),
        "decoder": scores(test_y, decoder[0]),
        "final": local,
        "colab_final_percent": {name: 100 * colab[name] for name in METRICS},
        "paper_table_i_percent": paper,
        "local_minus_paper_percentage_points": {
            name: 100 * local["metrics"][name] - paper[name] for name in METRICS
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkpoints", nargs="*", type=Path)
    parser.add_argument("--repo", type=Path, default=ROOT / "AOC-IDS")
    args = parser.parse_args()
    checkpoints = args.checkpoints or sorted(ROOT.glob("2026*_*/seed_*_latest.pt"))
    if not checkpoints:
        parser.error("no checkpoints found")
    print(json.dumps([evaluate(path, args.repo) for path in checkpoints], indent=2))


if __name__ == "__main__":
    main()

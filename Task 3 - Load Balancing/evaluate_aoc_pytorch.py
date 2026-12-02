"""Run the AOC-IDS repository's test evaluation on saved checkpoints."""

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F


ROOT = Path(__file__).resolve().parent
REPO = ROOT / "AOC-IDS"
sys.path.insert(0, str(REPO))
from utils import AE, SplitData, evaluate, load_data


TEST_DATA = {
    "nsl": ("NSL_pre_data/PKDDTest+.csv", "labels2"),
    "unsw": ("UNSW_pre_data/UNSWTest.csv", "label"),
}


def load_checkpoint(path):
    # These NumPy types are used by the saved training RNG state.
    rng_types = [np._core.multiarray._reconstruct, np.ndarray, np.dtype, np.dtypes.UInt32DType]
    with torch.serialization.safe_globals(rng_types):
        checkpoint = torch.load(path, map_location="cpu", weights_only=True)
    if checkpoint["remaining_x"].shape[0]:
        raise ValueError(f"Online training is incomplete in {path}")
    return checkpoint


def load_test_data(dataset):
    test_file, label = TEST_DATA[dataset]
    x_test, y_test = SplitData(dataset).transform(load_data(REPO / test_file), labels=label)
    return torch.as_tensor(x_test, dtype=torch.float32), torch.tensor(np.asarray(y_test), dtype=torch.long)


def load_model(state):
    model = AE(state["input_dim"])
    model.load_state_dict(state["model_state_dict"])
    return model.eval()


def normal_centroids(checkpoint, model):
    normal_samples = checkpoint["initial_x"][checkpoint["initial_y"] == 0]
    normal_encoded, normal_decoded = model(normal_samples)
    return (F.normalize(normal_encoded, p=2, dim=1).mean(dim=0),
            F.normalize(normal_decoded, p=2, dim=1).mean(dim=0))


@torch.inference_mode()
def evaluate_checkpoint(path):
    checkpoint = load_checkpoint(path)
    dataset = checkpoint["dataset"]
    x_test, y_test = load_test_data(dataset)
    model = load_model(checkpoint)
    normal_encoded, normal_decoded = normal_centroids(checkpoint, model)

    print(f"{dataset.upper()} | seed {checkpoint['seed']} | {len(y_test):,} test samples")
    encoder, decoder, final = evaluate(
        normal_encoded, normal_decoded,
        checkpoint["expanded_x"], checkpoint["expanded_detection_y"],
        x_test, y_test, model,
    )
    colab_path = path.with_name(f"seed_{checkpoint['seed']}_metrics.json")
    if colab_path.exists():
        colab = json.loads(colab_path.read_text())
        for name, local in (("encoder", encoder), ("decoder", decoder), ("final", final)):
            differences = [100 * (measured - recorded) for measured, recorded in zip(local, colab[name])]
            print(f"{name} minus Colab in percentage points (accuracy, precision, recall, F1): "
                  f"{', '.join(f'{value:+.6f}' for value in differences)}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkpoints", nargs="*", type=Path)
    args = parser.parse_args()
    checkpoints = args.checkpoints or sorted(ROOT.glob("2026*_*/seed_*_latest.pt"))
    if not checkpoints:
        parser.error("no checkpoints found")
    for path in checkpoints:
        evaluate_checkpoint(path)


if __name__ == "__main__":
    main()

def explain_sample(predict_score, sample, background, *, feature_names=None,
                   n_permutations=64, seed=42, batch_size=8192):
    """Paired permutation SHAP for one scalar model output."""
    import math
    import random
    import numpy as np

    x = np.asarray(sample, dtype=np.float64)
    refs = np.asarray(background, dtype=np.float64)
    if x.ndim != 1 or not x.size or refs.ndim != 2 or not len(refs):
        raise ValueError('Expected sample (D,) and background (B, D).')
    if refs.shape[1] != x.size or not np.isfinite(x).all() or not np.isfinite(refs).all():
        raise ValueError('Input widths must match and values must be finite.')
    for name, value in [('n_permutations', n_permutations), ('batch_size', batch_size)]:
        if isinstance(value, bool) or not isinstance(value, int) or value < 1:
            raise ValueError(name + ' must be a positive integer.')
    names = list(feature_names) if feature_names is not None else list(range(len(x)))
    if len(names) != len(x) or not callable(predict_score):
        raise ValueError('Invalid model or feature names.')
    model_rows = 0

    def predict(rows):
        nonlocal model_rows
        parts = []
        for start in range(0, len(rows), batch_size):
            batch = rows[start:start + batch_size]
            output = np.asarray(predict_score(batch), dtype=np.float64)
            if output.shape != (len(batch),) or not np.isfinite(output).all():
                raise ValueError('Model must return one finite scalar per row.')
            parts.append(output)
            model_rows += len(batch)
        return np.concatenate(parts)

    rng = random.Random(seed)
    order = list(range(len(x)))
    paths, unique = [], {0: None}
    full = (1 << len(x)) - 1
    for _ in range(n_permutations):
        rng.shuffle(order)
        pair = []
        for path in (order[:], order[::-1]):
            masks, mask = [0], 0
            for j in path:
                mask |= 1 << j
                masks.append(mask)
                unique[mask] = None
            pair.append((path, masks))
        paths.append(pair)

    cache = {full: float(predict(x[None])[0])}
    pending = [mask for mask in unique if mask != full]
    per_chunk = max(1, batch_size // len(refs))
    for start in range(0, len(pending), per_chunk):
        masks = pending[start:start + per_chunk]
        keep = np.array([[bool(mask & (1 << j)) for j in range(len(x))]
                         for mask in masks])
        rows = np.where(keep[:, None, :], x[None, None, :], refs[None, :, :])
        outputs = predict(rows.reshape(-1, len(x))).reshape(len(masks), len(refs))
        for mask, output in zip(masks, outputs):
            cache[mask] = math.fsum(output) / len(refs)

    estimates = np.zeros((n_permutations, len(x)), dtype=np.float64)
    for k, pair in enumerate(paths):
        for path, masks in pair:
            for j, before, after in zip(path, masks[:-1], masks[1:]):
                estimates[k, j] += (cache[after] - cache[before]) / 2
    values = np.array([math.fsum(estimates[:, j]) / n_permutations
                       for j in range(len(x))])
    error = cache[full] - cache[0] - math.fsum(values)
    if abs(error) > 1e-8 * max(1., abs(cache[full]), abs(cache[0]), np.abs(values).sum()):
        raise RuntimeError('SHAP additivity check failed.')
    return dict(values=values, base_value=cache[0], prediction=cache[full],
                additivity_error=error,
                sampling_standard_error=(estimates.std(axis=0, ddof=1) /
                                         np.sqrt(n_permutations)
                                         if n_permutations > 1 else None),
                feature_names=names, model_rows=model_rows, n_coalitions=len(cache),
                n_permutations=n_permutations, seed=seed)

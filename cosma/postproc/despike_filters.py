"""Statistical despike filters — pure numpy, no Qt dependency."""
import numpy as np


def range_gate(depths: np.ndarray, min_m: float, max_m: float) -> np.ndarray:
    """Reject beams outside [min_m, max_m]. NaN beams are not rejected."""
    reject = np.zeros(depths.shape, dtype=bool)
    valid = ~np.isnan(depths)
    reject[valid] = (depths[valid] < min_m) | (depths[valid] > max_m)
    return reject


def angle_gate(angles: np.ndarray, min_deg: float, max_deg: float) -> np.ndarray:
    """Reject beams whose angle is outside [min_deg, max_deg]."""
    return (angles < min_deg) | (angles > max_deg)


def median_filter(depths: np.ndarray, threshold: float = 3.0) -> np.ndarray:
    """Per-beam-column median + MAD filter. Reject outliers beyond threshold * MAD."""
    reject = np.zeros(depths.shape, dtype=bool)
    for col in range(depths.shape[1]):
        column = depths[:, col]
        valid = ~np.isnan(column)
        if valid.sum() < 3:
            continue
        vals = column[valid]
        med = np.median(vals)
        mad = np.median(np.abs(vals - med))
        if mad == 0:
            mad = np.mean(np.abs(vals - med))
        if mad == 0:
            continue
        outlier = np.abs(column - med) > threshold * mad
        reject[:, col] = outlier & valid
    return reject

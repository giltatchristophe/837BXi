"""Tests for despike mask and filter functions."""
import numpy as np
import pytest


def test_mask_reject_and_undo():
    from cosma.postproc.despike_mask import DespikeMask
    mask = DespikeMask(num_pings=10, num_beams=480)
    assert not mask.is_rejected(0, 0)
    mask.reject(np.array([0, 0]), np.array([0, 1]))
    assert mask.is_rejected(0, 0)
    assert mask.is_rejected(0, 1)
    assert not mask.is_rejected(1, 0)
    mask.undo()
    assert not mask.is_rejected(0, 0)
    mask.redo()
    assert mask.is_rejected(0, 0)


def test_mask_save_load(tmp_path):
    from cosma.postproc.despike_mask import DespikeMask
    mask = DespikeMask(num_pings=5, num_beams=10)
    mask.reject(np.array([2]), np.array([5]))
    path = tmp_path / "mask.npz"
    mask.save(path)
    loaded = DespikeMask.load(path)
    assert loaded.is_rejected(2, 5)
    assert not loaded.is_rejected(0, 0)


def test_mask_shape_mismatch(tmp_path):
    """Loading a mask with wrong shape raises ValueError."""
    from cosma.postproc.despike_mask import DespikeMask
    mask = DespikeMask(num_pings=5, num_beams=10)
    path = tmp_path / "mask.npz"
    mask.save(path)
    with pytest.raises(ValueError, match="shape"):
        DespikeMask.load(path, expected_pings=10, expected_beams=10)


def test_range_gate():
    from cosma.postproc.despike_filters import range_gate
    depths = np.array([[5.0, 10.0, 50.0, np.nan],
                       [2.0, 100.0, 30.0, 0.0]])
    reject = range_gate(depths, min_m=3.0, max_m=60.0)
    assert reject[0, 0] == False
    assert reject[0, 2] == False
    assert reject[1, 0] == True
    assert reject[1, 1] == True
    assert reject[0, 3] == False


def test_median_filter():
    from cosma.postproc.despike_filters import median_filter
    depths = np.array([[10.0, 10.1, 10.2],
                       [10.0, 50.0, 10.1],
                       [10.1, 10.0, 10.3]])
    reject = median_filter(depths, threshold=3.0)
    assert reject[1, 1] == True
    assert reject[0, 0] == False
    assert reject[2, 2] == False


def test_angle_gate():
    from cosma.postproc.despike_filters import angle_gate
    angles = np.array([[-60.0, -30.0, 0.0, 30.0, 60.0]])
    reject = angle_gate(angles, min_deg=-45.0, max_deg=45.0)
    assert reject[0, 0] == True
    assert reject[0, 1] == False
    assert reject[0, 4] == True


def test_undo_stack_limit():
    from cosma.postproc.despike_mask import DespikeMask, _MAX_UNDO
    mask = DespikeMask(num_pings=10, num_beams=10)
    for i in range(_MAX_UNDO + 20):
        mask.reject(np.array([0]), np.array([i % 10]))
    assert len(mask._undo_stack) == _MAX_UNDO


def test_csv_export_refuses_overwrite_input(tmp_path):
    """export_georeferenced_csv raises ValueError if output == input."""
    from cosma.csv_export import export_georeferenced_csv
    igx = tmp_path / "test.IGX"
    p83 = tmp_path / "test.83P"
    igx.write_bytes(b"")
    p83.write_bytes(b"")
    with pytest.raises(ValueError, match="IGX input"):
        export_georeferenced_csv(igx, p83, igx)
    with pytest.raises(ValueError, match="83P input"):
        export_georeferenced_csv(igx, p83, p83)

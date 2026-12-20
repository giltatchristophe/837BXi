"""Tests for the IGX → 83P converter module."""

import pathlib
import struct
import numpy as np
import pytest

from cosma.igx_to_p83 import convert_igx_to_p83, _read_sonar_params
from cosma.beamformer import BeamformerConfig
from cosma.p83_format import iterate_pings, read_beam_profiles


@pytest.fixture
def igx_path():
    p = pathlib.Path("exemple IGX/20250908-144945-0002.IGX")
    if not p.exists():
        pytest.skip("Real IGX file not available")
    return p


@pytest.fixture
def p83_ref_path():
    p = pathlib.Path("exemple IGX/20250908-144945-0002.83P")
    if not p.exists():
        pytest.skip("Reference 83P file not available")
    return p


@pytest.fixture
def small_igx(igx_path, tmp_path):
    """Create a small IGX file with 10 pings for fast tests."""
    data = igx_path.read_bytes()
    ping_size = struct.unpack_from('<I', data, 4)[0]
    subset = data[:10 * ping_size]
    out = tmp_path / "small.IGX"
    out.write_bytes(subset)
    return out


class TestReadSonarParams:
    def test_reads_correct_values(self, igx_path):
        data = igx_path.read_bytes()
        range_m, data_points, freq_khz = _read_sonar_params(data, 0)
        assert range_m == 10.0
        assert data_points == 500
        assert freq_khz == 260


class TestConvertIgxToP83:
    def test_creates_output_file(self, small_igx, tmp_path):
        out = tmp_path / "output.83P"
        result = convert_igx_to_p83(small_igx, out)
        assert result.exists()
        assert result.stat().st_size > 0

    def test_default_output_path(self, small_igx):
        expected = small_igx.with_suffix('.83P')
        try:
            result = convert_igx_to_p83(small_igx)
            assert result == expected
            assert result.exists()
        finally:
            if expected.exists():
                expected.unlink()

    def test_correct_ping_count(self, small_igx, tmp_path):
        out = tmp_path / "output.83P"
        convert_igx_to_p83(small_igx, out)
        count = sum(1 for _ in iterate_pings(out))
        assert count == 10

    def test_header_fields(self, small_igx, tmp_path):
        out = tmp_path / "output.83P"
        convert_igx_to_p83(small_igx, out)

        for idx, hdr, _ in iterate_pings(out):
            assert hdr.magic == b'83P'
            assert hdr.num_beams == 480
            assert hdr.range_resolution_mm == 2
            assert hdr.ping_number == idx + 1
            if idx >= 2:
                break

    def test_nav_data_preserved(self, small_igx, tmp_path):
        from cosma.igx_reader import read_ping_nav
        igx_data = small_igx.read_bytes()
        igx_nav = read_ping_nav(igx_data, 0)

        out = tmp_path / "output.83P"
        convert_igx_to_p83(small_igx, out)

        for _, hdr, _ in iterate_pings(out):
            assert abs(hdr.lat - igx_nav.lat) < 0.001
            assert abs(hdr.lon - igx_nav.lon) < 0.001
            break

    def test_beam_ranges_nonzero(self, small_igx, tmp_path):
        out = tmp_path / "output.83P"
        convert_igx_to_p83(small_igx, out)

        for _, hdr, pdata in iterate_pings(out):
            ranges, _ = read_beam_profiles(pdata, hdr)
            assert np.count_nonzero(ranges) > 100
            break

    def test_progress_callback(self, small_igx, tmp_path):
        out = tmp_path / "output.83P"
        calls = []
        convert_igx_to_p83(small_igx, out, progress_callback=lambda c, t: calls.append((c, t)))
        assert len(calls) > 0
        assert calls[-1][0] == 10
        assert calls[-1][1] == 10

    def test_with_intensity(self, small_igx, tmp_path):
        out = tmp_path / "output.83P"
        convert_igx_to_p83(small_igx, out, include_intensity=True)
        for _, hdr, pdata in iterate_pings(out):
            _, intensities = read_beam_profiles(pdata, hdr)
            assert intensities is not None
            assert np.any(intensities > 0)
            break

    def test_invalid_file_raises(self, tmp_path):
        bad = tmp_path / "bad.IGX"
        bad.write_bytes(b"NOT_IGX")
        with pytest.raises(ValueError, match="Not a valid IGX"):
            convert_igx_to_p83(bad)


class TestConversionAccuracy:
    """Full accuracy test against DeltaT_Xi.exe reference output."""

    def test_accuracy_against_reference(self, igx_path, p83_ref_path, tmp_path):
        """Convert 100 pings and compare with DeltaT_Xi.exe output."""
        data = igx_path.read_bytes()
        ping_size = struct.unpack_from('<I', data, 4)[0]
        subset = data[:100 * ping_size]
        subset_igx = tmp_path / "subset.IGX"
        subset_igx.write_bytes(subset)

        out = tmp_path / "converted.83P"
        config = BeamformerConfig(range_smooth_samples=7, skip_samples=20)
        convert_igx_to_p83(subset_igx, out, config=config)

        our = {}
        for idx, hdr, pdata in iterate_pings(out):
            ranges, _ = read_beam_profiles(pdata, hdr)
            our[hdr.ping_number] = ranges * hdr.range_resolution_mm / 1000.0

        ref = {}
        for idx, hdr, pdata in iterate_pings(p83_ref_path):
            if hdr.ping_number > 100:
                break
            ranges, _ = read_beam_profiles(pdata, hdr)
            ref[hdr.ping_number] = ranges * hdr.range_resolution_mm / 1000.0

        beam_angles = -60 + np.arange(480) * 0.25
        angle_mask = np.abs(beam_angles) <= 45

        all_diffs = []
        for pnum in our:
            if pnum not in ref:
                continue
            valid = angle_mask & (ref[pnum] > 0)
            if np.any(valid):
                diffs = np.abs(our[pnum][valid] - ref[pnum][valid])
                all_diffs.extend(diffs.tolist())

        all_diffs = np.array(all_diffs)
        median = np.median(all_diffs)
        pct_10cm = np.mean(all_diffs < 0.10)
        pct_20cm = np.mean(all_diffs < 0.20)

        assert median < 0.05, f"Median error {median:.4f}m > 5cm"
        assert pct_10cm > 0.80, f"{pct_10cm:.1%} within 10cm < 80%"
        assert pct_20cm > 0.90, f"{pct_20cm:.1%} within 20cm < 90%"

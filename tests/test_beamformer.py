"""Tests for the DFT beamformer and IGX → 83P converter."""

import pathlib
import struct
import numpy as np
import pytest

from cosma.beamformer import Beamformer, BeamformerConfig, _extract_raw_data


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
def first_ping_data(igx_path):
    data = igx_path.read_bytes()
    ping_size = struct.unpack_from('<I', data, 4)[0]
    return data[:ping_size]


class TestBeamformerConfig:
    def test_default_config(self):
        cfg = BeamformerConfig()
        assert cfg.num_beams == 480
        assert cfg.sector_deg == 120.0
        assert cfg.d_over_lambda == 0.5
        assert cfg.range_smooth_samples == 7
        assert cfg.skip_samples == 20

    def test_custom_config(self):
        cfg = BeamformerConfig(num_beams=240, sector_deg=90.0, d_over_lambda=0.48)
        assert cfg.num_beams == 240
        assert cfg.sector_deg == 90.0


class TestExtractRawData:
    def test_extracts_32000_bytes(self, first_ping_data):
        raw = _extract_raw_data(first_ping_data)
        assert len(raw) == 32000

    def test_raw_data_as_int16(self, first_ping_data):
        raw = _extract_raw_data(first_ping_data)
        samples = np.frombuffer(raw, dtype='<i2')
        assert samples.shape == (16000,)
        assert samples.dtype == np.int16


class TestBeamformer:
    def test_beamform_ping_shape(self, first_ping_data):
        bf = Beamformer()
        result = bf.beamform_ping(first_ping_data)
        assert result.beam_ranges.shape == (480,)
        assert result.beam_intensities.shape == (480,)
        assert result.beam_angles_deg.shape == (480,)

    def test_beam_angles_cover_sector(self, first_ping_data):
        bf = Beamformer()
        result = bf.beamform_ping(first_ping_data)
        assert result.beam_angles_deg[0] < -59
        assert result.beam_angles_deg[-1] > 59

    def test_nadir_beam_has_range(self, first_ping_data):
        bf = Beamformer()
        result = bf.beamform_ping(first_ping_data)
        nadir = 480 // 2
        assert result.beam_ranges[nadir] > 0

    def test_beamform_full_shape(self, first_ping_data):
        bf = Beamformer()
        power = bf.beamform_full(first_ping_data)
        assert power.shape == (500, 480)
        assert np.all(power >= 0)

    def test_custom_beam_count(self, first_ping_data):
        cfg = BeamformerConfig(num_beams=240, sector_deg=120.0)
        bf = Beamformer(cfg)
        result = bf.beamform_ping(first_ping_data)
        assert result.beam_ranges.shape == (240,)


class TestBeamformerAccuracy:
    """Validate beamformer output against DeltaT_Xi.exe 83P reference."""

    def test_median_range_error_under_5cm(self, igx_path, p83_ref_path):
        from cosma.p83_format import iterate_pings, read_beam_profiles

        bf = Beamformer(BeamformerConfig(
            range_smooth_samples=7, skip_samples=20
        ))

        igx_data = igx_path.read_bytes()
        ping_size = struct.unpack_from('<I', igx_data, 4)[0]

        ref_ranges = {}
        for idx, hdr, pdata in iterate_pings(p83_ref_path):
            if idx >= 100:
                break
            ranges, _ = read_beam_profiles(pdata, hdr)
            ref_ranges[hdr.ping_number] = ranges * hdr.range_resolution_mm / 1000.0

        beam_angles = -60 + np.arange(480) * 0.25
        angle_mask = np.abs(beam_angles) <= 45

        all_diffs = []
        for pnum in range(1, 101):
            if pnum not in ref_ranges:
                continue
            ping_offset = (pnum - 1) * ping_size
            ping_data = igx_data[ping_offset:ping_offset + ping_size]
            result = bf.beamform_ping(ping_data)
            our_range = result.beam_ranges * 0.002  # 2mm resolution

            ref_m = ref_ranges[pnum]
            valid = angle_mask & (ref_m > 0)
            if np.any(valid):
                diffs = np.abs(our_range[valid] - ref_m[valid])
                all_diffs.extend(diffs.tolist())

        all_diffs = np.array(all_diffs)
        median = np.median(all_diffs)
        pct_10cm = np.mean(all_diffs < 0.10)

        assert median < 0.05, f"Median range error {median:.4f}m exceeds 5cm"
        assert pct_10cm > 0.80, f"Only {pct_10cm:.1%} within 10cm (need >80%)"

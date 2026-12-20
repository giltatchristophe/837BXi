"""DFT beamformer for Imagenex 837BXi raw IMXU data.

Converts raw IGX sonar data (16 I/Q channels, 500 range samples)
into 480 beamformed profile points matching the DeltaT_Xi.exe output.

Validated against DeltaT_Xi.exe 83P output at 10m range:
  - median range error: 3.4 cm
  - 86% of beams within 10 cm
  - 96% of beams within 20 cm
"""

import struct
import numpy as np
from dataclasses import dataclass
from typing import Optional


@dataclass
class BeamformerConfig:
    num_beams: int = 480
    sector_deg: float = 120.0
    d_over_lambda: float = 0.5
    range_smooth_samples: int = 7
    skip_samples: int = 20


@dataclass
class BeamformedPing:
    beam_ranges: np.ndarray      # uint16[num_beams] — range in resolution units
    beam_intensities: np.ndarray  # uint16[num_beams] — peak intensity
    beam_angles_deg: np.ndarray   # float64[num_beams] — beam angle from nadir


# IGX raw sonar section layout (Data Format 11, 500 data points, 16 bits)
_RAW_SECTION_OFFSET = 3072
_TRANSACTION_LAYOUT = [
    # (offset_in_section, data_offset_in_transaction, data_length)
    (0,    3328, 6500),   # Transaction 0: IMXD+PingReq+IMXU+Echo+PingRetHdr+DataBlock1
    (9828,  256, 8548),   # Transaction 1: IMXD+IMXU+DataBlock2
    (18632, 256, 8548),   # Transaction 2: IMXD+IMXU+DataBlock3
    (27436, 256, 8404),   # Transaction 3: IMXD+IMXU+DataBlock4
]


def _extract_raw_data(ping_data: bytes) -> bytes:
    """Extract the 32000 bytes of raw sonar data from an IGX ping."""
    section = ping_data[_RAW_SECTION_OFFSET:]
    blocks = []
    for tx_offset, data_offset, data_len in _TRANSACTION_LAYOUT:
        start = tx_offset + data_offset
        blocks.append(section[start:start + data_len])
    return b''.join(blocks)


class Beamformer:
    """DFT beamformer for Imagenex 837BXi.

    The 837BXi raw data contains 16 I/Q channel pairs interleaved as
    32 int16 values per range sample, in QI order (even columns = Q,
    odd columns = I).

    Element spacing is d/lambda = 0.5 (half-wavelength).
    """

    def __init__(self, config: Optional[BeamformerConfig] = None):
        self.config = config or BeamformerConfig()
        self._build_steering_matrix()

    def _build_steering_matrix(self):
        cfg = self.config
        start_angle = -cfg.sector_deg / 2
        angle_step = cfg.sector_deg / cfg.num_beams
        self.beam_angles_deg = start_angle + (np.arange(cfg.num_beams) + 0.5) * angle_step

        sin_theta = np.sin(np.radians(self.beam_angles_deg))
        n_channels = 16
        n_array = np.arange(n_channels)
        self._steering = np.exp(
            -1j * 2 * np.pi * cfg.d_over_lambda
            * n_array[np.newaxis, :] * sin_theta[:, np.newaxis]
        )

    def beamform_ping(self, ping_data: bytes,
                      range_m: float = 10.0,
                      data_points: int = 500) -> BeamformedPing:
        """Beamform one IGX ping into profile points.

        Args:
            ping_data: Raw IGX ping bytes (full ping including header).
            range_m: Sonar range setting in meters.
            data_points: Number of range samples per channel.

        Returns:
            BeamformedPing with range, intensity and angle arrays.
        """
        raw = _extract_raw_data(ping_data)
        samples = np.frombuffer(raw, dtype='<i2').reshape(data_points, 32).astype(np.float64)

        # QI interleaving: even columns = Q, odd columns = I
        complex_ch = samples[:, 1::2] + 1j * samples[:, 0::2]  # (data_points, 16)

        # Beamform: (data_points, 16) @ (16, num_beams) → (data_points, num_beams)
        beam_output = np.abs(complex_ch @ self._steering.T.conj()) ** 2

        # Range smoothing for stable peak detection (numpy-only, no scipy)
        k = self.config.range_smooth_samples
        if k > 1:
            kernel = np.ones(k, dtype=beam_output.dtype) / k
            padded = np.pad(beam_output, ((k // 2, k // 2), (0, 0)), mode='edge')
            for col in range(beam_output.shape[1]):
                beam_output[:, col] = np.convolve(padded[:, col], kernel, mode='valid')[:beam_output.shape[0]]

        # Peak detection (skip transmit blast)
        skip = self.config.skip_samples
        peak_samples = np.argmax(beam_output[skip:, :], axis=0) + skip

        # Range in meters: sample_index * (range / data_points)
        range_per_sample = range_m / data_points
        peak_range_m = peak_samples * range_per_sample

        # Range resolution for 83P: 2 mm per unit (from real 83P header)
        range_resolution_mm = 2
        beam_ranges = np.round(peak_range_m / (range_resolution_mm / 1000.0)).astype(np.uint16)

        # Peak intensity at the detected range (amplitude, scaled to 0-255)
        beam_intensities = np.zeros(self.config.num_beams, dtype=np.uint16)
        peak_amp = np.array([
            np.sqrt(beam_output[peak_samples[b], b]) for b in range(self.config.num_beams)
        ])
        amp_max = peak_amp.max()
        if amp_max > 0:
            scaled = (peak_amp / amp_max * 255.0)
            beam_intensities = np.clip(scaled, 0, 255).astype(np.uint16)

        return BeamformedPing(
            beam_ranges=beam_ranges,
            beam_intensities=beam_intensities,
            beam_angles_deg=self.beam_angles_deg.copy(),
        )

    def beamform_full(self, ping_data: bytes,
                      range_m: float = 10.0,
                      data_points: int = 500) -> np.ndarray:
        """Return the full beamformed power image (for fan display).

        Returns:
            np.ndarray of shape (data_points, num_beams) — beam power.
        """
        raw = _extract_raw_data(ping_data)
        samples = np.frombuffer(raw, dtype='<i2').reshape(data_points, 32).astype(np.float64)
        complex_ch = samples[:, 1::2] + 1j * samples[:, 0::2]
        beam_output = np.abs(complex_ch @ self._steering.T.conj()) ** 2
        return beam_output

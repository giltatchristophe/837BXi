import struct
from pathlib import Path


def _to_nmea_lat(lat_val):
    hem = 'N' if lat_val >= 0 else 'S'
    lat_val = abs(lat_val)
    deg = int(lat_val)
    minutes = (lat_val - deg) * 60.0
    return f"{deg:02d}.{minutes:08.5f} {hem}".encode('ascii')


def _to_nmea_lon(lon_val):
    hem = 'E' if lon_val >= 0 else 'W'
    lon_val = abs(lon_val)
    deg = int(lon_val)
    minutes = (lon_val - deg) * 60.0
    return f"{deg:03d}.{minutes:08.5f} {hem}".encode('ascii')


def _make_synthetic_p83(tmp_path):
    num_beams = 1
    p83_size = 256 + num_beams * 4
    p83_data = bytearray(p83_size)
    p83_data[0:3] = b'83P'
    p83_data[3] = 12
    struct.pack_into('>H', p83_data, 4, p83_size)

    # Date/time
    p83_data[8:19] = b'08-SEP-2025'
    p83_data[20:28] = b'15:30:20'

    # NMEA lat/lon
    lat_bytes = _to_nmea_lat(48.0)
    lon_bytes = _to_nmea_lon(-3.0)
    p83_data[33:33 + len(lat_bytes)] = lat_bytes
    p83_data[48:48 + len(lon_bytes)] = lon_bytes

    # Heading with valid flag
    heading_raw = int(90.0 * 10) | 0x8000
    struct.pack_into('>H', p83_data, 68, heading_raw)
    # Pitch/roll valid
    struct.pack_into('>H', p83_data, 64, 900 | 0x8000)
    struct.pack_into('>H', p83_data, 66, 900 | 0x8000)

    struct.pack_into('>H', p83_data, 70, num_beams)
    struct.pack_into('>H', p83_data, 72, 500)
    struct.pack_into('>H', p83_data, 76, 15000)
    p83_data[78] = 100
    struct.pack_into('>H', p83_data, 85, 2)
    p83_data[117] = 1
    struct.pack_into('>H', p83_data, 256, 5000)
    struct.pack_into('>H', p83_data, 258, 128)

    p83_path = tmp_path / "test.83P"
    p83_path.write_bytes(bytes(p83_data))
    return p83_path


def test_cli_georef_basic(tmp_path):
    """CLI parses --p83, --output and runs export."""
    from cosma.cli_georef import main
    p83_path = _make_synthetic_p83(tmp_path)
    out_path = tmp_path / "output.csv"
    exit_code = main(["--p83", str(p83_path), "--output", str(out_path)])
    assert exit_code == 0
    assert out_path.exists()


def test_cli_georef_missing_file(tmp_path):
    """CLI returns exit code 2 for missing input file."""
    from cosma.cli_georef import main
    exit_code = main(["--p83", "nonexistent.83P", "--output", str(tmp_path / "out.csv")])
    assert exit_code == 2

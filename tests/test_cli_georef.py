import struct
from pathlib import Path


def _make_synthetic_pair(tmp_path):
    igx_ping_size = 39312
    igx_data = bytearray(igx_ping_size)
    igx_data[0:3] = b'IGX'
    struct.pack_into('<I', igx_data, 4, igx_ping_size)
    igx_data[10:28] = b"08092025153020355" + b"0"
    struct.pack_into('<d', igx_data, 394, 48.0)
    struct.pack_into('<d', igx_data, 402, -3.0)
    struct.pack_into('<f', igx_data, 418, 90.0)
    igx_path = tmp_path / "test.IGX"
    igx_path.write_bytes(bytes(igx_data))

    p83_size = 256 + 4
    p83_data = bytearray(p83_size)
    p83_data[0:3] = b'83P'
    struct.pack_into('>H', p83_data, 4, p83_size)
    struct.pack_into('>H', p83_data, 70, 1)
    struct.pack_into('>H', p83_data, 85, 2)
    p83_data[117] = 1
    struct.pack_into('>H', p83_data, 256, 5000)
    struct.pack_into('>H', p83_data, 258, 128)
    p83_path = tmp_path / "test.83P"
    p83_path.write_bytes(bytes(p83_data))

    return igx_path, p83_path


def test_cli_georef_basic(tmp_path):
    """CLI parses --igx, --p83, --output and runs export."""
    from cosma.cli_georef import main
    igx_path, p83_path = _make_synthetic_pair(tmp_path)
    out_path = tmp_path / "output.csv"
    exit_code = main(["--igx", str(igx_path), "--p83", str(p83_path), "--output", str(out_path)])
    assert exit_code == 0
    assert out_path.exists()


def test_cli_georef_missing_file(tmp_path):
    """CLI returns exit code 2 for missing input file."""
    from cosma.cli_georef import main
    exit_code = main(["--igx", "nonexistent.IGX", "--p83", "nonexistent.83P", "--output", str(tmp_path / "out.csv")])
    assert exit_code == 2

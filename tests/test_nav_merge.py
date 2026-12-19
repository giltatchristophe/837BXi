import pathlib
import struct
import tempfile
from cosma.nav_merge import merge_nav

REF_IGX = pathlib.Path("exemple IGX/20250811-174022-0001.IGX")
REF_83P = pathlib.Path("exemple IGX/20250811-174022-0001.83P")


def test_merge_injects_heading():
    with tempfile.NamedTemporaryFile(suffix=".83P", delete=False) as f:
        out = pathlib.Path(f.name)
    try:
        result = merge_nav(REF_IGX, REF_83P, out)
        assert result.total_pings == 347
        data = out.read_bytes()
        hdr_raw = struct.unpack_from(">H", data, 68)[0]
        h_flag = bool(hdr_raw & 0x8000)
        h_value = (hdr_raw & 0x7FFF) / 10.0
        assert h_flag is True
        assert abs(h_value - 142.0) < 0.1
        ext_h = struct.unpack_from("<f", data, 146)[0]
        assert abs(ext_h - 142.0) < 0.1
        assert data[137] & 0x01
    finally:
        out.unlink(missing_ok=True)


def test_merge_preserves_profile_ranges():
    with tempfile.NamedTemporaryFile(suffix=".83P", delete=False) as f:
        out = pathlib.Path(f.name)
    try:
        merge_nav(REF_IGX, REF_83P, out)
        original = REF_83P.read_bytes()
        merged = out.read_bytes()
        assert len(merged) == len(original)
        total_bytes = struct.unpack_from(">H", original, 4)[0]
        for p in range(347):
            off = p * total_bytes
            assert merged[off + 256:off + total_bytes] == original[off + 256:off + total_bytes], f"Ping {p} profile data modified"
    finally:
        out.unlink(missing_ok=True)


def test_merge_no_nav_leaves_flags_unset():
    beams = 4
    total = 256 + beams * 2
    p83_ping = bytearray(total)
    p83_ping[0:3] = b"83P"
    p83_ping[3] = 12
    struct.pack_into(">H", p83_ping, 4, total)
    struct.pack_into(">H", p83_ping, 70, beams)
    p83_data = bytes(p83_ping) * 2

    igx_ping = bytearray(39312)
    igx_ping[0:3] = b"IGX"
    igx_ping[65] = 0x00
    igx_data = bytes(igx_ping) * 2

    with tempfile.NamedTemporaryFile(suffix=".83P", delete=False) as f83:
        pathlib.Path(f83.name).write_bytes(p83_data)
    with tempfile.NamedTemporaryFile(suffix=".IGX", delete=False) as figx:
        pathlib.Path(figx.name).write_bytes(igx_data)
    with tempfile.NamedTemporaryFile(suffix=".83P", delete=False) as fout:
        out_path = pathlib.Path(fout.name)

    try:
        result = merge_nav(pathlib.Path(figx.name), pathlib.Path(f83.name), out_path)
        assert result.no_nav_count == 2
        data = out_path.read_bytes()
        h_raw = struct.unpack_from(">H", data, 68)[0]
        assert not (h_raw & 0x8000), "H flag should not be set"
        p_raw = struct.unpack_from(">H", data, 64)[0]
        assert not (p_raw & 0x8000), "P flag should not be set"
    finally:
        for p in [f83.name, figx.name, fout.name]:
            pathlib.Path(p).unlink(missing_ok=True)


def test_merge_ping_count_mismatch_raises():
    import pytest
    beams = 4
    total = 256 + beams * 2
    p83_ping = bytearray(total)
    p83_ping[0:3] = b"83P"
    p83_ping[3] = 12
    struct.pack_into(">H", p83_ping, 4, total)
    struct.pack_into(">H", p83_ping, 70, beams)
    p83_data = bytes(p83_ping)

    igx_data = bytes(39312) * 2

    with tempfile.NamedTemporaryFile(suffix=".83P", delete=False) as f83:
        pathlib.Path(f83.name).write_bytes(p83_data)
    with tempfile.NamedTemporaryFile(suffix=".IGX", delete=False) as figx:
        pathlib.Path(figx.name).write_bytes(igx_data)
    with tempfile.NamedTemporaryFile(suffix=".83P", delete=False) as fout:
        out_path = pathlib.Path(fout.name)

    try:
        with pytest.raises(ValueError, match="[Pp]ing count"):
            merge_nav(pathlib.Path(figx.name), pathlib.Path(f83.name), out_path)
    finally:
        for p in [f83.name, figx.name, fout.name]:
            pathlib.Path(p).unlink(missing_ok=True)

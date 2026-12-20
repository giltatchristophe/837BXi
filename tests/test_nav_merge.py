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


def test_merge_no_nav_preserves_existing_flags():
    """When IGX has status_byte_3=0 (no GPS/IMU), merge must preserve existing 83P flags and values."""
    beams = 4
    total = 256 + beams * 2
    p83_ping = bytearray(total)
    p83_ping[0:3] = b"83P"
    p83_ping[3] = 12
    struct.pack_into(">H", p83_ping, 4, total)
    struct.pack_into(">H", p83_ping, 70, beams)
    # Pre-set roll valid flag and a non-zero roll value (like Imagenex does)
    from cosma.p83_format import encode_pitch_roll, encode_heading
    struct.pack_into(">H", p83_ping, 64, encode_pitch_roll(5.0, True))   # P valid, 5.0°
    struct.pack_into(">H", p83_ping, 66, encode_pitch_roll(-2.0, True))  # R valid, -2.0°
    struct.pack_into(">H", p83_ping, 68, encode_heading(45.0, True))     # H valid, 45.0°
    p83_data = bytes(p83_ping) * 2

    igx_ping = bytearray(39312)
    igx_ping[0:3] = b"IGX"
    struct.pack_into('<I', igx_ping, 4, 39312)
    igx_ping[65] = 0x00  # no nav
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
        # All existing flags and values must be preserved
        h_raw = struct.unpack_from(">H", data, 68)[0]
        assert h_raw & 0x8000, "H flag should be preserved"
        assert abs((h_raw & 0x7FFF) / 10.0 - 45.0) < 0.1
        p_raw = struct.unpack_from(">H", data, 64)[0]
        assert p_raw & 0x8000, "P flag should be preserved"
        r_raw = struct.unpack_from(">H", data, 66)[0]
        assert r_raw & 0x8000, "R flag should be preserved"
    finally:
        for p in [f83.name, figx.name, fout.name]:
            pathlib.Path(p).unlink(missing_ok=True)


def test_merge_partial_nav_preserves_roll():
    """When IGX has GPS but no PRH, merge must inject heading but preserve existing roll/pitch."""
    beams = 4
    total = 256 + beams * 2
    p83_ping = bytearray(total)
    p83_ping[0:3] = b"83P"
    p83_ping[3] = 12
    struct.pack_into(">H", p83_ping, 4, total)
    struct.pack_into(">H", p83_ping, 70, beams)
    # Imagenex sets R valid with roll=0.0
    from cosma.p83_format import encode_pitch_roll
    struct.pack_into(">H", p83_ping, 66, encode_pitch_roll(0.0, True))  # R valid
    struct.pack_into(">H", p83_ping, 64, encode_pitch_roll(0.0, True))  # P valid
    p83_data = bytes(p83_ping)

    igx_ping = bytearray(39312)
    igx_ping[0:3] = b"IGX"
    struct.pack_into('<I', igx_ping, 4, 39312)
    igx_ping[65] = 0x01  # GPS valid, PRH not valid
    struct.pack_into("<f", igx_ping, 418, 142.0)  # heading
    igx_data = bytes(igx_ping)

    with tempfile.NamedTemporaryFile(suffix=".83P", delete=False) as f83:
        pathlib.Path(f83.name).write_bytes(p83_data)
    with tempfile.NamedTemporaryFile(suffix=".IGX", delete=False) as figx:
        pathlib.Path(figx.name).write_bytes(igx_data)
    with tempfile.NamedTemporaryFile(suffix=".83P", delete=False) as fout:
        out_path = pathlib.Path(fout.name)

    try:
        result = merge_nav(pathlib.Path(figx.name), pathlib.Path(f83.name), out_path)
        assert result.nav_injected_count == 1
        data = out_path.read_bytes()
        # Heading should be injected
        h_raw = struct.unpack_from(">H", data, 68)[0]
        assert h_raw & 0x8000, "H flag should be set"
        assert abs((h_raw & 0x7FFF) / 10.0 - 142.0) < 0.1
        # Roll flag must be PRESERVED from original 83P
        r_raw = struct.unpack_from(">H", data, 66)[0]
        assert r_raw & 0x8000, "R flag should be preserved from original 83P"
        # Pitch flag must be PRESERVED from original 83P
        p_raw = struct.unpack_from(">H", data, 64)[0]
        assert p_raw & 0x8000, "P flag should be preserved from original 83P"
    finally:
        for p in [f83.name, figx.name, fout.name]:
            pathlib.Path(p).unlink(missing_ok=True)


def test_merge_output_clobber_raises():
    """Merge must refuse if output path equals either input."""
    import pytest
    p83 = pathlib.Path("exemple IGX/20250811-174022-0001.83P")
    igx = pathlib.Path("exemple IGX/20250811-174022-0001.IGX")
    with pytest.raises(ValueError, match="[Oo]utput.*input"):
        merge_nav(igx, p83, p83)


def test_merge_validates_magic_bytes():
    """Merge must reject files that don't start with correct magic bytes."""
    import pytest
    beams = 4
    total = 256 + beams * 2
    # Create a file with wrong magic
    bad_p83 = bytearray(total)
    bad_p83[0:3] = b"BAD"
    struct.pack_into(">H", bad_p83, 4, total)

    igx_data = bytearray(39312)
    igx_data[0:3] = b"IGX"
    struct.pack_into('<I', igx_data, 4, 39312)

    with tempfile.NamedTemporaryFile(suffix=".83P", delete=False) as f83:
        pathlib.Path(f83.name).write_bytes(bad_p83)
    with tempfile.NamedTemporaryFile(suffix=".IGX", delete=False) as figx:
        pathlib.Path(figx.name).write_bytes(igx_data)
    with tempfile.NamedTemporaryFile(suffix=".83P", delete=False) as fout:
        out_path = pathlib.Path(fout.name)

    try:
        with pytest.raises(ValueError, match="83P"):
            merge_nav(pathlib.Path(figx.name), pathlib.Path(f83.name), out_path)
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

    igx_ping = bytearray(39312)
    igx_ping[0:3] = b"IGX"
    struct.pack_into('<I', igx_ping, 4, 39312)
    igx_data = bytes(igx_ping) * 2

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

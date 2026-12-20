"""Tests for the post-processing GUI shell, skins, and workers."""
import struct
import pytest


IGX_PING_SIZE = 39312


def _make_test_files(tmp_path, num_pings=2, num_beams=3,
                     lat=48.0, lon=-3.0, heading=90.0):
    """Create minimal synthetic IGX + 83P file pair for testing."""
    p83_ping_size = 256 + num_beams * 4

    igx_data = bytearray(IGX_PING_SIZE * num_pings)
    for i in range(num_pings):
        off = i * IGX_PING_SIZE
        igx_data[off:off + 3] = b'IGX'
        struct.pack_into('<I', igx_data, off + 4, IGX_PING_SIZE)
        igx_data[off + 10:off + 28] = b"08092025153020355" + b"0"
        struct.pack_into('<d', igx_data, off + 394, lat)
        struct.pack_into('<d', igx_data, off + 402, lon)
        struct.pack_into('<f', igx_data, off + 418, heading)
        struct.pack_into('<f', igx_data, off + 422, 1.0)  # pitch
        struct.pack_into('<f', igx_data, off + 426, 1.0)  # roll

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

    p83_data = bytearray(p83_ping_size * num_pings)
    for i in range(num_pings):
        off = i * p83_ping_size
        p83_data[off:off + 3] = b'83P'
        p83_data[off + 3] = 12
        struct.pack_into('>H', p83_data, off + 4, p83_ping_size)
        struct.pack_into('>H', p83_data, off + 70, num_beams)
        struct.pack_into('>H', p83_data, off + 72, 500)
        struct.pack_into('>H', p83_data, off + 85, 2)
        struct.pack_into('>H', p83_data, off + 76, 15000)
        p83_data[off + 78] = 100
        p83_data[off + 117] = 1
        lat_bytes = _to_nmea_lat(lat)
        lon_bytes = _to_nmea_lon(lon)
        p83_data[off + 33:off + 33 + len(lat_bytes)] = lat_bytes
        p83_data[off + 48:off + 48 + len(lon_bytes)] = lon_bytes
        heading_raw = int(heading * 10) | 0x8000
        struct.pack_into('>H', p83_data, off + 68, heading_raw)
        struct.pack_into('>H', p83_data, off + 64, 900 | 0x8000)
        struct.pack_into('>H', p83_data, off + 66, 900 | 0x8000)
        for b in range(num_beams):
            struct.pack_into('>H', p83_data, off + 256 + b * 2, 5000)
            struct.pack_into('>H', p83_data, off + 256 + num_beams * 2 + b * 2, 128)

    igx_path = tmp_path / "test.IGX"
    igx_path.write_bytes(bytes(igx_data))
    p83_path = tmp_path / "test.83P"
    p83_path.write_bytes(bytes(p83_data))
    return igx_path, p83_path


def test_get_skin_professional():
    from cosma.postproc.skin import get_skin
    ss = get_skin("professional")
    assert isinstance(ss, str)
    assert "#1a1a2e" in ss


def test_get_skin_wc3():
    from cosma.postproc.skin import get_skin
    ss = get_skin("wc3")
    assert isinstance(ss, str)
    assert "#00ff41" in ss


def test_get_skin_unknown_raises():
    from cosma.postproc.skin import get_skin
    with pytest.raises(ValueError):
        get_skin("nonexistent")


def test_main_window_creates(qtbot):
    from cosma.postproc.main_window import MainWindow
    win = MainWindow(skin_name="professional")
    qtbot.addWidget(win)
    assert win.tab_widget.count() == 5
    assert win.windowTitle() == "COSMA DeltaT-Xi Post-Processing"


def test_merge_worker_runs(tmp_path, qtbot):
    """MergeWorker calls merge_nav and emits finished with MergeResult."""
    from cosma.postproc.workers import MergeWorker
    igx_path, p83_path = _make_test_files(tmp_path, num_pings=2, num_beams=1)
    out_path = tmp_path / "output.83P"
    worker = MergeWorker(igx_path, p83_path, out_path)
    results = []
    worker.finished.connect(results.append)
    with qtbot.waitSignal(worker.finished, timeout=5000):
        worker.start()
    assert len(results) == 1
    assert results[0].total_pings == 2


def test_merge_tab_bad_file(tmp_path, qtbot):
    """MergeWorker emits error for a corrupt file."""
    from cosma.postproc.workers import MergeWorker
    bad_igx = tmp_path / "bad.IGX"
    bad_igx.write_bytes(b"not an IGX file")
    p83_path = tmp_path / "dummy.83P"
    p83_path.write_bytes(b"83P" + b"\x00" * 300)
    out_path = tmp_path / "out.83P"
    worker = MergeWorker(bad_igx, p83_path, out_path)
    errors = []
    worker.error.connect(errors.append)
    with qtbot.waitSignal(worker.error, timeout=5000):
        worker.start()
    assert len(errors) == 1
    assert "valid" in errors[0].lower() or "igx" in errors[0].lower()


def test_export_progress_callback(tmp_path):
    from cosma.csv_export import export_georeferenced_csv
    _, p83_path = _make_test_files(tmp_path, num_pings=3, num_beams=1)
    out_path = tmp_path / "output.csv"
    calls = []
    stats = export_georeferenced_csv(p83_path, out_path,
                                      progress_callback=lambda cur, tot: calls.append((cur, tot)))
    assert len(calls) >= 1
    assert calls[-1][0] == calls[-1][1]


def test_export_worker_runs(tmp_path, qtbot):
    from cosma.postproc.workers import ExportWorker
    _, p83_path = _make_test_files(tmp_path, num_pings=2, num_beams=1)
    out_path = tmp_path / "output.csv"
    worker = ExportWorker(p83_path, out_path)
    results = []
    worker.finished.connect(results.append)
    with qtbot.waitSignal(worker.finished, timeout=5000):
        worker.start()
    assert results[0].processed_pings == 2


def test_export_tab_empty_file(tmp_path, qtbot):
    """Export of zero-ping files produces finished with zero stats, no crash."""
    from cosma.postproc.workers import ExportWorker
    p83_path = tmp_path / "empty.83P"
    p83_path.write_bytes(b"")
    out_path = tmp_path / "output.csv"
    worker = ExportWorker(p83_path, out_path)
    finished = []
    worker.finished.connect(finished.append)
    errors = []
    worker.error.connect(errors.append)
    with qtbot.waitSignal(worker.finished, timeout=5000):
        worker.start()
    assert len(finished) == 1
    assert finished[0].total_pings == 0


def test_cloud_worker_runs(tmp_path, qtbot):
    from cosma.postproc.workers import CloudWorker
    _, p83_path = _make_test_files(tmp_path, num_pings=2, num_beams=3)
    worker = CloudWorker(p83_path, max_points=500000)
    results = []
    worker.finished.connect(results.append)
    with qtbot.waitSignal(worker.finished, timeout=5000):
        worker.start()
    assert results[0].num_pings == 2


def test_despike_tab_creates(qtbot):
    from cosma.postproc.tab_despike import DespikeTab
    tab = DespikeTab(skin_name="professional")
    qtbot.addWidget(tab)
    assert tab.plot_widget is not None


def test_app_launches(qtbot):
    from cosma.postproc.main_window import MainWindow
    win = MainWindow(skin_name="wc3")
    qtbot.addWidget(win)
    assert win.tab_widget.count() == 5
    import sys
    assert "pymavlink" not in sys.modules

"""Tests for the post-processing GUI shell, skins, and workers."""
import pytest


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
    assert win.tab_widget.count() == 4
    assert win.windowTitle() == "COSMA DeltaT-Xi Post-Processing"

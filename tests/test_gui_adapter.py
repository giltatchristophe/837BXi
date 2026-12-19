import pytest
from unittest.mock import MagicMock


def test_engine_uses_supplied_collector():
    """When pymavlink_collector is passed, the engine uses it instead of creating one."""
    mock_collector = MagicMock()
    mock_collector.is_connected.return_value = True
    from DeltaT_Xi_StoreData_pymavlink import DeltaTXiStoreData
    engine = DeltaTXiStoreData(
        enable_mavlink=True,
        pymavlink_collector=mock_collector,
    )
    assert engine.pymavlink_collector is mock_collector
    assert engine.enable_mavlink is True


def test_gui_adapter_log_signal(qtbot):
    """GUIAdapter.log_message() emits log_signal with the message text."""
    from cosma.gui.adapter import GUIAdapter
    adapter = GUIAdapter()
    received = []
    adapter.log_signal.connect(received.append)
    adapter.log_message("test message")
    assert received == ["test message"]


def test_gui_adapter_is_running():
    """GUIAdapter.is_running starts True and can be set to False."""
    from cosma.gui.adapter import GUIAdapter
    adapter = GUIAdapter()
    assert adapter.is_running is True
    adapter.is_running = False
    assert adapter.is_running is False

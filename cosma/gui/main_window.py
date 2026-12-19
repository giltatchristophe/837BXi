import os
import time
import threading

from PySide6.QtCore import Qt, QTimer, Slot
from PySide6.QtWidgets import (
    QMainWindow, QToolBar, QMessageBox,
)
from PySide6.QtGui import QAction

from cosma.gui.survey_dashboard import SurveyDashboard
from cosma.gui.status_indicators import StatusBar
from cosma.gui.config_dialog import ConfigDialog, load_config, save_config
from cosma.gui.adapter import GUIAdapter

_CONFIG_FILE = "DeltaT_Xi_GUI.ini"


class MainWindow(QMainWindow):

    def __init__(self, config: dict, parent=None):
        super().__init__(parent)
        self._config = config
        self._collector = None
        self._adapter = None
        self._acq_thread = None

        self.setWindowTitle("COSMA DeltaT-Xi Survey")
        self.setStyleSheet(
            "QMainWindow { background: #1a1a2e; }"
            "QToolBar { background: #22223a; border: none; spacing: 6px; }"
            "QMenuBar { background: #22223a; color: #cccccc; }"
            "QMenuBar::item:selected { background: #33335a; }"
            "QMenu { background: #22223a; color: #cccccc; }"
            "QMenu::item:selected { background: #33335a; }"
        )

        self.dashboard = SurveyDashboard()
        self.setCentralWidget(self.dashboard)
        self.dashboard.track_plotter.set_depth_estimate(
            self._config.get('depth_estimate', 50.0)
        )

        self._status_bar = StatusBar()
        self.statusBar().addPermanentWidget(self._status_bar)

        self._create_actions()
        self._create_menus()
        self._create_toolbar()

        self._init_collector()

        self._status_timer = QTimer(self)
        self._status_timer.setInterval(1000)
        self._status_timer.timeout.connect(self._update_status)
        self._status_timer.start()

    def _create_actions(self):
        self._start_action = QAction("Start", self)
        self._start_action.setShortcut("Ctrl+R")
        self._start_action.triggered.connect(self._start_acquisition)

        self._stop_action = QAction("Stop", self)
        self._stop_action.setShortcut("Ctrl+T")
        self._stop_action.setEnabled(False)
        self._stop_action.triggered.connect(self._stop_acquisition)

        self._config_action = QAction("Config", self)
        self._config_action.setShortcut("Ctrl+,")
        self._config_action.triggered.connect(self._open_config)

        self._exit_action = QAction("Exit", self)
        self._exit_action.setShortcut("Ctrl+Q")
        self._exit_action.triggered.connect(self.close)

    def _create_menus(self):
        file_menu = self.menuBar().addMenu("File")
        file_menu.addAction(self._config_action)
        file_menu.addSeparator()
        file_menu.addAction(self._exit_action)

        acq_menu = self.menuBar().addMenu("Acquisition")
        acq_menu.addAction(self._start_action)
        acq_menu.addAction(self._stop_action)

    def _create_toolbar(self):
        toolbar = QToolBar("Main")
        toolbar.setMovable(False)
        self.addToolBar(toolbar)
        toolbar.addAction(self._start_action)
        toolbar.addAction(self._stop_action)
        toolbar.addSeparator()
        toolbar.addAction(self._config_action)

    def _init_collector(self):
        if not self._config.get('enable_mavlink', True):
            return
        try:
            from pymavlink_data import PymavlinkDataCollector
            conn = self._config.get('mavlink_connection', 'udpin:0.0.0.0:9002')
            self._collector = PymavlinkDataCollector(conn)
            self.dashboard.set_collector(self._collector)
        except Exception as e:
            self.dashboard.log_panel.append_log(f"MAVLink init failed: {e}")

    def _start_acquisition(self):
        if self._acq_thread is not None and self._acq_thread.is_alive():
            return

        try:
            from DeltaT_Xi_StoreData_pymavlink import DeltaTXiStoreData
        except ImportError as e:
            QMessageBox.critical(self, "Import Error", str(e))
            return

        self._adapter = GUIAdapter()
        self.dashboard.set_adapter(self._adapter)

        export_path = self._config.get('export_path', '')
        if export_path:
            os.makedirs(export_path, exist_ok=True)

        engine = DeltaTXiStoreData(
            ip_addr=self._config.get('ip_addr', '192.168.0.2'),
            port=self._config.get('port', 4040),
            range_m=self._config.get('range_m', 100),
            gain_db=self._config.get('gain_db', 10),
            mavlink_connection=self._config.get('mavlink_connection', 'udpin:0.0.0.0:9002'),
            enable_mavlink=self._config.get('enable_mavlink', True),
            pymavlink_collector=self._collector,
        )

        self._acq_thread = threading.Thread(
            target=self._run_acquisition,
            args=(engine,),
            daemon=False,
        )
        self._acq_thread.start()
        self._start_action.setEnabled(False)
        self._stop_action.setEnabled(True)

    def _run_acquisition(self, engine):
        try:
            engine.run_with_gui(self._adapter)
        except Exception as e:
            if self._adapter:
                self._adapter.log_message(f"Acquisition error: {e}")
        finally:
            from PySide6.QtCore import QMetaObject, Qt as QtConst
            QMetaObject.invokeMethod(
                self, "_on_acquisition_stopped", QtConst.QueuedConnection
            )

    @Slot()
    def _on_acquisition_stopped(self):
        self._start_action.setEnabled(True)
        self._stop_action.setEnabled(False)

    def _stop_acquisition(self):
        if self._adapter is not None:
            self._adapter.is_running = False
        self._stop_action.setEnabled(False)

    def _open_config(self):
        dlg = ConfigDialog(self._config, parent=self)
        if dlg.exec():
            self._config = dlg.get_config()
            save_config(_CONFIG_FILE, self._config)
            self.dashboard.track_plotter.set_depth_estimate(
                self._config.get('depth_estimate', 50.0)
            )

    def _update_status(self):
        # MAVLink status
        if self._collector is not None:
            try:
                connected = self._collector.is_connected()
                gps = self._collector.get_gps_data()
                age = time.time() - gps.get('timestamp', 0.0) if gps.get('timestamp', 0.0) > 0 else float('inf')
                self._status_bar.update_mavlink(connected, age)
            except Exception:
                self._status_bar.update_mavlink(False)
        else:
            self._status_bar.update_mavlink(False)

        # Sonar status
        acq_running = self._acq_thread is not None and self._acq_thread.is_alive()
        self._status_bar.update_sonar(acq_running)

        # Ping rate
        self._status_bar.update_ping_rate(self.dashboard.get_ping_rate())

    def closeEvent(self, event):
        if self._acq_thread is not None and self._acq_thread.is_alive():
            reply = QMessageBox.question(
                self, "Confirm Exit",
                "Acquisition is running. Stop and exit?",
                QMessageBox.Yes | QMessageBox.No,
            )
            if reply == QMessageBox.No:
                event.ignore()
                return
            self._stop_acquisition()
            self._acq_thread.join(timeout=5.0)

        save_config(_CONFIG_FILE, self._config)
        if self._collector is not None:
            try:
                self._collector.stop_continuous_collection()
            except Exception:
                pass
        event.accept()

import configparser
from pathlib import Path

from PySide6.QtWidgets import (
    QDialog, QFormLayout, QLineEdit, QSpinBox, QDoubleSpinBox,
    QCheckBox, QDialogButtonBox, QMessageBox, QFileDialog, QPushButton,
    QHBoxLayout, QVBoxLayout,
)

_DEFAULTS = {
    'ip_addr': '192.168.0.2',
    'port': 4040,
    'range_m': 100,
    'gain_db': 10,
    'mavlink_connection': 'udpin:0.0.0.0:9002',
    'enable_mavlink': True,
    'export_path': '',
    'depth_estimate': 50.0,
}

_SECTION = 'Settings'


def load_config(path: Path) -> dict:
    config = dict(_DEFAULTS)
    if not Path(path).exists():
        return config
    cp = configparser.ConfigParser()
    cp.optionxform = str
    cp.read(str(path))
    if not cp.has_section(_SECTION):
        return config
    s = cp[_SECTION]
    config['ip_addr'] = s.get('IPAddress', config['ip_addr'])
    config['port'] = s.getint('Port', config['port'])
    config['range_m'] = s.getint('Range', config['range_m'])
    config['gain_db'] = s.getint('Gain', config['gain_db'])
    config['mavlink_connection'] = s.get('MavlinkConnection', config['mavlink_connection'])
    config['enable_mavlink'] = s.getboolean('EnableMavlink', config['enable_mavlink'])
    config['export_path'] = s.get('ExportPath', config['export_path'])
    config['depth_estimate'] = s.getfloat('DepthEstimate', config['depth_estimate'])
    return config


def save_config(path: Path, config: dict):
    cp = configparser.ConfigParser()
    cp.optionxform = str
    cp[_SECTION] = {
        'IPAddress': str(config.get('ip_addr', _DEFAULTS['ip_addr'])),
        'Port': str(config.get('port', _DEFAULTS['port'])),
        'Range': str(config.get('range_m', _DEFAULTS['range_m'])),
        'Gain': str(config.get('gain_db', _DEFAULTS['gain_db'])),
        'MavlinkConnection': str(config.get('mavlink_connection', _DEFAULTS['mavlink_connection'])),
        'EnableMavlink': str(config.get('enable_mavlink', _DEFAULTS['enable_mavlink'])),
        'ExportPath': str(config.get('export_path', _DEFAULTS['export_path'])),
        'DepthEstimate': str(config.get('depth_estimate', _DEFAULTS['depth_estimate'])),
    }
    with open(str(path), 'w') as f:
        cp.write(f)


def validate_config(config: dict) -> list:
    errors = []
    port = config.get('port', 0)
    if not (1 <= port <= 65535):
        errors.append('Port must be between 1 and 65535')
    rng = config.get('range_m', 0)
    if not (1 <= rng <= 250):
        errors.append('Range must be between 1 and 250 meters')
    gain = config.get('gain_db', 0)
    if not (0 <= gain <= 40):
        errors.append('Gain must be between 0 and 40 dB')
    depth = config.get('depth_estimate', 0)
    if depth <= 0:
        errors.append('Depth estimate must be positive')
    return errors


class ConfigDialog(QDialog):

    def __init__(self, config: dict, parent=None):
        super().__init__(parent)
        self.setWindowTitle("COSMA Configuration")
        self.setMinimumWidth(400)

        layout = QVBoxLayout(self)
        form = QFormLayout()

        self._ip = QLineEdit(config.get('ip_addr', _DEFAULTS['ip_addr']))
        form.addRow("Sonar IP:", self._ip)

        self._port = QSpinBox()
        self._port.setRange(1, 65535)
        self._port.setValue(config.get('port', _DEFAULTS['port']))
        form.addRow("Sonar Port:", self._port)

        self._range = QSpinBox()
        self._range.setRange(1, 250)
        self._range.setValue(config.get('range_m', _DEFAULTS['range_m']))
        self._range.setSuffix(" m")
        form.addRow("Range:", self._range)

        self._gain = QSpinBox()
        self._gain.setRange(0, 40)
        self._gain.setValue(config.get('gain_db', _DEFAULTS['gain_db']))
        self._gain.setSuffix(" dB")
        form.addRow("Gain:", self._gain)

        self._depth = QDoubleSpinBox()
        self._depth.setRange(0.1, 500.0)
        self._depth.setDecimals(1)
        self._depth.setValue(config.get('depth_estimate', _DEFAULTS['depth_estimate']))
        self._depth.setSuffix(" m")
        form.addRow("Depth Estimate:", self._depth)

        self._mavlink = QLineEdit(config.get('mavlink_connection', _DEFAULTS['mavlink_connection']))
        form.addRow("MAVLink:", self._mavlink)

        self._enable_mavlink = QCheckBox("Enable GPS/IMU")
        self._enable_mavlink.setChecked(config.get('enable_mavlink', _DEFAULTS['enable_mavlink']))
        form.addRow("", self._enable_mavlink)

        export_row = QHBoxLayout()
        self._export = QLineEdit(config.get('export_path', _DEFAULTS['export_path']))
        browse_btn = QPushButton("Browse...")
        browse_btn.clicked.connect(self._browse_export)
        export_row.addWidget(self._export)
        export_row.addWidget(browse_btn)
        form.addRow("Export Path:", export_row)

        layout.addLayout(form)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self._on_accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _browse_export(self):
        path = QFileDialog.getExistingDirectory(self, "Select Export Directory")
        if path:
            self._export.setText(path)

    def _on_accept(self):
        errors = validate_config(self.get_config())
        if errors:
            QMessageBox.warning(self, "Invalid Configuration", "\n".join(errors))
            return
        self.accept()

    def get_config(self) -> dict:
        return {
            'ip_addr': self._ip.text(),
            'port': self._port.value(),
            'range_m': self._range.value(),
            'gain_db': self._gain.value(),
            'mavlink_connection': self._mavlink.text(),
            'enable_mavlink': self._enable_mavlink.isChecked(),
            'export_path': self._export.text(),
            'depth_estimate': self._depth.value(),
        }

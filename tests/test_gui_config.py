import pytest
from pathlib import Path


def test_save_load_config_roundtrip(tmp_path):
    from cosma.gui.config_dialog import save_config, load_config
    config = {
        'ip_addr': '192.168.0.2', 'port': 4040,
        'range_m': 100, 'gain_db': 10,
        'mavlink_connection': 'udpin:0.0.0.0:9002',
        'enable_mavlink': True,
        'export_path': str(tmp_path / 'data'),
        'depth_estimate': 75.0,
    }
    ini = tmp_path / 'test.ini'
    save_config(ini, config)
    loaded = load_config(ini)
    assert loaded['ip_addr'] == '192.168.0.2'
    assert loaded['port'] == 4040
    assert loaded['depth_estimate'] == 75.0
    assert loaded['enable_mavlink'] is True


def test_load_config_missing_file(tmp_path):
    from cosma.gui.config_dialog import load_config
    config = load_config(tmp_path / 'nonexistent.ini')
    assert config['ip_addr'] == '192.168.0.2'
    assert config['depth_estimate'] == 50.0


def test_validate_config_bad_port():
    from cosma.gui.config_dialog import validate_config
    errors = validate_config({'port': -1, 'range_m': 100, 'gain_db': 10, 'depth_estimate': 50.0})
    assert any('port' in e.lower() for e in errors)


def test_validate_config_bad_range():
    from cosma.gui.config_dialog import validate_config
    errors = validate_config({'port': 4040, 'range_m': 0, 'gain_db': 10, 'depth_estimate': 50.0})
    assert any('range' in e.lower() for e in errors)

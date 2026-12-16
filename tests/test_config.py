"""Tests for persistent configuration and pinned time ranges (req #5).

SEARCH: tests-config
"""

import os
import tempfile

from nativesms.config import AppConfig, PinnedRange


def test_save_load_roundtrip():
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, "config.json")
        cfg = AppConfig()
        cfg.min_charge = 8
        cfg.snr_sigma = 4.5
        cfg.cov_threshold = 0.55
        cfg.add_pin(3.0, 7.5, label="protein A")
        cfg.default_time_range = (1.0, 2.0)
        cfg.save(path)

        cfg2 = AppConfig.load(path)
        assert cfg2.min_charge == 8
        assert cfg2.snr_sigma == 4.5
        assert abs(cfg2.cov_threshold - 0.55) < 1e-9
        assert len(cfg2.pinned_ranges) == 1
        assert cfg2.pinned_ranges[0].as_tuple() == (3.0, 7.5)
        assert cfg2.default_time_range == (1.0, 2.0)


def test_active_time_range_prefers_first_pin():
    cfg = AppConfig()
    cfg.default_time_range = (1.0, 2.0)
    assert cfg.active_time_range() == (1.0, 2.0)
    cfg.add_pin(5.0, 9.0)
    cfg.add_pin(11.0, 13.0)
    assert cfg.active_time_range() == (5.0, 9.0), "first pin is the default window"


def test_clear_pins_falls_back_to_default():
    cfg = AppConfig(default_time_range=(1.0, 2.0))
    cfg.add_pin(5.0, 9.0)
    cfg.clear_pins()
    assert cfg.active_time_range() == (1.0, 2.0)


def test_corrupt_config_falls_back_to_defaults():
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, "bad.json")
        with open(path, "w") as fh:
            fh.write("{not json!!")
        cfg = AppConfig.load(path)
        assert cfg.min_charge == AppConfig().min_charge


def test_add_pin_normalises_order():
    cfg = AppConfig()
    cfg.add_pin(9.0, 3.0)
    assert cfg.pinned_ranges[0].as_tuple() == (3.0, 9.0)

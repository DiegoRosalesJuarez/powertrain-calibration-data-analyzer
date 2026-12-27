"""Verify duration-based and context-aware diagnostic screening."""

from pathlib import Path
import unittest

import numpy as np
import pandas as pd

from src.analysis import detect_anomalies, group_events
from src.config import AnalysisConfig
from src.data_io import load_csv, validate_data


def measurements(time=None):
    """Independent nominal, steady-load measurements for unit testing."""
    if time is None:
        time = np.arange(41) / 10
    return pd.DataFrame({
        "time_s": time,
        "engine_rpm": 2400.0,
        "engine_torque_nm": 200.0,
        "vehicle_speed_kph": 80.0,
        "throttle_pct": 50.0,
        "coolant_temp_c": 95.0,
        "fuel_rate_lph": 20.0,
        "torque_request_nm": 200.0,
    })


class TestAnomalies(unittest.TestCase):
    def test_nominal_measurements(self):
        events, statuses = detect_anomalies(measurements())
        self.assertTrue(events.empty)
        self.assertTrue(statuses.status.eq("evaluated").all())

    def test_short_thermal_spike(self):
        clean = measurements()
        clean.loc[10:15, "coolant_temp_c"] = 115.0
        events, _ = detect_anomalies(clean)
        self.assertTrue(events.empty)

    def test_exact_duration_and_threshold(self):
        clean = measurements()
        clean.loc[:30, "coolant_temp_c"] = 111.0
        clean.loc[31:, "coolant_temp_c"] = 110.0
        events, _ = detect_anomalies(clean)
        self.assertEqual(len(events), 1)
        event = events.iloc[0]
        self.assertEqual(event.sample_count, 31)
        self.assertAlmostEqual(event.duration_s, 3.0)
        self.assertAlmostEqual(event.end_s, 3.0)

    def test_missing_coolant_splits_event(self):
        clean = measurements()
        clean["coolant_temp_c"] = 115.0
        clean.loc[20, "coolant_temp_c"] = np.nan
        events, _ = detect_anomalies(clean)
        self.assertTrue(events.empty)

    def test_large_gap_splits_event(self):
        clean = measurements(time=[0.0, 0.1, 0.2, 10.0, 10.1, 10.2])
        clean["coolant_temp_c"] = 115.0
        config = AnalysisConfig(coolant_min_duration_s=0.3)
        events, _ = detect_anomalies(clean, config)
        self.assertTrue(events.empty)

    def test_duration_uses_observed_timestamps(self):
        time = pd.Series([0.0, 0.1, 0.24, 0.35, 0.5])
        condition = pd.Series([True] * 5)
        values = pd.Series([111., 112., 114., 112., 111.])
        events = group_events(time, condition, values, 0.5, 0.2)
        self.assertEqual(len(events), 1)
        self.assertAlmostEqual(events[0]["duration_s"], 0.5)
        self.assertAlmostEqual(events[0]["peak_time_s"], 0.24)
        self.assertEqual(events[0]["peak_value"], 114.0)

    def test_torque_deficit_under_stable_load(self):
        clean = measurements()
        clean["engine_torque_nm"] = 130.0
        events, statuses = detect_anomalies(clean)
        self.assertEqual(len(events), 1)
        event = events.iloc[0]
        self.assertEqual(event.rule, "torque_tracking_deficit")
        self.assertAlmostEqual(event.peak_value, 35.0)
        # The first sample lacks a preceding request for the stability check.
        self.assertAlmostEqual(event.start_s, 0.1)
        self.assertAlmostEqual(event.duration_s, 3.9)
        self.assertEqual(statuses.loc[1, "eligible_samples"], 40)

    def test_low_or_negative_torque_request(self):
        for request in (0.0, 50.0, -30.0):
            with self.subTest(request=request):
                clean = measurements()
                clean["torque_request_nm"] = request
                clean["engine_torque_nm"] = -40.
                events, statuses = detect_anomalies(clean)
                self.assertTrue(events.empty)
                self.assertEqual(statuses.loc[1, "status"], "not_evaluated")

    def test_low_throttle(self):
        clean = measurements()
        clean["throttle_pct"] = 20.0
        clean["engine_torque_nm"] = 100.0
        events, statuses = detect_anomalies(clean)
        self.assertTrue(events.empty)
        self.assertEqual(statuses.loc[1, "eligible_samples"], 0)

    def test_short_torque_response_transient(self):
        clean = measurements()
        clean.loc[:4, "torque_request_nm"] = 100.0
        clean.loc[:7, "engine_torque_nm"] = 100.0
        events, _ = detect_anomalies(clean)
        self.assertTrue(events.empty)

    def test_unstable_torque_request(self):
        clean = measurements()
        clean["torque_request_nm"] = 100 + 60 * clean["time_s"]
        clean["engine_torque_nm"] = clean["torque_request_nm"] * 0.6
        events, statuses = detect_anomalies(clean)
        self.assertTrue(events.empty)
        self.assertEqual(statuses.loc[1, "eligible_samples"], 0)

    def test_missing_actual_torque_splits_event(self):
        clean = measurements(time=np.arange(20) / 10)
        clean["engine_torque_nm"] = 130.0
        clean.loc[10, "engine_torque_nm"] = np.nan
        events, _ = detect_anomalies(clean)
        self.assertTrue(events.empty)

    def test_missing_optional_input_is_explicit(self):
        clean = measurements().drop(columns="torque_request_nm")
        clean["coolant_temp_c"] = 115.0
        events, statuses = detect_anomalies(clean)
        self.assertEqual(len(events), 1)
        self.assertEqual(events.iloc[0].rule, "elevated_coolant_temperature")
        self.assertEqual(statuses.loc[1, "status"], "not_evaluated")
        self.assertIn("missing", statuses.loc[1, "reason"])

    def test_all_missing_coolant(self):
        clean = measurements()
        clean["coolant_temp_c"] = np.nan
        events, statuses = detect_anomalies(clean)
        self.assertTrue(events.empty)
        self.assertEqual(statuses.loc[0, "status"], "not_evaluated")
        self.assertEqual(statuses.loc[0, "eligible_samples"], 0)

    def test_custom_thresholds_and_input_preservation(self):
        clean = measurements()
        clean["engine_torque_nm"] = 130.0
        clean["coolant_temp_c"] = 115.0
        original = clean.copy(deep=True)
        config = AnalysisConfig(
            torque_deficit_limit_pct=40.0, coolant_limit_c=120.0
        )
        events, statuses = detect_anomalies(clean, config)
        self.assertTrue(events.empty)
        self.assertTrue(statuses.status.eq("evaluated").all())
        pd.testing.assert_frame_equal(clean, original)

    def test_invalid_configuration(self):
        for settings in (
            {"torque_min_request_nm": 0},
            {"coolant_min_duration_s": -1},
            {"torque_min_throttle_pct": 101},
            {"max_gap_factor": 0.5},
            {"coolant_limit_c": float("nan")},
        ):
            with self.subTest(settings=settings):
                with self.assertRaises(ValueError):
                    AnalysisConfig(**settings)

    def test_synthetic_dataset(self):
        path = Path(__file__).resolve().parents[1] / "data" / "synthetic_powertrain.csv"
        clean, issues = validate_data(load_csv(path))
        events, statuses = detect_anomalies(clean)
        self.assertEqual(len(issues), 2)
        self.assertEqual(len(events), 2)
        self.assertTrue(statuses.event_count.eq(1).all())
        torque, coolant = events.iloc[0], events.iloc[1]
        self.assertEqual(torque.rule, "torque_tracking_deficit")
        self.assertAlmostEqual(torque.start_s, 181.9)
        self.assertAlmostEqual(torque.end_s, 190.1)
        self.assertGreater(torque.peak_value, 35.)
        self.assertEqual(coolant.rule, "elevated_coolant_temperature")
        self.assertAlmostEqual(coolant.start_s, 211.7)
        self.assertAlmostEqual(coolant.end_s, 241.2)
        self.assertAlmostEqual(coolant.peak_value, 114.76)


if __name__ == "__main__":
    unittest.main()

"""Independent hand-calculated and integration checks for descriptive analysis."""

import math
from pathlib import Path
import unittest

import pandas as pd

from src.analysis import calculate_statistics, summarize_dataset
from src.data_io import load_csv, validate_data


class TestStatistics(unittest.TestCase):
    def test_known_values_and_nan(self):
        clean = pd.DataFrame({
            "time_s": [0., 0.1, 0.2, 0.3],
            "engine_torque_nm": [10., 20., 30., float("nan")],
        })
        original = clean.copy(deep=True)
        result = calculate_statistics(clean).set_index("signal")
        row = result.loc["engine_torque_nm"]
        self.assertEqual(len(result), 1)
        self.assertEqual(row.valid_samples, 3)
        self.assertEqual(row.unavailable_samples, 1)
        self.assertAlmostEqual(row.availability_pct, 75.)
        self.assertEqual(row.minimum, 10.)
        self.assertEqual(row.maximum, 30.)
        self.assertEqual(row["mean"], 20.)
        self.assertAlmostEqual(row["std"], math.sqrt(200 / 3))
        pd.testing.assert_frame_equal(clean, original)

    def test_all_unavailable_signal(self):
        clean = pd.DataFrame({
            "time_s": [0., 1.],
            "fuel_rate_lph": [float("nan"), float("nan")],
        })
        row = calculate_statistics(clean).iloc[0]
        self.assertEqual(row.valid_samples, 0)
        self.assertEqual(row.unavailable_samples, 2)
        self.assertEqual(row.availability_pct, 0.)
        for field in ("minimum", "maximum", "mean", "std"):
            self.assertTrue(pd.isna(row[field]))

    def test_single_valid_sample(self):
        clean = pd.DataFrame({
            "time_s": [0., 1.],
            "engine_rpm": [float("nan"), 800.],
        })
        row = calculate_statistics(clean).iloc[0]
        self.assertEqual(row.valid_samples, 1)
        self.assertEqual(row["mean"], 800.)
        self.assertEqual(row["std"], 0.)

    def test_regular_time_base(self):
        clean = pd.DataFrame({
            "time_s": [2., 2.1, 2.2, 2.3],
            "engine_rpm": [800., 810., 820., 830.],
        })
        info = summarize_dataset(clean)
        self.assertEqual(info["sample_count"], 4)
        self.assertEqual(info["signal_count"], 1)
        self.assertEqual(info["start_time_s"], 2.)
        self.assertEqual(info["end_time_s"], 2.3)
        self.assertAlmostEqual(info["elapsed_time_s"], 0.3)
        self.assertAlmostEqual(info["median_interval_s"], 0.1)
        self.assertAlmostEqual(info["estimated_sampling_hz"], 10.)

    def test_irregular_time_base(self):
        clean = pd.DataFrame({
            "time_s": [0., 0.1, 0.2, 0.7],
            "engine_rpm": [800., 810., 820., 830.],
        })
        info = summarize_dataset(clean)
        self.assertAlmostEqual(info["elapsed_time_s"], 0.7)
        self.assertAlmostEqual(info["estimated_sampling_hz"], 10.)
        self.assertAlmostEqual(info["max_interval_s"], 0.5)
        self.assertAlmostEqual(info["min_interval_s"], 0.1)

    def test_synthetic_dataset(self):
        path = Path(__file__).resolve().parents[1] / "data" / "synthetic_powertrain.csv"
        clean, issues = validate_data(load_csv(path))
        info = summarize_dataset(clean)
        stats = calculate_statistics(clean).set_index("signal")
        self.assertEqual(info["sample_count"], 3000)
        self.assertEqual(info["signal_count"], 7)
        self.assertAlmostEqual(info["elapsed_time_s"], 299.9)
        self.assertAlmostEqual(info["estimated_sampling_hz"], 10.)
        self.assertNotIn("time_s", stats.index)
        self.assertIn("torque_request_nm", stats.index)
        self.assertEqual(stats.loc["fuel_rate_lph", "valid_samples"], 2999)
        self.assertEqual(stats.loc["throttle_pct", "unavailable_samples"], 1)
        self.assertLessEqual(stats.loc["throttle_pct", "maximum"], 100.)
        self.assertAlmostEqual(stats.loc["coolant_temp_c", "maximum"], 114.76)
        self.assertEqual(stats.unavailable_samples.sum(), len(issues))


if __name__ == "__main__":
    unittest.main()

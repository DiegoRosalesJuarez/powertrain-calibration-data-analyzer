"""Verify data import and validation decisions using the standard library."""

from io import StringIO
from pathlib import Path
import unittest

import pandas as pd

from src.data_io import load_csv, validate_data


def fixture():
    return pd.DataFrame({
        "time_s": [0.0, 0.1, 0.2],
        "engine_rpm": [800, 1200, 1500],
        "engine_torque_nm": [-20, 50, 80],
        "vehicle_speed_kph": [10, 15, 20],
        "throttle_pct": [3, 20, 30],
        "coolant_temp_c": [90, 110, 115],
        "fuel_rate_lph": [0.2, 2.1, 3.0],
    })


class TestDataIO(unittest.TestCase):
    def test_synthetic_dataset(self):
        file_path = Path(__file__).resolve().parents[1] / "data" / "synthetic_powertrain.csv"
        clean, issues = validate_data(load_csv(file_path))
        self.assertEqual(len(clean), 3000)
        self.assertEqual(len(issues), 2)
        self.assertEqual(set(issues.signal), {"throttle_pct", "fuel_rate_lph"})
        self.assertEqual(set(issues.issue), {"out_of_range", "missing_value"})
        self.assertEqual(set(issues.time_s), {278.2, 283.7})
        self.assertAlmostEqual(clean.coolant_temp_c.max(), 114.76, places=2)

    def test_valid_signals_and_optional_column(self):
        clean, issues = validate_data(fixture())
        self.assertTrue(issues.empty)
        self.assertEqual(clean.engine_torque_nm.iloc[0], -20.0)
        self.assertEqual(clean.coolant_temp_c.iloc[-1], 115.0)
        self.assertNotIn("torque_request_nm", clean.columns)

    def test_bad_signal_values_are_masked(self):
        raw = fixture().astype("string")
        raw.loc[0, "throttle_pct"] = "118"
        raw.loc[1, "engine_rpm"] = "sensor_error"
        raw.loc[1, "fuel_rate_lph"] = ""
        raw.loc[2, "vehicle_speed_kph"] = "inf"
        clean, issues = validate_data(raw)
        self.assertEqual(len(issues), 4)
        self.assertEqual(set(issues.issue), {
            "out_of_range", "invalid_numeric", "missing_value"
        })
        self.assertTrue(pd.isna(clean.throttle_pct.iloc[0]))
        self.assertTrue(pd.isna(clean.engine_rpm.iloc[1]))
        self.assertTrue(pd.isna(clean.fuel_rate_lph.iloc[1]))
        self.assertTrue(pd.isna(clean.vehicle_speed_kph.iloc[2]))
        self.assertEqual(len(clean), len(raw))
        self.assertEqual(clean.engine_torque_nm.iloc[1], 50.0)
        self.assertEqual(raw.throttle_pct.iloc[0], "118")

    def test_missing_required_column(self):
        with self.assertRaisesRegex(ValueError, "Missing required columns"):
            validate_data(fixture().drop(columns="engine_rpm"))

    def test_duplicate_csv_header(self):
        raw = fixture().to_csv(index=False).replace("fuel_rate_lph", "engine_rpm")
        with self.assertRaisesRegex(ValueError, "Column names must be unique"):
            validate_data(load_csv(StringIO(raw)))

    def test_duplicate_timestamp(self):
        raw = fixture()
        raw["time_s"] = [0.0, 0.1, 0.1]
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            validate_data(raw)

    def test_unordered_timestamp(self):
        raw = fixture()
        raw["time_s"] = [0.0, 0.2, 0.1]
        with self.assertRaisesRegex(ValueError, "strictly increasing"):
            validate_data(raw)

    def test_bad_timestamp(self):
        for bad_value in ("bad", "", "-1", "inf"):
            with self.subTest(bad_value=bad_value):
                raw = fixture().astype("string")
                raw.loc[1, "time_s"] = bad_value
                with self.assertRaisesRegex(ValueError, "Timestamps must"):
                    validate_data(raw)

    def test_too_few_samples(self):
        with self.assertRaisesRegex(ValueError, "At least two"):
            validate_data(fixture().iloc[:1])

    def test_file_like_csv(self):
        raw = load_csv(StringIO(fixture().to_csv(index=False)))
        clean, issues = validate_data(raw)
        self.assertEqual(len(clean), 3)
        self.assertTrue(issues.empty)

    def test_empty_csv(self):
        with self.assertRaisesRegex(ValueError, "Could not read CSV"):
            load_csv(StringIO(""))


if __name__ == "__main__":
    unittest.main()

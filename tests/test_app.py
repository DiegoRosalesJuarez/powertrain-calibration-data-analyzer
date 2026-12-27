"""Integration tests for the actual Streamlit user interface."""

from pathlib import Path
import unittest

import pandas as pd
from streamlit.testing.v1 import AppTest


PROJECT = Path(__file__).resolve().parents[1]
DATASET = PROJECT / "data" / "synthetic_powertrain.csv"


def metrics(app):
    return {metric.label: metric.value for metric in app.metric}


class TestStreamlitApp(unittest.TestCase):
    def setUp(self):
        self.app = AppTest.from_file(str(PROJECT / "app.py"), default_timeout=30).run()
        self.assert_no_exception()

    def assert_no_exception(self):
        self.assertFalse(self.app.exception, [e.message for e in self.app.exception])

    def select_view(self, view):
        self.app.radio(key="analysis_view").set_value(view).run()
        self.assert_no_exception()

    def start_upload(self):
        self.app.radio(key="source").set_value("Upload CSV").run()
        self.assert_no_exception()
        self.assertTrue(any("Upload" in info.value for info in self.app.info))

    def upload(self, name, content):
        self.app.file_uploader(key="measurement_csv").set_value(
            (name, content, "text/csv")
        ).run()
        self.assert_no_exception()

    def test_demo_initial_view(self):
        self.assertEqual(metrics(self.app)["Samples"], "3,000")
        self.assertEqual(metrics(self.app)["Elapsed time"], "299.9 s")
        self.assertEqual(metrics(self.app)["Operating events"], "2")
        self.assertEqual(metrics(self.app)["Data-quality issues"], "2")
        self.assertEqual(self.app.radio(key="analysis_view").value, "Overview")

    def test_events_view_and_configuration_recompute(self):
        self.select_view("Events")
        self.assertEqual(len(self.app.dataframe[0].value), 2)
        self.assertEqual(metrics(self.app)["Peak value"], "36.35 %")
        self.app.selectbox(key="event_selection").set_value(1).run()
        self.assert_no_exception()
        self.assertEqual(metrics(self.app)["Peak value"], "114.76 °C")

        # The formerly selected event may disappear; the app must remain usable.
        self.app.number_input(key="coolant_limit").set_value(120.0).run()
        self.assert_no_exception()
        self.assertEqual(metrics(self.app)["Operating events"], "1")
        self.assertEqual(metrics(self.app)["Peak value"], "36.35 %")
        self.app.number_input(key="deficit_limit").set_value(40.0).run()
        self.assert_no_exception()
        self.assertEqual(metrics(self.app)["Operating events"], "0")
        self.assertTrue(any("does not establish" in info.value for info in self.app.info))

    def test_statistics_view(self):
        self.select_view("Statistics")
        table = self.app.dataframe[0].value
        self.assertEqual(len(table), 7)
        throttle = table[table["Signal (unit)"].str.contains("Throttle")].iloc[0]
        self.assertEqual(throttle["Unavailable"], 1)
        self.assertEqual(throttle["Max"], 69.80)
        self.assertTrue(self.app.get("download_button"))

    def test_data_quality_view(self):
        self.select_view("Data quality")
        issues = self.app.dataframe[0].value
        self.assertEqual(len(issues), 2)
        self.assertEqual(set(issues["signal"]), {"fuel_rate_lph", "throttle_pct"})

    def test_signal_comparison_selection(self):
        self.select_view("Signal plots")
        self.app.radio(key="plot_type").set_value("Custom comparison").run()
        self.assert_no_exception()
        signals = self.app.multiselect(key="comparison_signals")
        signals.set_value([]).run()
        self.assert_no_exception()
        self.assertTrue(any("Select at least one" in info.value for info in self.app.info))
        self.app.multiselect(key="comparison_signals").set_value(
            ["engine_rpm", "fuel_rate_lph"]
        ).run()
        self.assert_no_exception()

    def test_report_view(self):
        self.select_view("Report")
        self.assertTrue(any("Download HTML report" in e.proto.label
                            for e in self.app.get("download_button")))

    def test_valid_csv_upload(self):
        self.start_upload()
        self.upload("my_measurements.csv", DATASET.read_bytes())
        self.assertEqual(metrics(self.app)["Samples"], "3,000")
        self.assertEqual(metrics(self.app)["Operating events"], "2")

    def test_invalid_csv_upload(self):
        self.start_upload()
        self.upload("invalid.csv", b"time_s,engine_rpm\n0,800\n0.1,810\n")
        self.assertTrue(any("Missing required columns" in e.value for e in self.app.error))
        self.assertNotIn("Operating events", metrics(self.app))

    def test_uploaded_missing_optional_signal(self):
        self.start_upload()
        data = pd.read_csv(DATASET).drop(columns="torque_request_nm")
        self.upload("without_request.csv", data.to_csv(index=False).encode())
        self.assertEqual(metrics(self.app)["Operating events"], "1")
        self.select_view("Events")
        coverage = self.app.dataframe[1].value
        torque = coverage.loc[coverage["Rule"].eq("Torque tracking deficit")].iloc[0]
        self.assertEqual(torque["Status"], "Not evaluated")
        self.assertEqual(torque["Eligible samples"], 0)


if __name__ == "__main__":
    unittest.main()

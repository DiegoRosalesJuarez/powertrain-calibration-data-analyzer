"""Verify engineering figures represent the same data and criteria as the detector."""

from io import BytesIO
from pathlib import Path
import unittest

import numpy as np
import pandas as pd

from src.analysis import calculate_torque_metrics, detect_anomalies
from src.config import AnalysisConfig
from src.data_io import load_csv, validate_data
from src.visualization import (
    _trace_with_gaps,
    create_standard_figures,
    plot_coolant_temperature,
    plot_fuel_rate,
    plot_signal_comparison,
    plot_torque_tracking,
)


class TestVisualization(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source = Path(__file__).resolve().parents[1] / "data" / "synthetic_powertrain.csv"
        cls.clean, cls.issues = validate_data(load_csv(source))
        cls.config = AnalysisConfig()
        cls.events, _ = detect_anomalies(cls.clean, cls.config)

    def test_gaps_do_not_drop_real_measurements(self):
        t, y = _trace_with_gaps([0., 0.1, 1., 1.1], [10., 11., 12., 13.], 0.25)
        np.testing.assert_allclose(t, [0., 0.1, np.nan, 1., 1.1], equal_nan=True)
        np.testing.assert_allclose(y, [10., 11., np.nan, 12., 13.], equal_nan=True)

    def test_torque_uses_same_eligibility_as_detector(self):
        fig = plot_torque_tracking(self.clean, self.events, self.config)
        expected = calculate_torque_metrics(self.clean, self.config)
        plotted = next(line for line in fig.axes[1].lines
                       if line.get_label() == "Deficit (eligible samples only)")
        np.testing.assert_allclose(
            plotted.get_ydata(),
            expected["deficit_pct"].where(expected["eligible"]),
            equal_nan=True,
        )
        self.assertEqual(np.isfinite(plotted.get_ydata()).sum(), 1083)
        fig.clear()

    def test_thermal_threshold_and_event_peak(self):
        fig = plot_coolant_temperature(self.clean, self.events, self.config)
        ax = fig.axes[0]
        threshold = next(line for line in ax.lines
                         if line.get_label().startswith("Screening threshold"))
        self.assertEqual(list(threshold.get_ydata()), [110., 110.])
        self.assertIn("Detected thermal event", ax.get_legend_handles_labels()[1])
        peak = self.events.loc[self.events.rule.eq("elevated_coolant_temperature")].iloc[0]
        offsets = ax.collections[-1].get_offsets()
        np.testing.assert_allclose(offsets[0], [peak.peak_time_s, peak.peak_value])
        fig.clear()

    def test_unavailable_fuel_sample_is_not_zero(self):
        fig = plot_fuel_rate(self.clean, self.events, self.config)
        ax = fig.axes[0]
        line = ax.lines[0]
        missing_idx = self.clean.index[self.clean.time_s.eq(283.7)][0]
        self.assertTrue(np.isnan(line.get_ydata()[missing_idx]))
        markers = ax.collections[0].get_offsets()
        self.assertAlmostEqual(markers[0, 0], 283.7)
        fig.clear()

    def test_optional_requested_torque_missing(self):
        clean = self.clean.drop(columns="torque_request_nm")
        events, _ = detect_anomalies(clean, self.config)
        fig = plot_torque_tracking(clean, events, self.config)
        self.assertTrue(any("not evaluated" in text.get_text() for text in fig.axes[1].texts))
        self.assertEqual(fig.axes[0].lines[0].get_label(), "Actual torque")
        fig.clear()

    def test_no_eligible_torque_samples(self):
        clean = self.clean.copy()
        clean["throttle_pct"] = 0.0
        events, _ = detect_anomalies(clean, self.config)
        fig = plot_torque_tracking(clean, events, self.config)
        self.assertTrue(any("No eligible samples" in text.get_text()
                            for text in fig.axes[1].texts))
        fig.clear()

    def test_custom_threshold_is_reflected_in_figure(self):
        config = AnalysisConfig(coolant_limit_c=120)
        events, _ = detect_anomalies(self.clean, config)
        fig = plot_coolant_temperature(self.clean, events, config)
        threshold = next(line for line in fig.axes[0].lines
                         if line.get_label().startswith("Screening threshold"))
        self.assertEqual(list(threshold.get_ydata()), [120., 120.])
        self.assertNotIn("Detected thermal event", fig.axes[0].get_legend_handles_labels()[1])
        fig.clear()

    def test_zoom_and_independent_signal_axes(self):
        fig = plot_torque_tracking(self.clean, self.events, self.config, time_window=(175, 195))
        np.testing.assert_allclose(fig.axes[0].get_xlim(), [175, 195])
        np.testing.assert_allclose(fig.axes[1].get_xlim(), [175, 195])
        fig.clear()

        fig = plot_signal_comparison(self.clean, ["engine_rpm", "vehicle_speed_kph"],
                                     self.events, self.config)
        self.assertEqual(len(fig.axes), 2)
        self.assertIn("rpm", fig.axes[0].get_ylabel())
        self.assertIn("km/h", fig.axes[1].get_ylabel())
        fig.clear()

    def test_standard_figures_export_without_changing_input(self):
        original = self.clean.copy(deep=True)
        figures = create_standard_figures(self.clean, self.events, self.config)
        self.assertEqual(set(figures), {"overview", "torque_tracking", "coolant_temperature", "fuel_rate"})
        for fig in figures.values():
            buffer = BytesIO()
            fig.savefig(buffer, format="png", dpi=85)
            self.assertTrue(buffer.getvalue().startswith(b"\x89PNG\r\n\x1a\n"))
            fig.clear()
        pd.testing.assert_frame_equal(self.clean, original)


if __name__ == "__main__":
    unittest.main()

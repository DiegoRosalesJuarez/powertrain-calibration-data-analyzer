"""Verify the portable engineering report and evidence-based conclusions."""

from base64 import b64decode
from hashlib import sha256
from html.parser import HTMLParser
from io import BytesIO
from pathlib import Path
import unittest
from unittest.mock import patch

import pandas as pd

from src.analysis import detect_anomalies
from src.config import AnalysisConfig
from src.data_io import load_csv, validate_data
from src.report import QUALITY_DETAIL_LIMIT, build_conclusions, generate_report


class ReportParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.images = []
        self.links = []
        self.tags = []

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        self.tags.append(tag)
        if tag == "img":
            self.images.append(attributes)
        elif tag == "a":
            self.links.append(attributes.get("href", ""))


class TestEngineeringReport(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source = Path(__file__).resolve().parents[1] / "data" / "synthetic_powertrain.csv"
        cls.content = source.read_bytes()
        cls.clean, cls.issues = validate_data(load_csv(BytesIO(cls.content)))
        cls.config = AnalysisConfig()
        cls.events, cls.rules = detect_anomalies(cls.clean, cls.config)
        cls.report = generate_report(
            source.name, cls.clean, cls.issues, cls.config, cls.events, cls.rules,
            source_kind="Synthetic demo", source_sha256=sha256(cls.content).hexdigest(),
        )

    def test_report_contains_dataset_findings_and_sections(self):
        for expected in (
            "synthetic_powertrain.csv", "3,000", "299.9 s", "10.00 Hz",
            "36.35 %", "114.76 °C", "181.90", "190.10", "211.70", "241.20",
            "29.50 s", "Diagnostic configuration", "Descriptive signal statistics",
            "Data-quality assessment", "Rule evaluation coverage", "Scope and limitations",
            sha256(self.content).hexdigest(),
        ):
            self.assertIn(expected, self.report)

    def test_report_has_embedded_pngs_and_no_external_dependencies(self):
        parser = ReportParser()
        parser.feed(self.report)
        # Four standard figures and one detected torque event detail.
        self.assertEqual(len(parser.images), 5)
        for img in parser.images:
            self.assertTrue(img["alt"])
            self.assertTrue(img["src"].startswith("data:image/png;base64,"))
            png = b64decode(img["src"].split(",", 1)[1], validate=True)
            self.assertTrue(png.startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertTrue(all(link.startswith("#") for link in parser.links))
        self.assertNotIn("script", parser.tags)
        self.assertNotIn("link", parser.tags)

    def test_changed_thresholds_and_zero_events(self):
        config = AnalysisConfig(torque_deficit_limit_pct=40., coolant_limit_c=120.)
        events, rules = detect_anomalies(self.clean, config)
        self.assertTrue(events.empty)
        # Plot rendering is independently verified in test_report_has_embedded_pngs.
        with patch("src.report._engineering_figures", return_value=""):
            report = generate_report("changed.csv", self.clean, self.issues, config, events, rules)
        self.assertIn("No operating events were detected by the evaluated screening rules", report)
        self.assertIn("This does not establish the absence of faults", report)
        self.assertIn("40.00", report)
        self.assertIn("120.00", report)
        self.assertNotIn("36.35 %", report)

    def test_missing_requested_torque_status(self):
        clean = self.clean.drop(columns="torque_request_nm")
        events, rules = detect_anomalies(clean, self.config)
        conclusions = " ".join(build_conclusions(events, rules, self.issues))
        self.assertIn("Torque tracking deficit: not evaluated", conclusions)
        self.assertIn("Optional torque_request_nm signal is missing", conclusions)
        self.assertIn("114.76 °C", conclusions)

    def test_no_rules_evaluated(self):
        clean = self.clean.drop(columns="torque_request_nm").copy()
        clean["coolant_temp_c"] = float("nan")
        events, rules = detect_anomalies(clean, self.config)
        conclusions = " ".join(build_conclusions(events, rules, self.issues))
        self.assertIn("No diagnostic rule could be evaluated", conclusions)
        self.assertIn("No conclusion about operating anomalies can be drawn", conclusions)

    def test_untrusted_filename_and_raw_values_are_escaped(self):
        issues = self.issues.copy()
        issues.loc[0, "raw_value"] = "<script>alert('bad')</script>"
        with patch("src.report._engineering_figures", return_value=""):
            report = generate_report("<img src=x>.csv", self.clean, issues,
                                     self.config, self.events, self.rules)
        self.assertIn("&lt;img src=x&gt;.csv", report)
        self.assertIn("&lt;script&gt;", report)
        self.assertNotIn("<script>", report)
        self.assertNotIn("<img src=x>", report)

    def test_large_issue_table_is_explicitly_truncated(self):
        issues = pd.concat([self.issues.iloc[[0]]] * (QUALITY_DETAIL_LIMIT + 1), ignore_index=True)
        with patch("src.report._engineering_figures", return_value=""):
            report = generate_report("large.csv", self.clean, issues,
                                     self.config, self.events, self.rules)
        self.assertIn(f"Showing the first {QUALITY_DETAIL_LIMIT} of {QUALITY_DETAIL_LIMIT + 1} issue records", report)
        self.assertIn("full list is available", report)


if __name__ == "__main__":
    unittest.main()

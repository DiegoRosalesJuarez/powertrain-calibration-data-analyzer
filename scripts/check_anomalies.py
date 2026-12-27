"""Run the diagnostic screening rules against the synthetic measurement file."""

from dataclasses import asdict
from pathlib import Path

from src.analysis import detect_anomalies, summarize_dataset
from src.config import AnalysisConfig
from src.data_io import load_csv, validate_data


def main():
    source = Path(__file__).resolve().parents[1] / "data" / "synthetic_powertrain.csv"
    clean, issues = validate_data(load_csv(source))
    config = AnalysisConfig()
    events, rule_status = detect_anomalies(clean, config)

    print("SCREENING CONFIGURATION (illustrative thresholds)")
    for name, value in asdict(config).items():
        print(f"{name}: {value}")
    max_gap = summarize_dataset(clean)["median_interval_s"] * config.max_gap_factor
    print(f"Maximum continuous event gap: {max_gap:.3f} s")
    print("\nRULE EVALUATION")
    print(rule_status.to_string(index=False))

    print(f"\nOPERATING EVENTS: {len(events)}")
    if events.empty:
        print("No events detected by the evaluated screening rules.")
    else:
        print(events.to_string(index=False, float_format=lambda x: f"{x:.2f}"))

    print(f"\nDATA-QUALITY ISSUES (separate): {len(issues)}")
    if not issues.empty:
        print(issues.to_string(index=False))


if __name__ == "__main__":
    main()

"""Run the first development-stage smoke test from the project root."""

from pathlib import Path

from src.data_io import load_csv, validate_data


def main():
    source = Path(__file__).resolve().parents[1] / "data" / "synthetic_powertrain.csv"
    raw = load_csv(source)
    clean, issues = validate_data(raw)

    print(f"Samples: {len(clean):,}")
    print(f"Signals: {len(clean.columns) - 1}")
    print(f"Data-quality issues: {len(issues)}")
    print()
    print(issues.to_string(index=False))


if __name__ == "__main__":
    main()

"""Inspect the dataset time base and descriptive signal statistics."""

from pathlib import Path

from src.analysis import calculate_statistics, summarize_dataset
from src.data_io import load_csv, validate_data


def main():
    source = Path(__file__).resolve().parents[1] / "data" / "synthetic_powertrain.csv"
    clean, issues = validate_data(load_csv(source))

    info = summarize_dataset(clean)
    statistics = calculate_statistics(clean)

    print("DATASET INFORMATION")
    print(f"Samples: {info['sample_count']:,}")
    print(f"Signals: {info['signal_count']}")
    print(f"Time range: {info['start_time_s']:.1f} to {info['end_time_s']:.1f} s")
    print(f"Elapsed time: {info['elapsed_time_s']:.1f} s")
    print(f"Median sampling interval: {info['median_interval_s']:.3f} s")
    print(f"Estimated sampling frequency: {info['estimated_sampling_hz']:.2f} Hz")
    print(f"Minimum/maximum interval: {info['min_interval_s']:.3f} / "
          f"{info['max_interval_s']:.3f} s")
    print(f"Data-quality issues: {len(issues)}")
    print("\nSIGNAL STATISTICS (population standard deviation)")
    print(statistics.to_string(index=False, float_format=lambda x: f"{x:.2f}"))


if __name__ == "__main__":
    main()

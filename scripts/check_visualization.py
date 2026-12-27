"""Generate the engineering plots from the supplied synthetic measurement file."""

from pathlib import Path

from src.analysis import detect_anomalies
from src.config import AnalysisConfig
from src.data_io import load_csv, validate_data
from src.visualization import create_standard_figures, plot_torque_tracking


def main():
    project = Path(__file__).resolve().parents[1]
    clean, issues = validate_data(load_csv(project / "data" / "synthetic_powertrain.csv"))
    config = AnalysisConfig()
    events, statuses = detect_anomalies(clean, config)

    figures = create_standard_figures(clean, events, config)

    # Create an engineering detail view around the longest detected torque event.
    torque_events = events.loc[events["rule"].eq("torque_tracking_deficit")]
    if not torque_events.empty:
        event = torque_events.loc[torque_events["duration_s"].idxmax()]
        start = max(float(clean["time_s"].iloc[0]), float(event.start_s) - 5)
        end = min(float(clean["time_s"].iloc[-1]), float(event.end_s) + 5)
        if start < end:
            figures["torque_tracking_detail"] = plot_torque_tracking(
                clean, events, config, time_window=(start, end)
            )

    output = project / "outputs" / "plots"
    output.mkdir(parents=True, exist_ok=True)
    print(f"Generating {len(figures)} figures from {len(clean):,} samples.")
    for name, figure in figures.items():
        path = output / f"{name}.png"
        figure.savefig(path, dpi=160, facecolor="white")
        figure.clear()
        print(f"Saved: {path.relative_to(project)}")
    print(f"Screening events: {len(events)} | Data-quality issues: {len(issues)}")


if __name__ == "__main__":
    main()

"""Streamlit UI for simulated powertrain measurement screening."""

from hashlib import sha256
from io import BytesIO
from pathlib import Path

import streamlit as st

from src.analysis import RULE_NAMES, calculate_statistics, detect_anomalies, summarize_dataset
from src.config import AnalysisConfig
from src.data_io import OPTIONAL_COLUMNS, REQUIRED_COLUMNS, load_csv, validate_data
from src.report import generate_report
from src.visualization import (
    SIGNAL_LABELS,
    plot_coolant_temperature,
    plot_fuel_rate,
    plot_overview,
    plot_signal_comparison,
    plot_torque_tracking,
)

PROJECT_ROOT = Path(__file__).resolve().parent
DEMO_CSV = PROJECT_ROOT / "data" / "synthetic_powertrain.csv"


def load_dataset():
    """Return the source name and raw CSV bytes selected by the user."""
    source = st.sidebar.radio(
        "Measurement source", ["Synthetic demo", "Upload CSV"], key="source"
    )
    if source == "Synthetic demo":
        if not DEMO_CSV.is_file():
            st.error("Demo CSV not found. Choose Upload CSV to analyze a file.")
            st.stop()
        content = DEMO_CSV.read_bytes()
        st.sidebar.download_button(
            "Download demo CSV", content, file_name=DEMO_CSV.name,
            mime="text/csv", on_click="ignore", width="stretch",
        )
        return DEMO_CSV.name, content, True

    uploaded = st.sidebar.file_uploader(
        "Powertrain measurement CSV", type=["csv"], key="measurement_csv"
    )
    with st.sidebar.expander("Expected CSV columns"):
        st.code(", ".join(REQUIRED_COLUMNS), language=None)
        st.caption(f"Optional: {', '.join(OPTIONAL_COLUMNS)}")
    if uploaded is None:
        st.info("Upload a measurement CSV, or switch to the synthetic demo.")
        st.stop()
    return uploaded.name, uploaded.getvalue(), False


def screening_controls():
    """Build one configuration from current UI inputs; used by every view."""
    defaults = AnalysisConfig()
    st.sidebar.divider()
    st.sidebar.subheader("Screening criteria")
    st.sidebar.caption("Illustrative thresholds—not OEM specifications.")

    coolant_limit = st.sidebar.number_input(
        "Coolant limit (°C)", value=defaults.coolant_limit_c, step=1.0,
        key="coolant_limit",
    )
    thermal_duration = st.sidebar.number_input(
        "Thermal duration (s)", min_value=0.0,
        value=defaults.coolant_min_duration_s, step=0.5, key="thermal_duration",
    )
    deficit_limit = st.sidebar.number_input(
        "Torque deficit limit (%)", min_value=0.0,
        value=defaults.torque_deficit_limit_pct, step=1.0, key="deficit_limit",
    )
    torque_duration = st.sidebar.number_input(
        "Torque duration (s)", min_value=0.0,
        value=defaults.torque_min_duration_s, step=0.1, key="torque_duration",
    )
    with st.sidebar.expander("Advanced operating filters"):
        min_request = st.number_input(
            "Minimum torque request (Nm)", min_value=0.1,
            value=defaults.torque_min_request_nm, step=10.0, key="min_request",
        )
        min_throttle = st.number_input(
            "Minimum throttle (%)", min_value=0.0, max_value=100.0,
            value=defaults.torque_min_throttle_pct, step=5.0, key="min_throttle",
        )
        max_request_rate = st.number_input(
            "Maximum request change rate (Nm/s)", min_value=0.0,
            value=defaults.torque_request_rate_limit_nm_s, step=5.0, key="request_rate",
        )
        gap_factor = st.number_input(
            "Maximum gap factor", min_value=1.0,
            value=defaults.max_gap_factor, step=0.5, key="gap_factor",
            help="Largest permitted gap, as a multiple of the median sample interval.",
        )

    return AnalysisConfig(
        coolant_limit_c=coolant_limit,
        coolant_min_duration_s=thermal_duration,
        torque_deficit_limit_pct=deficit_limit,
        torque_min_request_nm=min_request,
        torque_min_throttle_pct=min_throttle,
        torque_request_rate_limit_nm_s=max_request_rate,
        torque_min_duration_s=torque_duration,
        max_gap_factor=gap_factor,
    )


def display_figure(figure):
    """Render the existing Matplotlib figure without persistent plot state."""
    st.pyplot(figure, width="stretch", clear_figure=True)


def display_csv_download(data, label, filename, key):
    """Export the original machine-readable results, rather than rounded UI values."""
    st.download_button(
        label, data=data.to_csv(index=False).encode("utf-8"),
        file_name=filename, mime="text/csv", key=key, on_click="ignore",
    )


def display_header(filename, demo, info, events, issues):
    """Show the current dataset and computed analysis totals."""
    st.caption(f"DATASET: {filename}  ·  {'Synthetic demo' if demo else 'Uploaded measurements'}")
    cols = st.columns(4, gap="small")
    cols[0].metric("Samples", f"{info['sample_count']:,}", border=True)
    cols[1].metric("Elapsed time", f"{info['elapsed_time_s']:.1f} s", border=True)
    cols[2].metric("Operating events", len(events), border=True,
                   help="Sustained anomalies found by the configured screening rules.")
    cols[3].metric("Data-quality issues", len(issues), border=True,
                   help="Missing or invalid signal measurements kept separate from operating events.")
    st.caption(
        f"{info['signal_count']} signals  ·  "
        f"Estimated sampling rate: {info['estimated_sampling_hz']:.2f} Hz  ·  "
        f"Sample interval range: {info['min_interval_s']:.3f}–{info['max_interval_s']:.3f} s"
    )


def show_overview(clean, events, config, rules):
    st.subheader("Drive cycle")
    display_figure(plot_overview(clean, events, config))
    unavailable = rules[rules["status"].eq("not_evaluated")]
    if not unavailable.empty:
        names = ", ".join(unavailable["rule"].map(RULE_NAMES))
        st.warning(f"Not evaluated: {names}. See Events for the reason.")
    st.caption(
        "Shading shows detected event windows. Cross markers identify unavailable "
        "measurements; they do not indicate measured signal values."
    )


def show_events(clean, events, config, rules):
    st.subheader("Operating events")
    if events.empty:
        st.info("No operating events were detected by the evaluated screening rules. "
                "This does not establish the absence of faults.")
    else:
        display = events.assign(rule=events["rule"].map(RULE_NAMES))[
            ["rule", "start_s", "end_s", "duration_s", "sample_count",
             "peak_value", "mean_value", "threshold", "unit"]
        ].rename(columns={
            "rule": "Event", "start_s": "Start (s)", "end_s": "End (s)",
            "duration_s": "Duration (s)", "sample_count": "Samples",
            "peak_value": "Peak", "mean_value": "Mean", "threshold": "Threshold",
            "unit": "Unit",
        })
        st.dataframe(display.round(2), hide_index=True, width="stretch")
        display_csv_download(events, "Download events CSV", "detected_events.csv", "download_events")

        st.subheader("Investigate an event")
        selected = st.selectbox(
            "Event to inspect", options=list(range(len(events))), key="event_selection",
            format_func=lambda i: (
                f"{RULE_NAMES[events.iloc[i]['rule']]} | "
                f"{events.iloc[i]['start_s']:.2f}–{events.iloc[i]['end_s']:.2f} s"
            ),
        )
        event = events.iloc[selected]
        unit = "°C" if event["unit"] == "degC" else event["unit"]
        cols = st.columns(3)
        cols[0].metric("Observed duration", f"{event['duration_s']:.2f} s")
        cols[1].metric("Peak value", f"{event['peak_value']:.2f} {unit}")
        cols[2].metric("Threshold", f"{event['threshold']:.2f} {unit}")
        if event["rule"] == "torque_tracking_deficit":
            # Show five seconds of context on either side of the observed event.
            start = max(float(clean["time_s"].iloc[0]), float(event["start_s"]) - 5)
            end = min(float(clean["time_s"].iloc[-1]), float(event["end_s"]) + 5)
            display_figure(plot_torque_tracking(clean, events, config, time_window=(start, end)))
        elif event["rule"] == "elevated_coolant_temperature":
            display_figure(plot_coolant_temperature(clean, events, config))
        st.caption("The recorded deviation is a screening finding, not a confirmed root cause.")

    st.subheader("Rule evaluation coverage")
    coverage = rules.assign(
        rule=rules["rule"].map(RULE_NAMES),
        status=rules["status"].map({"evaluated": "Evaluated", "not_evaluated": "Not evaluated"}),
        eligibility_pct=100 * rules["eligible_samples"] / rules["total_samples"],
    ).rename(columns={
        "rule": "Rule", "status": "Status", "eligible_samples": "Eligible samples",
        "total_samples": "Total samples", "event_count": "Events",
        "eligibility_pct": "Eligible (%)", "reason": "Reason",
    })
    st.dataframe(coverage.round(2), hide_index=True, width="stretch")
    st.caption("A non-evaluated rule is not a pass. Durations are observed spans of consecutive violating measurements.")


def show_signals(clean, events, config):
    st.subheader("Signal exploration")
    plot_type = st.radio(
        "Plot view", ["Torque tracking", "Coolant temperature", "Fuel rate", "Custom comparison"],
        horizontal=True, key="plot_type",
    )
    if plot_type == "Torque tracking":
        figure = plot_torque_tracking(clean, events, config)
    elif plot_type == "Coolant temperature":
        figure = plot_coolant_temperature(clean, events, config)
    elif plot_type == "Fuel rate":
        figure = plot_fuel_rate(clean, events, config)
    else:
        signals = st.multiselect(
            "Signals to compare", options=[s for s in SIGNAL_LABELS if s in clean.columns],
            default=["vehicle_speed_kph", "engine_rpm"], format_func=SIGNAL_LABELS.get,
            max_selections=4, key="comparison_signals",
        )
        if not signals:
            st.info("Select at least one measurement signal.")
            return
        figure = plot_signal_comparison(clean, signals, events, config)
    display_figure(figure)
    if plot_type == "Torque tracking":
        st.caption("The deficit trace is shown only when the diagnostic conditions are eligible.")
    if plot_type == "Fuel rate":
        st.caption("Volumetric fuel rate (L/h) is not distance-normalized fuel economy.")


def show_statistics(clean):
    st.subheader("Descriptive statistics")
    statistics = calculate_statistics(clean)
    display = statistics.assign(signal=statistics["signal"].map(SIGNAL_LABELS)).rename(columns={
        "signal": "Signal (unit)", "valid_samples": "Valid samples",
        "unavailable_samples": "Unavailable", "availability_pct": "Availability (%)",
        "minimum": "Min", "maximum": "Max", "mean": "Mean", "std": "Std. dev.",
    })
    st.dataframe(display.round(2), hide_index=True, width="stretch")
    st.caption("NaN values are excluded. Standard deviation uses ddof=0; averages are sample-weighted.")
    display_csv_download(statistics, "Download statistics CSV", "signal_statistics.csv", "download_statistics")


def show_quality(clean, issues):
    st.subheader("Measurement quality")
    if issues.empty:
        st.info("No recoverable signal data-quality issues were found.")
    else:
        st.warning(f"{len(issues)} unavailable measurements were excluded from numerical analysis.")
        st.dataframe(issues, hide_index=True, width="stretch")
        display_csv_download(issues, "Download data-quality CSV", "data_quality_issues.csv", "download_quality")
    st.caption("Invalid signal values are masked as NaN; valid measurements in the same row remain available.")

    with st.expander("Preview cleaned measurements (first 20 samples)"):
        st.dataframe(clean.head(20), hide_index=True, width="stretch")


def show_report(filename, content, demo, clean, issues, config, events, rules):
    """Create a downloadable report from the exact current analysis."""
    st.subheader("Engineering report")
    st.write("Export the current analysis, including its findings, diagnostic criteria, "
             "signal statistics, data-quality assessment and embedded engineering plots.")
    st.caption("Self-contained HTML · opens offline in a browser and can be printed to PDF.")
    with st.spinner("Preparing engineering report..."):
        report = generate_report(
            filename, clean, issues, config, events, rules,
            source_kind="Synthetic demo" if demo else "Uploaded measurements",
            source_sha256=sha256(content).hexdigest(),
        )
    st.download_button(
        "Download HTML report", data=report.encode("utf-8"),
        file_name="powertrain_engineering_report.html", mime="text/html",
        key="download_report", type="primary", on_click="ignore",
    )
    st.caption("The report reflects the currently selected file and sidebar criteria.")


def main():
    st.set_page_config(page_title="Powertrain Calibration Data Analyzer", layout="wide",
                       initial_sidebar_state="expanded")
    st.title("Powertrain Calibration Data Analyzer")
    st.caption("Simulated powertrain measurement screening · Not an ECU calibration or vehicle safety validation tool.")
    st.sidebar.header("Test configuration")

    filename, content, demo = load_dataset()
    try:
        clean, issues = validate_data(load_csv(BytesIO(content)))
        config = screening_controls()
        info = summarize_dataset(clean)
        events, rules = detect_anomalies(clean, config)
    except (ValueError, OSError) as exc:
        st.error(f"Analysis could not be completed: {exc}")
        st.stop()

    display_header(filename, demo, info, events, issues)
    view = st.radio(
        "Analysis view", ["Overview", "Events", "Signal plots", "Statistics", "Data quality", "Report"],
        horizontal=True, label_visibility="collapsed", key="analysis_view",
    )
    st.divider()
    if view == "Overview":
        show_overview(clean, events, config, rules)
    elif view == "Events":
        show_events(clean, events, config, rules)
    elif view == "Signal plots":
        show_signals(clean, events, config)
    elif view == "Statistics":
        show_statistics(clean)
    elif view == "Data quality":
        show_quality(clean, issues)
    else:
        show_report(filename, content, demo, clean, issues, config, events, rules)


if __name__ == "__main__":
    main()

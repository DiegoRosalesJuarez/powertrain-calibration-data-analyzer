"""Reusable engineering figures for validated simulated measurements."""

from collections.abc import Sequence

import numpy as np
import pandas as pd
from matplotlib.figure import Figure

from src.analysis import calculate_torque_metrics, maximum_continuous_gap_s
from src.config import AnalysisConfig


SIGNAL_LABELS = {
    "engine_rpm": "Engine speed (rpm)",
    "engine_torque_nm": "Engine torque (Nm)",
    "vehicle_speed_kph": "Vehicle speed (km/h)",
    "throttle_pct": "Throttle position (%)",
    "coolant_temp_c": "Coolant temperature (°C)",
    "fuel_rate_lph": "Fuel rate (L/h)",
    "torque_request_nm": "Requested torque (Nm)",
}

COLORS = {
    "trace": "#175a86",
    "request": "#65758b",
    "limit": "#ad3c28",
    "missing": "#42566b",
    "torque_tracking_deficit": "#7946b3",
    "elevated_coolant_temperature": "#cf6a24",
}
EVENT_LABELS = {
    "torque_tracking_deficit": "Detected torque event",
    "elevated_coolant_temperature": "Detected thermal event",
}


def _trace_with_gaps(time, values, max_gap_s):
    """Insert NaNs at large timestamp gaps without removing real samples."""
    t = np.asarray(time, dtype=float)
    y = np.asarray(values, dtype=float)
    intervals = np.diff(t)
    gaps = (intervals > max_gap_s) & ~np.isclose(
        intervals, max_gap_s, rtol=0, atol=1e-9
    )
    boundaries = np.flatnonzero(gaps) + 1
    return np.insert(t, boundaries, np.nan), np.insert(y, boundaries, np.nan)


def _plot_trace(ax, time, values, max_gap_s, *, label=None,
                color=COLORS["trace"], linestyle="-"):
    """Plot available measurements without bridging missing values or gaps."""
    x, y = _trace_with_gaps(time, values, max_gap_s)
    return ax.plot(x, y, color=color, label=label, linestyle=linestyle,
                   linewidth=1.5, marker=".", markersize=1.6, zorder=3)[0]


def _mark_unavailable(ax, time, unavailable, label="Unavailable sample"):
    """Mark unavailable timestamps at the top of the axis, not at a fake y-value."""
    t = np.asarray(time, dtype=float)[np.asarray(unavailable, dtype=bool)]
    if t.size:
        ax.scatter(t, np.full(t.size, 0.97), transform=ax.get_xaxis_transform(),
                   marker="x", s=25, linewidths=1.1, color=COLORS["missing"],
                   label=label, zorder=6)


def _highlight_events(ax, events, rules, *, include_labels=True):
    """Shade the actual windows reported by the anomaly detector."""
    shown = set()
    for row in events.itertuples(index=False):
        if row.rule not in rules:
            continue
        label = EVENT_LABELS[row.rule] if include_labels and row.rule not in shown else None
        color = COLORS[row.rule]
        if row.start_s == row.end_s:
            ax.axvline(row.start_s, color=color, alpha=0.7, label=label, zorder=2)
        else:
            ax.axvspan(row.start_s, row.end_s, color=color, alpha=0.17,
                       linewidth=0, label=label, zorder=1)
        shown.add(row.rule)


def _mark_event_peaks(ax, events, rule):
    peaks = events.loc[events["rule"].eq(rule)]
    if not peaks.empty:
        ax.scatter(peaks["peak_time_s"], peaks["peak_value"], color=COLORS[rule],
                   edgecolor="white", linewidth=0.8, s=42, zorder=7,
                   label="Detected event peak")


def _threshold(ax, value, label):
    ax.axhline(value, color=COLORS["limit"], linestyle="--", linewidth=1.3,
               label=label, zorder=2)


def _style_axis(ax, label):
    ax.set_ylabel(label, fontsize=11, color="#25364a")
    ax.set_axisbelow(True)
    ax.grid(True, color="#e2e8ef", linewidth=0.75)
    ax.spines[["top", "right"]].set_visible(False)
    ax.spines[["left", "bottom"]].set_color("#a6b2c1")
    ax.tick_params(colors="#25364a", labelsize=10)
    ax.margins(y=0.13)


def _legend(ax, loc="best"):
    handles, labels = ax.get_legend_handles_labels()
    if labels:
        ax.legend(handles, labels, loc=loc, frameon=True, framealpha=0.95,
                  facecolor="white", edgecolor="#dce3eb", fontsize=9, ncol=2)


def _note(ax, message):
    ax.text(0.5, 0.50, message, transform=ax.transAxes, ha="center", va="center",
            fontsize=11, color="#42566b", bbox={"facecolor": "white", "edgecolor": "none",
                                              "alpha": 0.9}, zorder=8)


def _fit_visible_y(ax, *series):
    """Scale a detail view to finite visible values without rescaling the data."""
    values = np.concatenate([np.asarray(item, dtype=float) for item in series])
    values = values[np.isfinite(values)]
    if values.size:
        low, high = float(values.min()), float(values.max())
        padding = max(1.0, (high - low) * 0.15)
        ax.set_ylim(low - padding, high + padding)


def _finish(fig, axes, clean, title, time_window=None):
    fig.suptitle(title, fontsize=17, fontweight="semibold", color="#172b40")
    start = float(clean["time_s"].iloc[0])
    end = float(clean["time_s"].iloc[-1])
    if time_window is not None:
        start, end = map(float, time_window)
        if not clean["time_s"].iloc[0] <= start < end <= clean["time_s"].iloc[-1]:
            raise ValueError("Time window must be increasing and within the recorded test.")
    axes[-1].set_xlim(start, end)
    axes[-1].set_xlabel("Elapsed test time (s)", fontsize=11, color="#25364a")
    return fig


def plot_signal_comparison(
    clean: pd.DataFrame,
    signals: Sequence[str],
    events: pd.DataFrame,
    config: AnalysisConfig,
    *,
    title: str = "Synchronized powertrain measurements",
    time_window: tuple[float, float] | None = None,
) -> Figure:
    """Plot selected signals on aligned time axes with independent units."""
    if not signals or any(signal not in SIGNAL_LABELS or signal not in clean
                          for signal in signals):
        raise ValueError("Select at least one available measurement signal.")

    fig = Figure(figsize=(10.5, max(3.5, 2.1 * len(signals) + 0.6)),
                 facecolor="white", layout="constrained")
    axes = fig.subplots(len(signals), 1, sharex=True, squeeze=False).ravel()
    time = clean["time_s"]
    max_gap = maximum_continuous_gap_s(clean, config)

    for i, (ax, signal) in enumerate(zip(axes, signals)):
        values = clean[signal]
        _style_axis(ax, SIGNAL_LABELS[signal])
        _highlight_events(ax, events, EVENT_LABELS, include_labels=(i == 0))
        _plot_trace(ax, time, values, max_gap)
        _mark_unavailable(ax, time, values.isna())
        if not values.notna().any():
            _note(ax, "No valid measurements")
        _legend(ax, loc="upper left")

    return _finish(fig, axes, clean, title, time_window)


def plot_overview(clean, events, config) -> Figure:
    """Drive-cycle context: vehicle speed, engine speed and throttle."""
    return plot_signal_comparison(
        clean, ["vehicle_speed_kph", "engine_rpm", "throttle_pct"],
        events, config, title="Drive cycle and operating context",
    )


def plot_torque_tracking(
    clean: pd.DataFrame,
    events: pd.DataFrame,
    config: AnalysisConfig,
    *,
    time_window: tuple[float, float] | None = None,
) -> Figure:
    """Compare measured and requested torque; display only eligible deficits."""
    fig = Figure(figsize=(10.5, 6.0), facecolor="white", layout="constrained")
    axes = fig.subplots(2, 1, sharex=True)
    torque, deficit = axes
    time = clean["time_s"]
    max_gap = maximum_continuous_gap_s(clean, config)
    rule = "torque_tracking_deficit"

    visible = time.between(*time_window) if time_window else pd.Series(True, index=time.index)
    actual = clean["engine_torque_nm"]
    _style_axis(torque, "Engine torque (Nm)")
    _plot_trace(torque, time, actual, max_gap, label="Actual torque")
    missing = actual.isna()
    if "torque_request_nm" in clean:
        request = clean["torque_request_nm"]
        _plot_trace(torque, time, request, max_gap, label="Requested torque",
                    color=COLORS["request"], linestyle="--")
        missing = missing | request.isna()

    _mark_unavailable(torque, time, missing)
    _highlight_events(torque, events, [rule])
    if time_window:
        traces = [actual[visible]]
        if "torque_request_nm" in clean:
            traces.append(clean.loc[visible, "torque_request_nm"])
        _fit_visible_y(torque, *traces)
    _legend(torque)

    _style_axis(deficit, "Torque deficit (%)")
    _highlight_events(deficit, events, [rule], include_labels=False)

    if "torque_request_nm" in clean:
        metrics = calculate_torque_metrics(clean, config)
        # The detector and figure use exactly the same eligibility calculation.
        eligible_deficit = metrics["deficit_pct"].where(metrics["eligible"])
        _plot_trace(deficit, time, eligible_deficit, max_gap,
                    label="Deficit (eligible samples only)")
        _threshold(deficit, config.torque_deficit_limit_pct,
                   f"Screening threshold ({config.torque_deficit_limit_pct:g}%)")
        _mark_event_peaks(deficit, events, rule)
        if time_window:
            _fit_visible_y(deficit, eligible_deficit[visible],
                           [config.torque_deficit_limit_pct])
        if not metrics.loc[visible, "eligible"].any():
            _note(deficit, "No eligible samples in the displayed interval")
    else:
        _note(deficit, "Requested torque unavailable — diagnostic not evaluated")

    _legend(deficit)
    title = "Torque tracking — event detail" if time_window else "Requested versus actual engine torque"
    return _finish(fig, axes, clean, title, time_window)


def plot_coolant_temperature(clean, events, config) -> Figure:
    """Show coolant temperature, configured threshold and detected events."""
    fig = Figure(figsize=(10.5, 4.1), facecolor="white", layout="constrained")
    ax = fig.subplots()
    time = clean["time_s"]
    coolant = clean["coolant_temp_c"]
    _style_axis(ax, "Coolant temperature (°C)")
    _plot_trace(ax, time, coolant, maximum_continuous_gap_s(clean, config),
                label="Measured coolant temperature")
    _threshold(ax, config.coolant_limit_c, f"Screening threshold ({config.coolant_limit_c:g} °C)")
    _highlight_events(ax, events, ["elevated_coolant_temperature"])
    _mark_unavailable(ax, time, coolant.isna())
    _mark_event_peaks(ax, events, "elevated_coolant_temperature")
    if not coolant.notna().any():
        _note(ax, "No valid coolant temperature measurements")
    _legend(ax)
    return _finish(fig, [ax], clean, "Coolant temperature monitoring")


def plot_fuel_rate(clean, events, config) -> Figure:
    """Show volumetric fuel rate with unavailable measurements identified."""
    return plot_signal_comparison(
        clean, ["fuel_rate_lph"], events, config,
        title="Volumetric fuel consumption rate",
    )


def create_standard_figures(clean, events, config) -> dict[str, Figure]:
    """Create the four views used by the application and engineering report."""
    return {
        "overview": plot_overview(clean, events, config),
        "torque_tracking": plot_torque_tracking(clean, events, config),
        "coolant_temperature": plot_coolant_temperature(clean, events, config),
        "fuel_rate": plot_fuel_rate(clean, events, config),
    }

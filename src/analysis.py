"""Descriptive and event-based analysis of validated powertrain measurements."""

import numpy as np
import pandas as pd

from src.config import AnalysisConfig


def calculate_statistics(clean: pd.DataFrame) -> pd.DataFrame:
    """Return one row per signal, excluding the time coordinate.

    The input must be the numeric DataFrame returned by validate_data().
    NaN measurements are excluded from statistics, but their counts are retained.
    Standard deviation uses ddof=0 to describe the recorded valid measurements.
    """
    signals = clean.drop(columns="time_s")
    valid = signals.count()

    statistics = pd.DataFrame({
        "valid_samples": valid,
        "unavailable_samples": signals.isna().sum(),
        "availability_pct": valid / len(clean) * 100,
        "minimum": signals.min(),
        "maximum": signals.max(),
        "mean": signals.mean(),
        "std": signals.std(ddof=0),
    })

    return statistics.rename_axis("signal").reset_index()


def summarize_dataset(clean: pd.DataFrame) -> dict:
    """Summarize the time base of validated, strictly increasing measurements.

    The estimated sampling rate uses the median recorded interval. It is not a
    guarantee that timestamps are uniformly spaced.
    """
    time = clean["time_s"]
    intervals = time.diff().dropna()
    median_interval = float(intervals.median())

    return {
        "sample_count": len(clean),
        "signal_count": len(clean.columns) - 1,
        "start_time_s": float(time.iloc[0]),
        "end_time_s": float(time.iloc[-1]),
        "elapsed_time_s": float(time.iloc[-1] - time.iloc[0]),
        "median_interval_s": median_interval,
        "min_interval_s": float(intervals.min()),
        "max_interval_s": float(intervals.max()),
        "estimated_sampling_hz": 1.0 / median_interval,
    }


RULE_NAMES = {
    "torque_tracking_deficit": "Torque tracking deficit",
    "elevated_coolant_temperature": "Elevated coolant temperature",
}

EVENT_COLUMNS = [
    "rule", "signal", "start_s", "end_s", "duration_s", "sample_count",
    "peak_value", "peak_time_s", "mean_value", "threshold", "unit",
]
RULE_COLUMNS = [
    "rule", "status", "eligible_samples", "total_samples", "event_count", "reason",
]


def group_events(
    time: pd.Series,
    condition: pd.Series,
    values: pd.Series,
    min_duration_s: float,
    max_gap_s: float,
) -> list[dict]:
    """Group consecutive violating samples, without bridging missing data or gaps.

    Duration is the observed span (last violating timestamp minus first).
    No unobserved interval is added at the beginning or end of an event.
    Inputs must come from aligned, validated measurement data.
    """
    t = time.to_numpy(dtype=float)
    v = values.to_numpy(dtype=float, na_value=np.nan)
    # A missing/invalid sample cannot provide evidence of persistence.
    active = condition.fillna(False).to_numpy(dtype=bool) & np.isfinite(v)
    positions = np.flatnonzero(active)
    if positions.size == 0:
        return []

    # A break occurs when violating samples are not adjacent or too far apart.
    gaps = np.diff(t[positions])
    separated = np.diff(positions) > 1
    large_gap = (gaps > max_gap_s) & ~np.isclose(
        gaps, max_gap_s, rtol=0, atol=1e-9
    )
    boundaries = np.flatnonzero(separated | large_gap) + 1

    events = []
    for group in np.split(positions, boundaries):
        start, end = t[group[0]], t[group[-1]]
        duration = end - start
        if duration < min_duration_s and not np.isclose(
            duration, min_duration_s, rtol=0, atol=1e-9
        ):
            continue

        event_values = v[group]
        peak = group[np.argmax(event_values)]
        events.append({
            "start_s": float(start),
            "end_s": float(end),
            "duration_s": float(duration),
            "sample_count": int(len(group)),
            "peak_value": float(v[peak]),
            "peak_time_s": float(t[peak]),
            "mean_value": float(event_values.mean()),
        })

    return events


def maximum_continuous_gap_s(clean: pd.DataFrame, config: AnalysisConfig) -> float:
    """Time-gap criterion shared by diagnostic screening and visualizations."""
    return float(clean["time_s"].diff().median()) * config.max_gap_factor


def calculate_torque_metrics(
    clean: pd.DataFrame, config: AnalysisConfig
) -> pd.DataFrame:
    """Compute torque deficit, request stability and diagnostic eligibility.

    Requires the optional requested-torque signal. A missing or ineligible
    sample never supplies evidence of a torque tracking event.
    """
    request = clean["torque_request_nm"]
    actual = clean["engine_torque_nm"]
    throttle = clean["throttle_pct"]
    dt = clean["time_s"].diff()
    max_gap_s = maximum_continuous_gap_s(clean, config)

    denominator = request.where(request >= config.torque_min_request_nm)
    deficit_pct = (request - actual) / denominator * 100
    request_rate = request.diff().abs() / dt

    eligible = (
        denominator.notna()
        & actual.notna()
        & throttle.ge(config.torque_min_throttle_pct)
        & request_rate.le(config.torque_request_rate_limit_nm_s)
        & (dt.le(max_gap_s) | np.isclose(dt, max_gap_s, rtol=0, atol=1e-9))
        & np.isfinite(deficit_pct)
    )

    return pd.DataFrame({
        "deficit_pct": deficit_pct,
        "request_rate_nm_s": request_rate,
        "eligible": eligible,
    })


def detect_anomalies(
    clean: pd.DataFrame,
    config: AnalysisConfig | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return detected events and an explicit evaluation status for each rule.

    The input must be the numeric DataFrame returned by validate_data().
    Findings are screening observations, not a root-cause diagnosis.
    """
    if config is None:
        config = AnalysisConfig()

    time = clean["time_s"]
    max_gap_s = maximum_continuous_gap_s(clean, config)
    events = []
    statuses = []

    def evaluate_rule(rule, signal, values, eligible, threshold, duration, unit,
                      unavailable_reason):
        """Apply a common threshold/event-grouping workflow to one rule."""
        eligible_count = int(eligible.sum())
        candidates = eligible & values.gt(threshold)
        detected = group_events(time, candidates, values, duration, max_gap_s)
        for event in detected:
            events.append({
                "rule": rule, "signal": signal, **event,
                "threshold": threshold, "unit": unit,
            })
        statuses.append({
            "rule": rule,
            "status": "evaluated" if eligible_count else "not_evaluated",
            "eligible_samples": eligible_count,
            "total_samples": len(clean),
            "event_count": len(detected),
            "reason": "" if eligible_count else unavailable_reason,
        })

    # Rule 1: thermal excursion. High temperatures remain valid measurements.
    coolant = clean["coolant_temp_c"]
    evaluate_rule(
        "elevated_coolant_temperature", "coolant_temp_c", coolant,
        coolant.notna(), config.coolant_limit_c,
        config.coolant_min_duration_s, "degC",
        "No valid coolant temperature measurements.",
    )

    # Rule 2: torque deficit under sufficiently high, relatively stable demand.
    if "torque_request_nm" not in clean.columns:
        statuses.append({
            "rule": "torque_tracking_deficit",
            "status": "not_evaluated",
            "eligible_samples": 0,
            "total_samples": len(clean),
            "event_count": 0,
            "reason": "Optional torque_request_nm signal is missing.",
        })
    else:
        request = clean["torque_request_nm"]
        actual = clean["engine_torque_nm"]
        throttle = clean["throttle_pct"]

        metrics = calculate_torque_metrics(clean, config)
        deficit_pct = metrics["deficit_pct"]
        eligible = metrics["eligible"]
        # A missing previous request, first sample, or data gap makes rate unavailable.
        if not (request.notna() & actual.notna() & throttle.notna()).any():
            reason = "No jointly valid requested torque, actual torque and throttle."
        else:
            reason = "No samples met the torque demand and stability conditions."

        evaluate_rule(
            "torque_tracking_deficit", "torque_deficit_pct", deficit_pct,
            eligible, config.torque_deficit_limit_pct,
            config.torque_min_duration_s, "%", reason,
        )

    event_table = pd.DataFrame(events, columns=EVENT_COLUMNS)
    event_table = event_table.sort_values(["start_s", "rule"], ignore_index=True)
    return event_table, pd.DataFrame(statuses, columns=RULE_COLUMNS)

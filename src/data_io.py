"""Import synchronized powertrain measurements and validate data quality."""

import numpy as np
import pandas as pd

REQUIRED_COLUMNS = (
    "time_s",
    "engine_rpm",
    "engine_torque_nm",
    "vehicle_speed_kph",
    "throttle_pct",
    "coolant_temp_c",
    "fuel_rate_lph",
)
OPTIONAL_COLUMNS = ("torque_request_nm",)

# Data validity boundaries, NOT calibrated operating or safety limits.
SIGNAL_LIMITS = {
    "engine_rpm": (0.0, None),
    "vehicle_speed_kph": (0.0, None),  # Speed magnitude, not signed velocity.
    "throttle_pct": (0.0, 100.0),
    "fuel_rate_lph": (0.0, None),
}
MISSING_TOKENS = {"", "na", "n/a", "nan", "null", "none"}
ISSUE_COLUMNS = ["sample_index", "time_s", "signal", "issue", "raw_value"]


def load_csv(source) -> pd.DataFrame:
    """Read a comma-delimited CSV from a path or a file-like object."""
    try:
        # Keep raw values as text so missing and invalid values can be distinguished.
        table = pd.read_csv(source, header=None, dtype="string", keep_default_na=False)
    except (pd.errors.EmptyDataError, pd.errors.ParserError, UnicodeDecodeError, OSError) as exc:
        raise ValueError(f"Could not read CSV: {exc}") from exc

    # Read the header as data to preserve duplicate column names for validation.
    raw = table.iloc[1:].reset_index(drop=True)
    raw.columns = table.iloc[0].str.strip().tolist()
    return raw


def _parse_numeric(series: pd.Series):
    """Convert a signal to floats and identify missing and invalid cells."""
    text = series.astype("string").str.strip()
    missing = text.isna() | text.str.lower().isin(MISSING_TOKENS)
    numeric = pd.to_numeric(text.mask(missing), errors="coerce").astype(float)
    invalid = ~missing & ~np.isfinite(numeric)
    return numeric, missing, invalid


def validate_data(raw: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """
    Return numeric measurements and a table of recoverable data-quality issues.

    Invalid timestamps or an invalid schema stop analysis. Individual invalid
    signal values become NaN; other measurements in the same row are preserved.
    The original input is never modified.
    """
    if raw.columns.has_duplicates:
        raise ValueError("Column names must be unique.")

    missing_columns = [col for col in REQUIRED_COLUMNS if col not in raw.columns]
    if missing_columns:
        raise ValueError("Missing required columns: " + ", ".join(missing_columns))

    if len(raw) < 2:
        raise ValueError("At least two measurement samples are required.")

    raw = raw.reset_index(drop=True)
    time, missing_time, invalid_time = _parse_numeric(raw["time_s"])

    if (missing_time | invalid_time).any() or (time < 0).any():
        raise ValueError("Timestamps must be finite, numeric and non-negative.")
    if not time.is_unique:
        raise ValueError("Duplicate timestamps are not allowed.")
    if not time.is_monotonic_increasing:
        raise ValueError("Timestamps must be strictly increasing.")

    clean = pd.DataFrame({"time_s": time})
    issues = []

    signals = [col for col in REQUIRED_COLUMNS if col != "time_s"]
    signals += [col for col in OPTIONAL_COLUMNS if col in raw.columns]

    for signal in signals:
        numeric, missing, invalid = _parse_numeric(raw[signal])
        valid_numeric = ~(missing | invalid)

        lower, upper = SIGNAL_LIMITS.get(signal, (None, None))
        out_of_range = pd.Series(False, index=raw.index)
        if lower is not None:
            out_of_range |= numeric < lower
        if upper is not None:
            out_of_range |= numeric > upper
        out_of_range &= valid_numeric

        for issue, mask in (
            ("missing_value", missing),
            ("invalid_numeric", invalid),
            ("out_of_range", out_of_range),
        ):
            for idx in raw.index[mask]:
                original = raw.at[idx, signal]
                issues.append({
                    "sample_index": int(idx),
                    "time_s": float(time.at[idx]),
                    "signal": signal,
                    "issue": issue,
                    "raw_value": None if pd.isna(original) else str(original),
                })

        clean[signal] = numeric.mask(missing | invalid | out_of_range)

    issue_table = pd.DataFrame(issues, columns=ISSUE_COLUMNS)
    issue_table = issue_table.sort_values(
        ["time_s", "signal"], ignore_index=True
    )
    return clean, issue_table

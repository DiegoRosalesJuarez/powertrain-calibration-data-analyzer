"""Configurable demonstration criteria for simulated powertrain data."""

from dataclasses import dataclass, fields
import math


@dataclass(frozen=True)
class AnalysisConfig:
    """Screening thresholds, not OEM requirements or safety limits."""

    coolant_limit_c: float = 110.0
    coolant_min_duration_s: float = 3.0
    torque_deficit_limit_pct: float = 25.0
    torque_min_request_nm: float = 100.0
    torque_min_throttle_pct: float = 35.0
    torque_request_rate_limit_nm_s: float = 50.0
    torque_min_duration_s: float = 1.0
    max_gap_factor: float = 2.5

    def __post_init__(self):
        """Reject invalid settings before evaluating measurements."""
        for field in fields(self):
            if not math.isfinite(getattr(self, field.name)):
                raise ValueError(f"{field.name} must be finite.")

        nonnegative = (
            "coolant_min_duration_s", "torque_deficit_limit_pct",
            "torque_request_rate_limit_nm_s", "torque_min_duration_s",
        )
        for name in nonnegative:
            if getattr(self, name) < 0:
                raise ValueError(f"{name} must be non-negative.")

        if self.torque_min_request_nm <= 0:
            raise ValueError("Minimum requested torque must be positive.")
        if not 0 <= self.torque_min_throttle_pct <= 100:
            raise ValueError("Minimum throttle must be between 0 and 100%.")
        if self.max_gap_factor < 1:
            raise ValueError("Maximum gap factor must be at least 1.")

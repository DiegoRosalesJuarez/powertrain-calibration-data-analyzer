"""Generate a portable, self-contained engineering screening report."""

from base64 import b64encode
from datetime import datetime, timezone
from html import escape
from io import BytesIO

import pandas as pd
from matplotlib.figure import Figure

from src.analysis import RULE_NAMES, calculate_statistics, maximum_continuous_gap_s, summarize_dataset
from src.config import AnalysisConfig
from src.visualization import SIGNAL_LABELS, create_standard_figures, plot_torque_tracking


QUALITY_DETAIL_LIMIT = 200

STYLE = """
:root { color-scheme: light; --ink: #172b40; --muted: #536477; --accent: #175a86;
        --border: #dce4ec; --paper: #fff; --soft: #f1f5f9; }
* { box-sizing: border-box; }
body { margin: 0; background: #edf2f6; color: var(--ink);
       font: 15px/1.55 system-ui, -apple-system, "Segoe UI", sans-serif; }
main { width: min(1180px, calc(100% - 48px)); margin: 28px auto;
       background: var(--paper); padding: 44px 48px 36px;
       border: 1px solid var(--border); border-radius: 12px; }
header { border-top: 6px solid var(--accent); padding-top: 24px; }
h1 { font-size: 34px; line-height: 1.15; margin: 0 0 10px; letter-spacing: -.03em; }
h2 { font-size: 23px; line-height: 1.25; margin: 0 0 14px; }
h3 { font-size: 17px; margin: 24px 0 8px; }
p { margin: 0 0 12px; }
.subtle, small, figcaption { color: var(--muted); }
.meta { display: grid; grid-template-columns: 1fr 1fr; gap: 8px 24px; margin: 24px 0; }
.meta div { border-bottom: 1px solid var(--border); padding-bottom: 8px; min-width: 0; }
.meta span { display: block; font-size: 12px; color: var(--muted); }
.meta strong, code { overflow-wrap: anywhere; }
.metrics { display: grid; grid-template-columns: repeat(4, 1fr); gap: 12px; margin: 24px 0; }
.metric { border: 1px solid var(--border); border-radius: 8px; padding: 14px 16px; min-width: 0; }
.metric span { font-size: 12px; color: var(--muted); display: block; }
.metric strong { font-size: 27px; font-weight: 650; font-variant-numeric: tabular-nums; }
nav { display: flex; gap: 18px; flex-wrap: wrap; padding: 13px 0;
      border-bottom: 1px solid var(--border); }
a { color: var(--accent); font-weight: 600; text-decoration: none; }
a:hover { text-decoration: underline; }
section { padding: 26px 0; border-bottom: 1px solid var(--border); scroll-margin-top: 18px; }
section:last-of-type { border-bottom: 0; }
.findings { padding: 17px 22px 17px 36px; background: var(--soft);
            border-left: 4px solid var(--accent); margin: 0 0 20px; }
.findings li { margin: 7px 0; }
.table-wrap { overflow-x: auto; margin: 12px 0 16px; max-width: 100%; }
table { width: 100%; border-collapse: collapse; font-size: 13px; font-variant-numeric: tabular-nums; }
th { background: var(--soft); color: var(--ink); text-align: left !important; font-weight: 650; }
th, td { padding: 9px 10px; border-bottom: 1px solid var(--border); vertical-align: top; }
td { overflow-wrap: anywhere; }
tr:nth-child(even) td { background: #f8fafc; }
figure { margin: 20px 0 28px; break-inside: avoid; }
figure img { display: block; max-width: 100%; height: auto; margin: 0 auto;
             border: 1px solid var(--border); border-radius: 5px; }
figcaption { font-size: 13px; margin-top: 9px; }
.notice { background: #fff7ed; border: 1px solid #fed7aa; border-radius: 6px;
          padding: 12px 14px; color: #823b1b; }
footer { border-top: 1px solid var(--border); margin-top: 8px; padding-top: 15px;
         color: var(--muted); font-size: 12px; }
@media (max-width: 750px) {
  main { width: 100%; margin: 0; padding: 24px 18px; border-radius: 0; border: 0; }
  .metrics, .meta { grid-template-columns: repeat(2, 1fr); }
  h1 { font-size: 28px; }
  .metric strong { font-size: 23px; }
}
@media print {
  body { background: white; font-size: 11pt; }
  main { width: 100%; border: 0; margin: 0; padding: 0; }
  nav { display: none; }
  h2, h3 { break-after: avoid; }
  tr, figure, .metric { break-inside: avoid; }
  .table-wrap { overflow: visible; }
  table { font-size: 9pt; }
  header, .findings { print-color-adjust: exact; }
  @page { size: A4; margin: 15mm; }
}
"""


def _table(data: pd.DataFrame) -> str:
    """Render escaped data; never treat a CSV measurement as HTML markup."""
    return '<div class="table-wrap">' + data.to_html(
        index=False, escape=True, border=0, na_rep="—",
        float_format=lambda x: f"{x:,.2f}",
    ) + "</div>"


def _figure_html(figure: Figure, alt: str, caption: str) -> str:
    """Convert a Matplotlib figure to an embedded PNG; no external file needed."""
    buffer = BytesIO()
    try:
        figure.savefig(buffer, format="png", dpi=140, facecolor="white")
        encoded = b64encode(buffer.getvalue()).decode("ascii")
    finally:
        buffer.close()
        figure.clear()
    return (
        f'<figure><img src="data:image/png;base64,{encoded}" alt="{escape(alt, quote=True)}">'
        f'<figcaption>{escape(caption)}</figcaption></figure>'
    )


def build_conclusions(events: pd.DataFrame, rules: pd.DataFrame,
                      issues: pd.DataFrame) -> list[str]:
    """Produce evidence-based findings from the current analysis tables."""
    conclusions = []
    if rules["status"].eq("not_evaluated").all():
        conclusions.append("No diagnostic rule could be evaluated. No conclusion about operating anomalies can be drawn.")
    elif events.empty:
        conclusions.append("No operating events were detected by the evaluated screening rules. This does not establish the absence of faults.")
    else:
        conclusions.append(
            f"{len(events)} sustained operating event(s) were detected using the configured screening criteria."
        )

    for rule in rules.itertuples(index=False):
        name = RULE_NAMES.get(rule.rule, rule.rule)
        if rule.status == "not_evaluated":
            conclusions.append(f"{name}: not evaluated. {rule.reason}")
            continue

        detected = events.loc[events["rule"].eq(rule.rule)]
        if detected.empty:
            conclusions.append(
                f"{name}: no events detected across {rule.eligible_samples:,} eligible samples."
            )
            continue

        peak = detected.loc[detected["peak_value"].idxmax()]
        unit = "°C" if peak["unit"] == "degC" else peak["unit"]
        conclusions.append(
            f"{name}: {len(detected)} event(s), with a peak of "
            f"{peak['peak_value']:.2f} {unit} versus a {peak['threshold']:g} {unit} threshold. "
            f"The peak event was observed from {peak['start_s']:.2f} to "
            f"{peak['end_s']:.2f} s (span {peak['duration_s']:.2f} s)."
        )
        if rule.rule == "torque_tracking_deficit":
            conclusions.append(
                "Suggested investigation: compare torque arbitration, airflow, boost response "
                "and component protection signals if those measurements are available."
            )
        elif rule.rule == "elevated_coolant_temperature":
            conclusions.append(
                "Suggested investigation: review coolant flow, fan command, thermal load "
                "and cooling-system response if those measurements are available."
            )

    if issues.empty:
        conclusions.append("No recoverable signal data-quality issues were recorded.")
    else:
        conclusions.append(
            f"{len(issues):,} missing or invalid signal measurement(s) were excluded. "
            "Other valid signals at the same timestamps were retained; no values were imputed."
        )

    return conclusions


def _configuration_table(clean: pd.DataFrame, config: AnalysisConfig) -> pd.DataFrame:
    return pd.DataFrame([
        ("Coolant temperature threshold", config.coolant_limit_c, "°C"),
        ("Minimum thermal event span", config.coolant_min_duration_s, "s"),
        ("Torque deficit threshold", config.torque_deficit_limit_pct, "%"),
        ("Minimum requested torque", config.torque_min_request_nm, "Nm"),
        ("Minimum throttle position", config.torque_min_throttle_pct, "%"),
        ("Maximum absolute requested torque rate", config.torque_request_rate_limit_nm_s, "Nm/s"),
        ("Minimum torque event span", config.torque_min_duration_s, "s"),
        ("Maximum gap factor", config.max_gap_factor, "× median interval"),
        ("Maximum continuous event gap", maximum_continuous_gap_s(clean, config), "s"),
    ], columns=["Criterion", "Value", "Unit"])


def _event_table(events: pd.DataFrame) -> str:
    if events.empty:
        return "<p>No events to list. Review evaluation coverage below.</p>"
    data = events.assign(
        rule=events["rule"].map(RULE_NAMES),
        unit=events["unit"].replace({"degC": "°C"}),
    )[["rule", "start_s", "end_s", "duration_s", "sample_count",
       "peak_value", "peak_time_s", "mean_value", "threshold", "unit"]].rename(columns={
        "rule": "Event", "start_s": "Start (s)", "end_s": "End (s)",
        "duration_s": "Span (s)", "sample_count": "Samples", "peak_value": "Peak",
        "peak_time_s": "Peak time (s)", "mean_value": "Mean", "threshold": "Threshold",
        "unit": "Unit",
    })
    return _table(data)


def _coverage_table(rules: pd.DataFrame) -> str:
    data = rules.assign(
        rule=rules["rule"].map(RULE_NAMES),
        status=rules["status"].map({"evaluated": "Evaluated", "not_evaluated": "Not evaluated"}),
        eligibility_pct=100 * rules["eligible_samples"] / rules["total_samples"],
    )[["rule", "status", "eligible_samples", "total_samples", "eligibility_pct",
       "event_count", "reason"]].rename(columns={
        "rule": "Rule", "status": "Status", "eligible_samples": "Eligible",
        "total_samples": "Total", "eligibility_pct": "Eligible (%)",
        "event_count": "Events", "reason": "Reason",
    })
    return _table(data)


def _statistics_table(clean: pd.DataFrame) -> str:
    stats = calculate_statistics(clean)
    stats = stats.assign(signal=stats["signal"].map(SIGNAL_LABELS)).rename(columns={
        "signal": "Signal (unit)", "valid_samples": "Valid", "unavailable_samples": "Unavailable",
        "availability_pct": "Availability (%)", "minimum": "Min", "maximum": "Max",
        "mean": "Mean", "std": "Std. dev.",
    })
    return _table(stats)


def _quality_section(issues: pd.DataFrame) -> str:
    if issues.empty:
        return "<p>No recoverable signal data-quality issues were found.</p>"

    summary = issues.groupby(["signal", "issue"], dropna=False).size().reset_index(name="Count")
    summary = summary.rename(columns={"signal": "Signal", "issue": "Issue"})
    detail = issues.head(QUALITY_DETAIL_LIMIT).copy()
    detail["raw_value"] = detail["raw_value"].fillna("").replace("", "(empty)")
    detail = detail.rename(columns={
        "sample_index": "Sample index", "time_s": "Time (s)", "signal": "Signal",
        "issue": "Issue", "raw_value": "Original value",
    })
    note = ""
    if len(issues) > QUALITY_DETAIL_LIMIT:
        note = (
            f"<p class='notice'>Showing the first {QUALITY_DETAIL_LIMIT} of "
            f"{len(issues):,} issue records. The full list is available via the "
            "Data quality CSV export in the application.</p>"
        )
    return (
        "<h3>Issue counts</h3>" + _table(summary) +
        "<h3>Traceable measurement findings</h3>" + note + _table(detail) +
        "<p class='subtle'>Invalid values were masked as NaN, not replaced with zero.</p>"
    )


def _engineering_figures(clean, events, config) -> str:
    figures = create_standard_figures(clean, events, config)
    descriptions = {
        "overview": ("Drive cycle and operating context",
                     "Vehicle speed, engine speed and throttle on aligned time axes. Shading marks detected events."),
        "torque_tracking": ("Requested and actual engine torque",
                            "Torque deficit is displayed only for eligible samples; blank intervals are not zero deficit."),
        "coolant_temperature": ("Coolant temperature monitoring",
                                "Measured temperature, configured screening limit, detected intervals and event peaks."),
        "fuel_rate": ("Volumetric fuel rate",
                      "Fuel consumption rate in L/h; this is not distance-normalized fuel economy."),
    }
    sections = []
    for name, fig in figures.items():
        title, caption = descriptions[name]
        sections.append(_figure_html(fig, title, caption))
        if name == "torque_tracking":
            torque_events = events.loc[events["rule"].eq("torque_tracking_deficit")]
            if not torque_events.empty:
                longest = torque_events.loc[torque_events["duration_s"].idxmax()]
                start = max(float(clean["time_s"].iloc[0]), float(longest["start_s"]) - 5)
                end = min(float(clean["time_s"].iloc[-1]), float(longest["end_s"]) + 5)
                if start < end:
                    detail = plot_torque_tracking(clean, events, config, time_window=(start, end))
                    sections.append(_figure_html(
                        detail, "Longest torque tracking event detail",
                        "The longest detected torque event with up to five seconds of recorded context on each side.",
                    ))
    return "".join(sections)


def generate_report(
    filename: str,
    clean: pd.DataFrame,
    issues: pd.DataFrame,
    config: AnalysisConfig,
    events: pd.DataFrame,
    rules: pd.DataFrame,
    *,
    source_kind: str = "Measurement dataset",
    source_sha256: str | None = None,
) -> str:
    """Return HTML using the same validated data, config and events as the UI.

    The caller must supply events and rule statuses computed for this exact
    dataset and configuration. No files, external resources or JavaScript are
    required by the generated document.
    """
    info = summarize_dataset(clean)
    generated = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    conclusions = "".join(f"<li>{escape(line)}</li>" for line in build_conclusions(events, rules, issues))
    fingerprint = (
        f'<p class="subtle">Source CSV SHA-256: <code>{escape(source_sha256)}</code></p>'
        if source_sha256 else ""
    )
    source = escape(filename)
    kind = escape(source_kind)
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Powertrain engineering screening report</title>
<style>{STYLE}</style>
</head>
<body><main>
<header>
<h1>Powertrain engineering screening report</h1>
<p class="subtle">Automated Powertrain Calibration Data Analyzer</p>
<p class="notice">Measurement screening only. Illustrative thresholds, not OEM specifications.
This report does not establish ECU calibration validity, root cause or real vehicle safety.</p>
<div class="meta">
<div><span>Source CSV</span><strong>{source}</strong></div>
<div><span>Dataset type</span><strong>{kind}</strong></div>
<div><span>Generated</span><strong>{generated}</strong></div>
<div><span>Time range</span><strong>{info['start_time_s']:.2f}–{info['end_time_s']:.2f} s</strong></div>
<div><span>Signals</span><strong>{info['signal_count']}</strong></div>
<div><span>Estimated sampling frequency</span><strong>{info['estimated_sampling_hz']:.2f} Hz</strong></div>
<div><span>Median sample interval</span><strong>{info['median_interval_s']:.4f} s</strong></div>
<div><span>Sample interval range</span><strong>{info['min_interval_s']:.4f}–{info['max_interval_s']:.4f} s</strong></div>
</div>
{fingerprint}
<div class="metrics">
<div class="metric"><span>Measurement samples</span><strong>{info['sample_count']:,}</strong></div>
<div class="metric"><span>Observed elapsed time</span><strong>{info['elapsed_time_s']:.1f} s</strong></div>
<div class="metric"><span>Operating events</span><strong>{len(events):,}</strong></div>
<div class="metric"><span>Data-quality issues</span><strong>{len(issues):,}</strong></div>
</div>
</header>
<nav aria-label="Report sections">
<a href="#findings">Findings</a><a href="#criteria">Criteria</a><a href="#statistics">Statistics</a>
<a href="#quality">Data quality</a><a href="#plots">Plots</a><a href="#limitations">Limitations</a>
</nav>
<section id="findings">
<h2>Engineering findings and conclusions</h2>
<ul class="findings">{conclusions}</ul>
<h3>Detected operating events</h3>
{_event_table(events)}
<p class="subtle">Event duration is the observed span from the first to the last consecutive violating timestamp.</p>
<h3>Rule evaluation coverage</h3>
{_coverage_table(rules)}
<p class="subtle">A rule that was not evaluated is not a pass. Eligible samples are those satisfying the rule's operating and data-validity conditions.</p>
</section>
<section id="criteria">
<h2>Diagnostic configuration</h2>
{_table(_configuration_table(clean, config))}
<p>Coolant excursions must exceed the temperature threshold for the minimum span.
Torque deficit = 100 × (requested torque − actual torque) / requested torque, evaluated only under the configured demand, throttle and stability filters.
Missing samples and large sampling gaps split events.</p>
</section>
<section id="statistics">
<h2>Descriptive signal statistics</h2>
{_statistics_table(clean)}
<p class="subtle">NaN values are excluded. Standard deviation uses ddof=0, and statistics are sample-weighted rather than time-weighted.</p>
</section>
<section id="quality">
<h2>Data-quality assessment</h2>
{_quality_section(issues)}
</section>
<section id="plots">
<h2>Engineering plots</h2>
<p class="subtle">Shading represents detected event windows. Cross markers at the top of axes identify unavailable measurement timestamps, not signal magnitudes.</p>
{_engineering_figures(clean, events, config)}
</section>
<section id="limitations">
<h2>Scope and limitations</h2>
<ul>
<li>Detection uses configurable screening rules and the supplied time base; it is not a confirmed fault diagnosis.</li>
<li>Torque eligibility and steady-demand filtering do not model ECU protection, gear shifts, torque arbitration or expected dynamic response.</li>
<li>Results depend on signal availability, thresholds and sampling resolution; intermittent excursions can be missed.</li>
<li>For the supplied synthetic demo, speed is prescribed and does not dynamically respond to the injected torque deficit.</li>
<li>Fuel rate is not distance-normalized fuel economy. No actual vehicle calibration or safety validation is performed.</li>
</ul>
</section>
<footer>Generated by the Automated Powertrain Calibration Data Analyzer · Self-contained HTML report</footer>
</main></body>
</html>"""
